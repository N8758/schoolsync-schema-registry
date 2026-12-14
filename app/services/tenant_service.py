from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.exceptions import ApplicationError
from app.db.models import Suggestion as SuggestionRecord
from app.repositories import raw_repository, suggestion_repository, version_repository
from app.schemas import Approval, ChangeType, Decision, Suggestion, SuggestionResult
from app.services.schema_validator import validate_suggestion
from app.services.version_service import classify_schema_change, requires_human_review

_DATA_CHECKS = {
    "column_exists",
    "type_cast",
    "not_empty",
    "id_present",
    "id_not_empty",
    "id_unique",
}


def _problem(
    status: int,
    code: str,
    title: str,
    detail: str,
    extensions: dict[str, Any] | None = None,
) -> ApplicationError:
    return ApplicationError(
        status_code=status,
        type_uri=f"urn:schoolsync:problem:{code}",
        title=title,
        detail=detail,
        extensions=extensions,
    )


def _stored_columns(columns: list[Any]) -> list[dict[str, Any]]:
    return [column.model_dump(mode="json", exclude_none=True) for column in columns]


def _latest_columns(latest: Any) -> list[dict[str, Any]] | None:
    return latest.schema_definition.get("columns", []) if latest is not None else None


def _version_review(
    session: Session,
    tenant_id: str,
    dataset: str,
    columns: list[dict[str, Any]],
) -> tuple[Any, ChangeType | None, bool, list[str]]:
    version_repository.lock_dataset_versions(session, tenant_id, dataset)
    latest = version_repository.get_latest_version(session, tenant_id, dataset)
    previous_columns = _latest_columns(latest)
    change_type = classify_schema_change(previous_columns, columns)
    requires_review, reasons = requires_human_review(previous_columns, columns, change_type)
    return latest, change_type, requires_review, reasons


def _set_result(
    result: SuggestionResult,
    *,
    decision: Decision,
    version: int | None,
    change_type: ChangeType | None,
    extra_reasons: list[str] | None = None,
) -> SuggestionResult:
    reasons = list(getattr(result, "reasons", []))
    for reason in extra_reasons or []:
        if reason not in reasons:
            reasons.append(reason)
    return SuggestionResult.model_validate(
        {
            **result.model_dump(mode="json"),
            "decision": decision.value,
            "version": version,
            "change_type": change_type.value if change_type else None,
            "reasons": reasons,
        }
    )


def _result_json(result: SuggestionResult) -> dict[str, Any]:
    return result.model_dump(mode="json")


def _to_record_result(value: dict[str, Any]) -> SuggestionResult:
    return SuggestionResult.model_validate(value)


def submit_suggestion(
    session: Session,
    tenant_id: str,
    body: Suggestion,
) -> SuggestionResult:
    if body.tenant_id is not None and body.tenant_id != tenant_id:
        raise _problem(
            422,
            "invalid_suggestion",
            "Invalid suggestion",
            "tenant_id must match the tenant in the request path.",
        )
    suggestion_id = uuid.uuid4()
    with session.begin():
        rows = raw_repository.list_dataset_rows(session, tenant_id, body.dataset)
        if not rows:
            raise _problem(404, "dataset_not_found", "Dataset not found", "The dataset has no raw records.")
        result = validate_suggestion(body, rows, str(suggestion_id))
        columns = _stored_columns(body.columns)
        latest, change_type, needs_person, version_reasons = _version_review(
            session, tenant_id, body.dataset, columns
        )
        if result.decision is Decision.approved and not needs_person:
            version, _ = version_repository.create_or_get_version(
                session,
                tenant_id,
                body.dataset,
                {"columns": columns},
                (change_type or ChangeType(latest.change_type if latest else "first_version")).value,
            )
            result = _set_result(
                result,
                decision=Decision.approved,
                version=version.version_number,
                change_type=change_type,
            )
            version_id = version.id
        else:
            if result.decision is Decision.approved and needs_person:
                result = _set_result(
                    result,
                    decision=Decision.needs_review,
                    version=None,
                    change_type=change_type,
                    extra_reasons=version_reasons,
                )
            else:
                result = _set_result(
                    result,
                    decision=result.decision,
                    version=None,
                    change_type=change_type,
                    extra_reasons=version_reasons,
                )
            version_id = None
        record = SuggestionRecord(
            id=suggestion_id,
            tenant_id=tenant_id,
            dataset=body.dataset,
            original_columns=columns,
            validation_decision=result.decision.value,
            validation_results=_result_json(result),
            approved_version_id=version_id,
        )
        suggestion_repository.add_suggestion(session, record)
        return result


