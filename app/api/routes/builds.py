from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy.orm import Session

from app.core.security import get_current_tenant
from app.db.database import get_db
from app.schemas import BuildAccepted, BuildRequest
from app.services.build_service import enqueue_build
from app.workers.build_worker import run_build

router = APIRouter()


@router.post(
    "/v1/tenants/{tenant}/datasets/{dataset}/builds",
    response_model=BuildAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(get_current_tenant)],
)
def create_build(
    tenant: str,
    dataset: str,
    body: BuildRequest,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_db),
) -> BuildAccepted:
    job_id = enqueue_build(session, tenant, dataset, body.version)
    background_tasks.add_task(run_build, str(job_id))
    return BuildAccepted(job_id=str(job_id))
