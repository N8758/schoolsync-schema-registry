from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.security import get_current_tenant
from app.db.database import get_db
from app.schemas import RejectedPage
from app.services.clean_data_service import get_rejected_rows

router = APIRouter()


@router.get(
    "/v1/tenants/{tenant}/datasets/{dataset}/rejected",
    response_model=RejectedPage,
    dependencies=[Depends(get_current_tenant)],
)
def read_rejected_rows(
    tenant: str,
    dataset: str,
    version: int,
    limit: int = Query(default=100, ge=1, le=1000),
    cursor: str | None = Query(default=None),
    session: Session = Depends(get_db),
) -> RejectedPage:
    return get_rejected_rows(session, tenant, dataset, version, limit, cursor)
