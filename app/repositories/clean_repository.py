from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import CleanTableRegistry, SchemaVersion


def find_registry(
    session: Session,
    tenant_id: str,
    dataset: str,
    version_id,
) -> CleanTableRegistry | None:
    statement = select(CleanTableRegistry).where(
        CleanTableRegistry.tenant_id == tenant_id,
        CleanTableRegistry.dataset == dataset,
        CleanTableRegistry.version_id == version_id,
    )
    return session.scalar(statement)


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


def latest_built_version(
    session: Session,
    tenant_id: str,
    dataset: str,
) -> tuple[SchemaVersion, CleanTableRegistry] | None:
    statement = (
        select(SchemaVersion, CleanTableRegistry)
        .join(
            CleanTableRegistry,
            CleanTableRegistry.version_id == SchemaVersion.id,
        )
        .where(SchemaVersion.tenant_id == tenant_id, SchemaVersion.dataset == dataset)
        .order_by(SchemaVersion.version_number.desc())
        .limit(1)
    )
    result = session.execute(statement).first()
    return (result[0], result[1]) if result else None


def has_versions(session: Session, tenant_id: str, dataset: str) -> bool:
    statement = select(SchemaVersion.id).where(
        SchemaVersion.tenant_id == tenant_id,
        SchemaVersion.dataset == dataset,
    ).limit(1)
    return session.scalar(statement) is not None
