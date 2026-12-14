from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.models import SchemaVersion


def _same_schema(left: dict[str, Any], right: dict[str, Any]) -> bool:
    left_columns = {
        str(column["source_name"]): column for column in left.get("columns", [])
    }
    right_columns = {
        str(column["source_name"]): column for column in right.get("columns", [])
    }
    left_other = {key: value for key, value in left.items() if key != "columns"}
    right_other = {key: value for key, value in right.items() if key != "columns"}
    return left_columns == right_columns and left_other == right_other


def lock_dataset_versions(session: Session, tenant_id: str, dataset: str) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
        {"lock_key": f"schoolsync:{tenant_id}:{dataset}"},
    )


def list_versions(session: Session, tenant_id: str, dataset: str) -> list[SchemaVersion]:
    statement = (
        select(SchemaVersion)
        .where(SchemaVersion.tenant_id == tenant_id, SchemaVersion.dataset == dataset)
        .order_by(SchemaVersion.version_number.asc())
    )
    return list(session.scalars(statement))


def get_version(
    session: Session,
    tenant_id: str,
    dataset: str,
    version_number: int,
) -> SchemaVersion | None:
    statement = select(SchemaVersion).where(
        SchemaVersion.tenant_id == tenant_id,
        SchemaVersion.dataset == dataset,
        SchemaVersion.version_number == version_number,
    )
    return session.scalar(statement)


def get_latest_version(session: Session, tenant_id: str, dataset: str) -> SchemaVersion | None:
    statement = (
        select(SchemaVersion)
        .where(SchemaVersion.tenant_id == tenant_id, SchemaVersion.dataset == dataset)
        .order_by(SchemaVersion.version_number.desc())
        .limit(1)
    )
    return session.scalar(statement)


def create_or_get_version(
    session: Session,
    tenant_id: str,
    dataset: str,
    schema_definition: dict[str, Any],
    change_type: str,
) -> tuple[SchemaVersion, bool]:
    lock_dataset_versions(session, tenant_id, dataset)
    latest = get_latest_version(session, tenant_id, dataset)
    if latest is not None and _same_schema(latest.schema_definition, schema_definition):
        return latest, False
    record = SchemaVersion(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        dataset=dataset,
        version_number=latest.version_number + 1 if latest else 1,
        schema_definition=schema_definition,
        change_type=change_type,
        previous_version_id=latest.id if latest else None,
    )
    session.add(record)
    session.flush()
    return record, True
