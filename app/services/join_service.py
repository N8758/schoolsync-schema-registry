from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import ApplicationError
from app.db.models import CleanTableRegistry, SchemaVersion
from app.repositories import clean_repository, join_repository
from app.schemas import JoinDecision, JoinKind, JoinRequest, JoinResult, JoinSide


def _problem(status: int, code: str, title: str, detail: str) -> ApplicationError:
    return ApplicationError(
        status_code=status,
        type_uri=f"urn:schoolsync:problem:{code}",
        title=title,
        detail=detail,
    )


def _resolve_side(
    session: Session, tenant_id: str, side: JoinSide
) -> tuple[SchemaVersion, CleanTableRegistry, dict[str, Any]]:
    if side.version is None:
        selected = clean_repository.latest_built_version(session, tenant_id, side.dataset)
        if selected is None:
            if clean_repository.has_versions(session, tenant_id, side.dataset):
                raise _problem(
                    409,
                    "not_built",
                    "Version not built",
                    "No completed build is available for this dataset.",
                )
            raise _problem(
                404,
                "dataset_not_found",
                "Dataset not found",
                "No schema version was found for this dataset.",
            )
        version, registry = selected
    else:
        version = clean_repository.get_version(session, tenant_id, side.dataset, side.version)
        if version is None:
            raise _problem(
                404,
                "version_not_found",
                "Version not found",
                "The requested schema version was not found.",
            )
        registry = clean_repository.find_registry(session, tenant_id, side.dataset, version.id)
        if registry is None:
            raise _problem(
                409,
                "not_built",
                "Version not built",
                "The requested version has no completed build.",
            )
    column = next(
        (
            item
            for item in version.schema_definition.get("columns", [])
            if item.get("meaning") == side.column.value
        ),
        None,
    )
    if column is None:
        raise _problem(
            422,
            "join_column_not_found",
            "Join column not found",
            "The requested column is not present in the selected schema version.",
        )
    return version, registry, column


def check_join(session: Session, tenant_id: str, request: JoinRequest) -> JoinResult:
    _, left_registry, left_schema_column = _resolve_side(session, tenant_id, request.left)
    _, right_registry, right_schema_column = _resolve_side(session, tenant_id, request.right)
    left_type = left_schema_column.get("type")
    right_type = right_schema_column.get("type")
    if left_type != right_type:
        raise _problem(
            422,
            "join_column_type_mismatch",
            "Join column types do not match",
            "The selected join columns must have the same type.",
        )
    left_rows, left_nonempty, left_distinct = join_repository.dataset_stats(
        session, left_registry.physical_table_name, request.left.column.value, left_type
    )
    right_rows, right_nonempty, right_distinct = join_repository.dataset_stats(
        session, right_registry.physical_table_name, request.right.column.value, right_type
    )
    nonempty_left, matched_left, double_counts = join_repository.join_stats(
        session,
        left_registry.physical_table_name,
        request.left.column.value,
        right_registry.physical_table_name,
        request.right.column.value,
        left_type,
    )
    left_unique = left_nonempty == left_distinct
    right_unique = right_nonempty == right_distinct
    if left_unique and right_unique:
        kind = JoinKind.one_to_one
    elif not left_unique and right_unique:
        kind = JoinKind.many_to_one
    elif left_unique and not right_unique:
        kind = JoinKind.one_to_many
    else:
        kind = JoinKind.many_to_many
    match_rate = matched_left / nonempty_left if nonempty_left else 0.0
    decision = (
        JoinDecision.safe
        if not double_counts and match_rate >= 0.95
        else JoinDecision.unsafe
    )
    return JoinResult(
        left_rows=left_rows,
        right_rows=right_rows,
        left_unique=left_unique,
        right_unique=right_unique,
        match_rate=match_rate,
        kind=kind,
        double_counts=double_counts,
        decision=decision,
    )
