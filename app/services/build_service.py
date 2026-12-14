from __future__ import annotations

import uuid

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.exceptions import ApplicationError
from app.db.models import BuildJob, SchemaVersion
from app.repositories import build_repository
from app.schemas import Job


def _not_found(code: str, detail: str) -> ApplicationError:
    return ApplicationError(
        status_code=404,
        type_uri=f"urn:schoolsync:problem:{code}",
        title="Not found",
        detail=detail,
    )


def enqueue_build(session: Session, tenant_id: str, dataset: str, version_number: int) -> uuid.UUID:
    with session.begin():
        version = session.scalar(
            select(SchemaVersion).where(
                SchemaVersion.tenant_id == tenant_id,
                SchemaVersion.dataset == dataset,
                SchemaVersion.version_number == version_number,
            )
        )
        if version is None:
            raise _not_found("version_not_found", "The approved schema version was not found.")
        rows = session.execute(
            text(
                "SELECT count(*) FROM raw_records "
                "WHERE tenant_id = :tenant_id AND dataset = :dataset"
            ),
            {"tenant_id": tenant_id, "dataset": dataset},
        ).scalar_one()
        if rows == 0:
            raise _not_found("dataset_not_found", "The dataset has no raw records.")
        job = BuildJob(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            dataset=dataset,
            version_id=version.id,
            version_number=version_number,
            status="queued",
            rows_received=rows,
            rows_loaded=0,
            rows_rejected=0,
        )
        session.add(job)
        session.flush()
        return job.id


def get_job(session: Session, tenant_id: str, job_id: str) -> Job:
    try:
        parsed_id = uuid.UUID(job_id)
    except ValueError as exc:
        raise _not_found("job_not_found", "The requested build job was not found.") from exc
    job = build_repository.get_job(session, tenant_id, parsed_id)
    if job is None:
        raise _not_found("job_not_found", "The requested build job was not found.")
    error = None
    if job.error_information:
        error = str(job.error_information.get("message", "Build failed."))
    return Job(
        job_id=str(job.id),
        dataset=job.dataset,
        version=job.version_number,
        status=job.status,
        rows_received=job.rows_received,
        rows_loaded=job.rows_loaded,
        rows_rejected=job.rows_rejected,
        error=error,
    )
