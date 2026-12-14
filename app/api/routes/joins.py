from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.security import get_current_tenant
from app.db.database import get_db
from app.schemas import JoinRequest, JoinResult
from app.services.join_service import check_join

router = APIRouter()


@router.post(
    "/v1/tenants/{tenant}/joins/check",
    response_model=JoinResult,
    dependencies=[Depends(get_current_tenant)],
)
def check_dataset_join(
    tenant: str,
    body: JoinRequest,
    session: Session = Depends(get_db),
) -> JoinResult:
    return check_join(session, tenant, body)
