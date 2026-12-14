from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.security import get_current_tenant
from app.db.database import get_db
from app.schemas import Job
from app.services.build_service import get_job

router = APIRouter()


@router.get(
    "/v1/tenants/{tenant}/jobs/{job_id}",
    response_model=Job,
    dependencies=[Depends(get_current_tenant)],
)
def job_progress(tenant: str, job_id: str, session: Session = Depends(get_db)) -> Job:
    return get_job(session, tenant, job_id)
