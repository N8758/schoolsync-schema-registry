from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import BuildJob


def get_job(session: Session, tenant_id: str, job_id: uuid.UUID) -> BuildJob | None:
    statement = select(BuildJob).where(
        BuildJob.tenant_id == tenant_id,
        BuildJob.id == job_id,
    )
    return session.scalar(statement)
