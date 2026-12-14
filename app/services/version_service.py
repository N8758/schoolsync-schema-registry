from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.schemas import ChangeType


def _column_map(columns: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(column["source_name"]): dict(column) for column in columns}


def classify_schema_change(
    previous_columns: Sequence[Mapping[str, Any]] | None,
    current_columns: Sequence[Mapping[str, Any]],
) -> ChangeType | None:
    if previous_columns is None:
        return ChangeType.first_version
    previous = _column_map(previous_columns)
    current = _column_map(current_columns)
    if previous == current:
        return None
    previous_names = set(previous)
    current_names = set(current)
    removed = previous_names - current_names
    added = current_names - previous_names
    common = previous_names & current_names

    if added and not removed and all(previous[name] == current[name] for name in common):
        return ChangeType.column_added
    if removed and not added and all(previous[name] == current[name] for name in common):
        return ChangeType.column_removed
    if len(removed) == 1 and len(added) == 1:
        old_column = previous[next(iter(removed))]
        new_column = current[next(iter(added))]
        old_without_name = {key: value for key, value in old_column.items() if key != "source_name"}
        new_without_name = {key: value for key, value in new_column.items() if key != "source_name"}
        if (
            old_column.get("meaning") == new_column.get("meaning")
            and old_column.get("type") == new_column.get("type")
            and old_without_name == new_without_name
            and all(previous[name] == current[name] for name in common)
        ):
            return ChangeType.column_renamed
    if previous_names == current_names:
        widened = False
        valid = True
        for name in previous_names:
            changed_old = dict(previous[name])
            changed_new = dict(current[name])
            old_type = changed_old.pop("type", None)
            new_type = changed_new.pop("type", None)
            changed_old.pop("confidence", None)
            changed_new.pop("confidence", None)
            if old_type == new_type and changed_old == changed_new:
                continue
            if old_type == "integer" and new_type == "decimal" and changed_old == changed_new:
                widened = True
            else:
                valid = False
                break
        if valid and widened:
            return ChangeType.type_widened
    return ChangeType.other


def requires_human_review(
    previous_columns: Sequence[Mapping[str, Any]] | None,
    current_columns: Sequence[Mapping[str, Any]],
    change_type: ChangeType | None,
) -> tuple[bool, list[str]]:
    if previous_columns is None:
        return False, []
    previous = _column_map(previous_columns)
    current = _column_map(current_columns)
    removed = set(previous) - set(current)
    reasons: list[str] = []
    required_removed = [
        name for name in removed if previous[name].get("can_be_empty") is False
    ]
    if required_removed:
        reasons.append("A required column was removed: " + ", ".join(sorted(required_removed)) + ".")

    renamed: dict[str, str] = {}
    if change_type is ChangeType.column_renamed and len(removed) == 1 and len(set(current) - set(previous)) == 1:
        renamed[next(iter(removed))] = next(iter(set(current) - set(previous)))
    old_ids = {
        renamed.get(name, name)
        for name, column in previous.items()
        if column.get("part_of_id") is True
    }
    new_ids = {
        name for name, column in current.items() if column.get("part_of_id") is True
    }
    if old_ids != new_ids:
        reasons.append("The set of ID columns changed.")
    if change_type is ChangeType.other:
        reasons.append("The schema change requires human review.")
    return bool(reasons), reasons
