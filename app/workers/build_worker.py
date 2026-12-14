from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.db.models import BuildJob, CleanTableRegistry, RejectedValue, SchemaVersion

_TYPE_SQL = {
    "text": "TEXT",
    "integer": "BIGINT",
    "decimal": "NUMERIC",
    "date": "DATE",
    "boolean": "BOOLEAN",
}
_INTEGER_REGEX = r"^[+-]?[0-9]+$"
_DECIMAL_REGEX = r"^[+-]?([0-9]+(\.[0-9]+)?|\.[0-9]+)$"
_DATE_REGEX = {
    "DD/MM/YYYY": r"^[0-9]{2}/[0-9]{2}/[0-9]{4}$",
    "MM/DD/YYYY": r"^[0-9]{2}/[0-9]{2}/[0-9]{4}$",
    "DD-MM-YYYY": r"^[0-9]{2}-[0-9]{2}-[0-9]{4}$",
    "MM-DD-YYYY": r"^[0-9]{2}-[0-9]{2}-[0-9]{4}$",
    "YYYY-MM-DD": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$",
    "DD-Mon-YYYY": r"^[0-9]{2}-[A-Za-z]{3}-[0-9]{4}$",
}
_MONTHS = {
    "JAN": 1,
    "FEB": 2,
    "MAR": 3,
    "APR": 4,
    "MAY": 5,
    "JUN": 6,
    "JUL": 7,
    "AUG": 8,
    "SEP": 9,
    "OCT": 10,
    "NOV": 11,
    "DEC": 12,
}


def _quote(session: Session, identifier: str) -> str:
    return session.get_bind().dialect.identifier_preparer.quote_identifier(identifier)


def _date_parts(value: str, date_format: str, alias: str) -> list[str]:
    if date_format == "DD/MM/YYYY":
        parts = (f"substring({value} from 7 for 4)", f"substring({value} from 4 for 2)", f"substring({value} from 1 for 2)")
    elif date_format == "MM/DD/YYYY":
        parts = (f"substring({value} from 7 for 4)", f"substring({value} from 1 for 2)", f"substring({value} from 4 for 2)")
    elif date_format == "DD-MM-YYYY":
        parts = (f"substring({value} from 7 for 4)", f"substring({value} from 4 for 2)", f"substring({value} from 1 for 2)")
    elif date_format == "MM-DD-YYYY":
        parts = (f"substring({value} from 7 for 4)", f"substring({value} from 1 for 2)", f"substring({value} from 4 for 2)")
    elif date_format == "YYYY-MM-DD":
        parts = (f"substring({value} from 1 for 4)", f"substring({value} from 6 for 2)", f"substring({value} from 9 for 2)")
    elif date_format == "DD-Mon-YYYY":
        month = "CASE upper(substring(" + value + " from 4 for 3)) " + " ".join(
            f"WHEN '{name}' THEN {number}" for name, number in _MONTHS.items()
        ) + " END"
        parts = (f"substring({value} from 8 for 4)", month, f"substring({value} from 1 for 2)")
    else:
        raise ValueError("The approved schema contains an unsupported date format.")
    regex = _DATE_REGEX[date_format]
    return [
        f"CASE WHEN {value} ~ '{regex}' THEN ({parts[0]})::integer END AS {alias}_year",
        f"CASE WHEN {value} ~ '{regex}' THEN ({parts[1]})::integer END AS {alias}_month",
        f"CASE WHEN {value} ~ '{regex}' THEN ({parts[2]})::integer END AS {alias}_day",
    ]


def _empty_expression(alias: str, empty_param: str) -> str:
    return (
        f"({alias} IS NULL OR {alias} = '' OR "
        f"COALESCE({alias} = ANY(CAST(:{empty_param} AS text[])), FALSE))"
    )


