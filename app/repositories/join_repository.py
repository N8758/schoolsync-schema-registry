from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session


def dataset_stats(session: Session, table_name: str, column_name: str, value_type: str) -> tuple[int, int, int]:
    quote = session.get_bind().dialect.identifier_preparer.quote_identifier
    table = quote(table_name)
    column = quote(column_name)
    nonempty = f"{column} IS NOT NULL"
    if value_type == "text":
        nonempty = f"{column} IS NOT NULL AND btrim({column}) <> ''"
    result = session.execute(
        text(
            f"SELECT count(*), count(*) FILTER (WHERE {nonempty}), "
            f"count(DISTINCT {column}) FILTER (WHERE {nonempty}) FROM {table}"
        )
    ).one()
    return int(result[0]), int(result[1]), int(result[2])


def join_stats(
    session: Session,
    left_table: str,
    left_column: str,
    right_table: str,
    right_column: str,
    value_type: str,
) -> tuple[int, int, bool]:
    quote = session.get_bind().dialect.identifier_preparer.quote_identifier
    left_table_name = quote(left_table)
    left_key = quote(left_column)
    right_table_name = quote(right_table)
    right_key = quote(right_column)
    left_nonempty = f"l.{left_key} IS NOT NULL"
    right_nonempty = f"r.{right_key} IS NOT NULL"
    if value_type == "text":
        left_nonempty += f" AND btrim(l.{left_key}) <> ''"
        right_nonempty += f" AND btrim(r.{right_key}) <> ''"
    result = session.execute(
        text(
            "WITH right_counts AS ("
            f"SELECT r.{right_key} AS join_value, count(*) AS value_count FROM {right_table_name} AS r "
            f"WHERE {right_nonempty} GROUP BY {right_key}) "
            "SELECT count(*) FILTER (WHERE "
            f"{left_nonempty}), "
            "count(*) FILTER (WHERE "
            f"{left_nonempty} AND rc.value_count IS NOT NULL), "
            "COALESCE(bool_or(rc.value_count > 1) FILTER (WHERE "
            f"{left_nonempty}), false) "
            f"FROM {left_table_name} AS l LEFT JOIN right_counts AS rc "
            f"ON l.{left_key} = rc.join_value"
        )
    ).one()
    return int(result[0] or 0), int(result[1] or 0), bool(result[2])
