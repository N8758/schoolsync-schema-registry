from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.security import get_current_tenant
from app.db.database import get_db
from app.schemas import PageRows
from app.services.clean_data_service import get_clean_rows

router = APIRouter()


@router.get(
    "/v1/tenants/{tenant}/datasets/{dataset}/rows",
    response_model=PageRows,
    dependencies=[Depends(get_current_tenant)],
)
def read_clean_rows(
    tenant: str,
    dataset: str,
    version: int | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=1000),
    cursor: str | None = Query(default=None),
    session: Session = Depends(get_db),
) -> PageRows:
    return get_clean_rows(session, tenant, dataset, version, limit, cursor)
