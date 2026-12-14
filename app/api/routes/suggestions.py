from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.exceptions import ApplicationError
from app.core.security import get_current_tenant
from app.db.database import get_db
from app.schemas import Approval, Suggestion, SuggestionResult
from app.services.tenant_service import approve_suggestion, get_suggestion_result, submit_suggestion

router = APIRouter()


@router.get(
    "/v1/tenants/{tenant}/suggestions/{suggestion_id}",
    response_model=SuggestionResult,
    dependencies=[Depends(get_current_tenant)],
)
def get_suggestion(
    tenant: str,
    suggestion_id: str,
    session: Session = Depends(get_db),
) -> SuggestionResult:
    try:
        parsed_id = uuid.UUID(suggestion_id)
    except ValueError as exc:
        raise ApplicationError(
            status_code=404,
            type_uri="urn:schoolsync:problem:suggestion_not_found",
            title="Suggestion not found",
            detail="The requested suggestion was not found.",
        ) from exc
    return get_suggestion_result(session, tenant, parsed_id)


@router.post(
    "/v1/tenants/{tenant}/suggestions",
    response_model=SuggestionResult,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_current_tenant)],
)
def create_suggestion(tenant: str, body: Suggestion, session: Session = Depends(get_db)) -> SuggestionResult:
    return submit_suggestion(session, tenant, body)


@router.post(
    "/v1/tenants/{tenant}/suggestions/{suggestion_id}/approve",
    response_model=SuggestionResult,
    dependencies=[Depends(get_current_tenant)],
)
def approve_suggestion_route(
    tenant: str,
    suggestion_id: str,
    body: Approval,
    session: Session = Depends(get_db),
) -> SuggestionResult:
    try:
        parsed_id = uuid.UUID(suggestion_id)
    except ValueError as exc:
        raise ApplicationError(
            status_code=404,
            type_uri="urn:schoolsync:problem:suggestion_not_found",
            title="Suggestion not found",
            detail="The suggestion was not found.",
        ) from exc
    return approve_suggestion(session, tenant, parsed_id, body)
