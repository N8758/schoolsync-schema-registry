from __future__ import annotations

import base64
import json
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.exceptions import ApplicationError
from app.repositories import clean_repository
from app.schemas import PageRows, RejectedItem, RejectedPage


def _problem(status: int, code: str, title: str, detail: str) -> ApplicationError:
    return ApplicationError(
        status_code=status,
        type_uri=f"urn:schoolsync:problem:{code}",
        title=title,
        detail=detail,
    )


def _encode_cursor(payload: dict[str, Any]) -> str:
    value = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _decode_cursor(cursor: str | None, kind: str) -> dict[str, Any] | None:
    if cursor is None:
        return None
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        value = json.loads(raw)
        if not isinstance(value, dict) or value.get("kind") != kind:
            raise ValueError
        if not isinstance(value.get("source_file"), str):
            raise ValueError
        if type(value.get("source_row")) is not int:
            raise ValueError
        if kind == "rejected" and value.get("column") is not None and not isinstance(value["column"], str):
            raise ValueError
        return value
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise _problem(422, "invalid_cursor", "Invalid cursor", "The pagination cursor is invalid.") from exc


def _resolve_registry(
    session: Session,
    tenant_id: str,
    dataset: str,
    version_number: int | None,
):
    if version_number is None:
        selected = clean_repository.latest_built_version(session, tenant_id, dataset)
        if selected is not None:
            return selected
        if clean_repository.has_versions(session, tenant_id, dataset):
            raise _problem(
                409,
                "not_built",
                "Version not built",
                "No completed build is available for this dataset.",
            )
        raise _problem(404, "dataset_not_found", "Dataset not found", "No schema version was found for this dataset.")
    version = clean_repository.get_version(session, tenant_id, dataset, version_number)
    if version is None:
        raise _problem(404, "version_not_found", "Version not found", "The requested version was not found.")
    registry = clean_repository.find_registry(session, tenant_id, dataset, version.id)
    if registry is None:
        raise _problem(
            409,
            "not_built",
            "Version not built",
            "The requested version has no completed build.",
        )
    return version, registry


def _json_row(row: dict[str, Any]) -> dict[str, Any]:
    converted: dict[str, Any] = {}
    for key, value in row.items():
        if isinstance(value, Decimal):
            converted[key] = float(value)
        elif isinstance(value, date):
            converted[key] = value.isoformat()
        else:
            converted[key] = value
    return converted


def get_clean_rows(
    session: Session,
    tenant_id: str,
    dataset: str,
    version_number: int | None,
    limit: int,
    cursor: str | None,
) -> PageRows:
    version, registry = _resolve_registry(session, tenant_id, dataset, version_number)
    position = _decode_cursor(cursor, "rows")
    quote = session.get_bind().dialect.identifier_preparer.quote_identifier
    table_name = quote(registry.physical_table_name)
    parameters: dict[str, Any] = {"page_limit": limit + 1}
    where = ""
    if position is not None:
        where = "WHERE (source_file, source_row) > (:source_file, :source_row)"
        parameters["source_file"] = position["source_file"]
        parameters["source_row"] = position["source_row"]
    rows = [
        dict(item)
        for item in session.execute(
            text(
                f"SELECT * FROM {table_name} {where} "
                f"ORDER BY source_file, source_row LIMIT :page_limit"
            ),
            parameters,
        ).mappings()
    ]
    has_more = len(rows) > limit
    page = rows[:limit]
    next_cursor = None
    if has_more and page:
        final = page[-1]
        next_cursor = _encode_cursor(
            {
                "kind": "rows",
                "source_file": final["source_file"],
                "source_row": final["source_row"],
            }
        )
    return PageRows(
        dataset=dataset,
        version=version.version_number,
        rows=[_json_row(row) for row in page],
        next_cursor=next_cursor,
    )


def get_rejected_rows(
    session: Session,
    tenant_id: str,
    dataset: str,
    version_number: int,
    limit: int,
    cursor: str | None,
) -> RejectedPage:
    version, _ = _resolve_registry(session, tenant_id, dataset, version_number)
    position = _decode_cursor(cursor, "rejected")
    parameters: dict[str, Any] = {
        "tenant_id": tenant_id,
        "dataset": dataset,
        "version_id": version.id,
        "page_limit": limit + 1,
    }
    where = "tenant_id = :tenant_id AND dataset = :dataset AND version_id = :version_id"
    if position is not None:
        where += (
            " AND (source_file > :source_file "
            "OR (source_file = :source_file AND source_row > :source_row) "
            "OR (source_file = :source_file AND source_row = :source_row "
            "AND COALESCE(column_name, '') > COALESCE(:column_name, '')))"
        )
        parameters.update(
            {
                "source_file": position["source_file"],
                "source_row": position["source_row"],
                "column_name": position.get("column"),
            }
        )
    rows = session.execute(
        text(
            "SELECT source_file, source_row, column_name, original_value, rejection_reason "
            f"FROM rejected_values WHERE {where} "
            "ORDER BY source_file, source_row, COALESCE(column_name, '') LIMIT :page_limit"
        ),
        parameters,
    ).mappings().all()
    has_more = len(rows) > limit
    page = rows[:limit]
    next_cursor = None
    if has_more and page:
        final = page[-1]
        next_cursor = _encode_cursor(
            {
                "kind": "rejected",
                "source_file": final["source_file"],
                "source_row": final["source_row"],
                "column": final["column_name"],
            }
        )
    items = [
        RejectedItem(
            source_file=row["source_file"],
            source_row=row["source_row"],
            column=row["column_name"],
            value=None
            if row["rejection_reason"] == "duplicate_id"
            else (None if row["original_value"] is None else str(row["original_value"])),
            reason=row["rejection_reason"],
        )
        for row in page
    ]
    return RejectedPage(
        dataset=dataset,
        version=version.version_number,
        items=items,
        next_cursor=next_cursor,
    )