def _conversion_expression(column: dict[str, Any], index: int) -> str:
    value_alias = f"value_{index}"
    empty_alias = f"empty_{index}"
    value_type = column["type"]
    if value_type == "text":
        converted = value_alias
    elif value_type == "integer":
        converted = (
            f"CASE WHEN {value_alias} ~ '{_INTEGER_REGEX}' THEN "
            f"CASE WHEN length(ltrim({value_alias}, '+-')) <= 19 THEN "
            f"CASE WHEN {value_alias}::numeric BETWEEN -9223372036854775808 AND 9223372036854775807 "
            f"THEN {value_alias}::bigint END END END"
        )
    elif value_type == "decimal":
        converted = (
            f"CASE WHEN {value_alias} ~ '{_DECIMAL_REGEX}' THEN "
            f"CASE WHEN length({value_alias}) <= 10000 THEN {value_alias}::numeric END END"
        )
    elif value_type == "boolean":
        converted = (
            f"CASE lower({value_alias}) WHEN 'y' THEN TRUE WHEN 'yes' THEN TRUE "
            "WHEN 'true' THEN TRUE WHEN 't' THEN TRUE WHEN '1' THEN TRUE "
            "WHEN 'n' THEN FALSE WHEN 'no' THEN FALSE WHEN 'false' THEN FALSE "
            "WHEN 'f' THEN FALSE WHEN '0' THEN FALSE END"
        )
    elif value_type == "date":
        year = f"date_{index}_year"
        month = f"date_{index}_month"
        day = f"date_{index}_day"
        leap = f"({year} % 400 = 0 OR ({year} % 4 = 0 AND {year} % 100 <> 0))"
        max_day = (
            f"CASE WHEN {month} IN (1, 3, 5, 7, 8, 10, 12) THEN 31 "
            f"WHEN {month} IN (4, 6, 9, 11) THEN 30 "
            f"WHEN {month} = 2 THEN CASE WHEN {leap} THEN 29 ELSE 28 END ELSE 0 END"
        )
        converted = (
            f"CASE WHEN {year} BETWEEN 1 AND 9999 AND {month} BETWEEN 1 AND 12 "
            f"AND {day} BETWEEN 1 AND {max_day} THEN make_date({year}, {month}, {day}) END"
        )
    else:
        raise ValueError("The approved schema contains an unsupported column type.")
    return f"CASE WHEN NOT {empty_alias} THEN {converted} END AS cast_{index}"


def _build_stage_sql(
    session: Session,
    tenant_id: str,
    dataset: str,
    columns: list[dict[str, Any]],
    temp_table: str,
) -> tuple[str, dict[str, Any]]:
    params: dict[str, Any] = {"tenant_id": tenant_id, "dataset": dataset}
    source_items = ["r.id AS raw_id", "r.source_file", "r.source_row", "r.row_data"]
    classified_items: list[str] = []
    converted_items: list[str] = []
    validation_expressions: list[str] = []
    id_aliases: list[str] = []

    for index, column in enumerate(columns):
        source_param = f"source_{index}"
        empty_param = f"empty_values_{index}"
        params[source_param] = column["source_name"]
        params[empty_param] = [str(value).strip() for value in column.get("empty_values", [])]
        raw_alias = f"raw_{index}"
        value_alias = f"value_{index}"
        empty_alias = f"empty_{index}"
        source_items.extend(
            [
                f"r.row_data ->> :{source_param} AS {raw_alias}",
                f"regexp_replace(r.row_data ->> :{source_param}, "
                f"'^[[:space:]]+|[[:space:]]+$', '', 'g') AS {value_alias}",
            ]
        )
        empty_expression = _empty_expression(value_alias, empty_param)
        classified_items.append(f"{empty_expression} AS {empty_alias}")
        if column["type"] == "date":
            classified_items.extend(
                _date_parts(value_alias, column.get("format", ""), f"date_{index}")
            )
        converted_items.append(_conversion_expression(column, index))
        invalid_type = f"(NOT empty_{index} AND cast_{index} IS NULL)"
        cannot_empty = not column.get("can_be_empty", True) or column.get("part_of_id", False)
        if cannot_empty:
            validation_expressions.append(f"({invalid_type} OR empty_{index})")
        else:
            validation_expressions.append(invalid_type)
        if column.get("part_of_id"):
            id_aliases.append(f"cast_{index}")

    if not id_aliases:
        raise ValueError("The approved schema has no ID columns.")
    marked_items = ["converted.*", "(" + " OR ".join(validation_expressions) + ") AS row_invalid"]
    quote = session.get_bind().dialect.identifier_preparer.quote_identifier
    clean_id_partition = ", ".join(quote(alias) for alias in id_aliases)
    ctes = (
        "WITH source AS (SELECT "
        + ", ".join(source_items)
        + " FROM raw_records AS r WHERE r.tenant_id = :tenant_id AND r.dataset = :dataset), "
        + "classified AS (SELECT source.*, "
        + ", ".join(classified_items)
        + " FROM source), converted AS (SELECT classified.*, "
        + ", ".join(converted_items)
        + " FROM classified), marked AS (SELECT "
        + ", ".join(marked_items)
        + " FROM converted), eligible AS (SELECT * FROM marked WHERE NOT row_invalid), "
        + "ranked_valid AS (SELECT eligible.*, row_number() OVER (PARTITION BY "
        + clean_id_partition
        + " ORDER BY source_file, source_row) AS duplicate_rank FROM eligible), "
        + "ranked AS (SELECT marked.*, ranked_valid.duplicate_rank FROM marked "
        + "LEFT JOIN ranked_valid USING (raw_id)) "
    )
    statement = f"CREATE TEMP TABLE {quote(temp_table)} ON COMMIT DROP AS {ctes} SELECT * FROM ranked"
    return statement, params


