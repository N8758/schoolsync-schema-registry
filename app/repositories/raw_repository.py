from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session


def list_dataset_rows(session: Session, tenant_id: str, dataset: str) -> list[dict[str, Any]]:
    statement = text(
        "SELECT source_file, source_row, row_data "
        "FROM raw_records "
        "WHERE tenant_id = :tenant_id AND dataset = :dataset "
        "ORDER BY source_file, source_row"
    )
    return [
        dict(row)
        for row in session.execute(
            statement,
            {"tenant_id": tenant_id, "dataset": dataset},
        ).mappings()
    ]