def get_suggestion_result(
    session: Session,
    tenant_id: str,
    suggestion_id: uuid.UUID,
) -> SuggestionResult:
    record = suggestion_repository.get_suggestion(session, tenant_id, suggestion_id)
    if record is None:
        raise _problem(
            404,
            "suggestion_not_found",
            "Suggestion not found",
            "The requested suggestion was not found.",
        )
    return _to_record_result(record.validation_results)


def _merge_overrides(
    dataset: str,
    original_columns: list[dict[str, Any]],
    approval: Approval,
) -> Suggestion:
    columns = [dict(column) for column in original_columns]
    by_source = {column.get("source_name"): column for column in columns}
    for override in approval.columns or []:
        target = by_source.get(override.source_name)
        if target is None:
            raise _problem(
                422,
                "invalid_approval",
                "Invalid approval",
                "A column override references a source_name that is not in the suggestion.",
            )
        updates = override.model_dump(mode="json", exclude_unset=True)
        updates.pop("source_name", None)
        target.update(updates)
    try:
        return Suggestion.model_validate({"dataset": dataset, "columns": columns})
    except ValidationError as exc:
        raise _problem(
            422,
            "invalid_approval",
            "Invalid approval",
            "The column corrections do not form a valid schema.",
        ) from exc


def _failed_data_checks(result: SuggestionResult) -> list[Any]:
    return [
        check
        for check in result.checks
        if check.check.value in _DATA_CHECKS and not check.passed
    ]


def approve_suggestion(
    session: Session,
    tenant_id: str,
    suggestion_id: uuid.UUID,
    approval: Approval,
) -> SuggestionResult:
    with session.begin():
        record = suggestion_repository.get_suggestion(
            session,
            tenant_id,
            suggestion_id,
            for_update=True,
        )
        if record is None:
            raise _problem(404, "suggestion_not_found", "Suggestion not found", "The suggestion was not found.")
        if record.validation_decision == Decision.approved.value:
            raise _problem(409, "already_approved", "Already approved", "This suggestion is already approved.")
        if record.validation_decision != Decision.needs_review.value:
            raise _problem(409, "not_approvable", "Suggestion cannot be approved", "Only needs_review suggestions can be approved.")
        rows = raw_repository.list_dataset_rows(session, tenant_id, record.dataset)
        if not rows:
            raise _problem(404, "dataset_not_found", "Dataset not found", "The dataset has no raw records.")
        corrected = _merge_overrides(record.dataset, record.original_columns, approval)
        result = validate_suggestion(corrected, rows, str(record.id))
        columns = _stored_columns(corrected.columns)
        latest, change_type, _, _ = _version_review(session, tenant_id, record.dataset, columns)
        result = _set_result(
            result,
            decision=result.decision,
            version=None,
            change_type=change_type,
        )
        failed_checks = _failed_data_checks(result)
        if failed_checks:
            detail = "One or more required data checks still fail after the corrections."
            raise _problem(
                409,
                "approval_checks_failed",
                "Approval checks failed",
                detail,
                {"result": _result_json(result)},
            )

        version, _ = version_repository.create_or_get_version(
            session,
            tenant_id,
            record.dataset,
            {"columns": columns},
            (change_type or ChangeType(latest.change_type if latest else "first_version")).value,
        )
        result = _set_result(
            result,
            decision=Decision.approved,
            version=version.version_number,
            change_type=change_type,
        )
        previous_results = dict(record.validation_results)
        initial_results = previous_results.get("initial_validation", previous_results)
        history = list(previous_results.get("approval_history", []))
        history.append(
            {
                "approved_by": approval.approved_by,
                "columns": [item.model_dump(mode="json", exclude_unset=True) for item in approval.columns or []],
                "approved_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        stored_result = _result_json(result)
        stored_result["initial_validation"] = initial_results
        stored_result["approval_history"] = history
        record.validation_decision = Decision.approved.value
        record.validation_results = stored_result
        record.approved_version_id = version.id
        session.flush()
        return result