def _create_clean_table(session: Session, table_name: str, columns: list[dict[str, Any]]) -> None:
    quote = session.get_bind().dialect.identifier_preparer.quote_identifier
    definitions = [f"{quote('source_file')} TEXT NOT NULL", f"{quote('source_row')} INTEGER NOT NULL"]
    for column in columns:
        sql_type = _TYPE_SQL.get(column["type"])
        if sql_type is None:
            raise ValueError("The approved schema contains an unsupported column type.")
        definitions.append(f"{quote(column['meaning'])} {sql_type}")
    session.execute(text(f"CREATE TABLE IF NOT EXISTS {quote(table_name)} ({', '.join(definitions)})"))
    index_name = "ix_" + hashlib.sha256(table_name.encode()).hexdigest()[:24]
    session.execute(
        text(
            f"CREATE INDEX IF NOT EXISTS {quote(index_name)} ON {quote(table_name)} "
            f"({quote('source_file')}, {quote('source_row')})"
        )
    )


def _insert_clean_rows(
    session: Session,
    table_name: str,
    temp_table: str,
    columns: list[dict[str, Any]],
) -> None:
    quote = session.get_bind().dialect.identifier_preparer.quote_identifier
    names = ["source_file", "source_row"] + [column["meaning"] for column in columns]
    selected = [quote("source_file"), quote("source_row")] + [
        quote(f"cast_{index}") for index in range(len(columns))
    ]
    session.execute(
        text(
            f"INSERT INTO {quote(table_name)} ({', '.join(quote(name) for name in names)}) "
            f"SELECT {', '.join(selected)} FROM {quote(temp_table)} "
            f"WHERE NOT row_invalid AND duplicate_rank = 1"
        )
    )


def _insert_rejections(
    session: Session,
    tenant_id: str,
    dataset: str,
    version_id: uuid.UUID,
    temp_table: str,
    columns: list[dict[str, Any]],
) -> None:
    quote = session.get_bind().dialect.identifier_preparer.quote_identifier
    params: dict[str, Any] = {
        "tenant_id": tenant_id,
        "dataset": dataset,
        "version_id": version_id,
    }
    scope_values = "gen_random_uuid(), :tenant_id, :dataset, :version_id, "
    selects: list[str] = []
    for index, column in enumerate(columns):
        params[f"column_{index}"] = column["source_name"]
        params[f"type_reason_{index}"] = "cannot_convert"
        params[f"empty_reason_{index}"] = "empty_not_allowed"
        raw = quote(f"raw_{index}")
        empty = quote(f"empty_{index}")
        cast = quote(f"cast_{index}")
        selects.append(
            f"SELECT {scope_values}source_file, source_row, :column_{index}, "
            f"COALESCE(to_jsonb({raw}), 'null'::jsonb), :type_reason_{index} "
            f"FROM {quote(temp_table)} WHERE NOT {empty} AND {cast} IS NULL"
        )
        if not column.get("can_be_empty", True) or column.get("part_of_id", False):
            selects.append(
                f"SELECT {scope_values}source_file, source_row, :column_{index}, "
                f"COALESCE(to_jsonb({raw}), 'null'::jsonb), :empty_reason_{index} "
                f"FROM {quote(temp_table)} WHERE {empty}"
            )
    id_columns = [
        index for index, column in enumerate(columns) if column.get("part_of_id")
    ]
    duplicate_values = ", ".join(quote(f"raw_{index}") for index in id_columns)
    selects.append(
        f"SELECT {scope_values}source_file, source_row, NULL::varchar, "
        f"jsonb_build_array({duplicate_values}), 'duplicate_id' "
        f"FROM {quote(temp_table)} WHERE duplicate_rank > 1"
    )
    statement = (
        "INSERT INTO rejected_values "
        "(id, tenant_id, dataset, version_id, source_file, source_row, column_name, original_value, rejection_reason) "
        + " UNION ALL ".join(selects)
    )
    session.execute(text(statement), params)


