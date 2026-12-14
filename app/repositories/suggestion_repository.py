from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Suggestion as SuggestionRecord


def add_suggestion(session: Session, record: SuggestionRecord) -> None:
    session.add(record)
    session.flush()


def get_suggestion(
    session: Session,
    tenant_id: str,
    suggestion_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> SuggestionRecord | None:
    statement = select(SuggestionRecord).where(
        SuggestionRecord.tenant_id == tenant_id,
        SuggestionRecord.id == suggestion_id,
    )
    if for_update:
        statement = statement.with_for_update()
    return session.scalar(statement)