def _run_build_transaction(session: Session, job_id: uuid.UUID) -> None:
    job = session.scalar(select(BuildJob).where(BuildJob.id == job_id).with_for_update())
    if job is None or job.status != "running":
        return
    lock_key = f"schoolsync:build:{job.tenant_id}:{job.dataset}:{job.version_number}"
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
        {"lock_key": lock_key},
    )
    version = session.scalar(
        select(SchemaVersion).where(
            SchemaVersion.id == job.version_id,
            SchemaVersion.tenant_id == job.tenant_id,
            SchemaVersion.dataset == job.dataset,
        )
    )
    if version is None:
        raise ValueError("The approved schema version no longer exists.")
    columns = version.schema_definition.get("columns", [])
    if not columns:
        raise ValueError("The approved schema has no columns.")

    temp_name = "build_stage_" + uuid.uuid4().hex
    physical_name = "clean_" + hashlib.sha256(
        f"{job.tenant_id}:{job.dataset}:{version.id}".encode()
    ).hexdigest()[:32]
    stage_sql, params = _build_stage_sql(
        session,
        job.tenant_id,
        job.dataset,
        columns,
        temp_name,
    )
    session.execute(text(stage_sql), params)
    quote = session.get_bind().dialect.identifier_preparer.quote_identifier
    rows_received = session.execute(
        text(f"SELECT count(*) FROM {quote(temp_name)}")
    ).scalar_one()
    _create_clean_table(session, physical_name, columns)
    session.execute(text(f"DELETE FROM {quote(physical_name)}"))
    _insert_clean_rows(session, physical_name, temp_name, columns)
    session.execute(
        delete(RejectedValue).where(
            RejectedValue.tenant_id == job.tenant_id,
            RejectedValue.dataset == job.dataset,
            RejectedValue.version_id == version.id,
        )
    )
    _insert_rejections(
        session,
        job.tenant_id,
        job.dataset,
        version.id,
        temp_name,
        columns,
    )
    rows_loaded = session.execute(
        text(f"SELECT count(*) FROM {quote(physical_name)}")
    ).scalar_one()
    rows_rejected = rows_received - rows_loaded
    if rows_received != rows_loaded + rows_rejected:
        raise RuntimeError("Build row counts are inconsistent.")

    registry_values = {
        "tenant_id": job.tenant_id,
        "dataset": job.dataset,
        "version_id": version.id,
        "physical_table_name": physical_name,
        "build_job_id": job.id,
        "loaded_row_count": rows_loaded,
    }
    statement = insert(CleanTableRegistry).values(**registry_values)
    statement = statement.on_conflict_do_update(
        index_elements=[
            CleanTableRegistry.tenant_id,
            CleanTableRegistry.dataset,
            CleanTableRegistry.version_id,
        ],
        set_={
            "physical_table_name": statement.excluded.physical_table_name,
            "build_job_id": statement.excluded.build_job_id,
            "loaded_row_count": statement.excluded.loaded_row_count,
            "created_at": func.now(),
        },
    )
    session.execute(statement)
    job.rows_received = rows_received
    job.rows_loaded = rows_loaded
    job.rows_rejected = rows_rejected
    job.status = "succeeded"
    job.error_information = None
    job.completed_at = datetime.now(timezone.utc)


def run_build(job_id: str) -> None:
    parsed_id = uuid.UUID(job_id)
    session = SessionLocal()
    try:
        with session.begin():
            job = session.scalar(select(BuildJob).where(BuildJob.id == parsed_id).with_for_update())
            if job is None or job.status != "queued":
                return
            received = session.execute(
                text(
                    "SELECT count(*) FROM raw_records "
                    "WHERE tenant_id = :tenant_id AND dataset = :dataset"
                ),
                {"tenant_id": job.tenant_id, "dataset": job.dataset},
            ).scalar_one()
            job.status = "running"
            job.rows_received = received
        with session.begin():
            _run_build_transaction(session, parsed_id)
    except Exception as exc:
        session.rollback()
        try:
            with session.begin():
                job = session.scalar(select(BuildJob).where(BuildJob.id == parsed_id).with_for_update())
                if job is not None and job.status not in {"succeeded", "failed"}:
                    job.status = "failed"
                    job.error_information = {
                        "message": "Build failed; the previous completed build remains available.",
                        "error_type": type(exc).__name__,
                    }
                    job.completed_at = datetime.now(timezone.utc)
        except Exception:
            session.rollback()
    finally:
        session.close()
