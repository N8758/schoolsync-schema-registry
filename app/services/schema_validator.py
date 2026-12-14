from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

from app.schemas import CheckResult, Suggestion, SuggestionResult
from app.services.type_converter import convert_value, has_leading_zero, is_ambiguous_date, is_empty

_CONVERSION_THRESHOLD = Decimal("0.001")
_MAX_SAMPLE_ROWS = 10


def _mapping(value: Any) -> Mapping[str, Any]:
    if isinstance(value, Mapping):
        return value
    dump = getattr(value, "model_dump", None)
    if callable(dump):
        dumped = dump(mode="python")
        if isinstance(dumped, Mapping):
            return dumped
    return {}


def _field(value: Any, name: str, default: Any = None) -> Any:
    source = _mapping(value)
    if name in source:
        value = source[name]
    else:
        value = getattr(value, name, default)
    return getattr(value, "value", value)


def _normalized_rows(records: Iterable[Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index, record in enumerate(records, start=1):
        item = _mapping(record)
        raw_data = item.get("row_data")
        if not isinstance(raw_data, Mapping):
            raw_data = {
                key: value
                for key, value in item.items()
                if key not in {"source_file", "source_row", "id", "tenant_id", "dataset", "received_at"}
            }
        source_file = item.get("source_file", "<memory>")
        source_row = item.get("source_row", index)
        try:
            source_row = int(source_row)
        except (TypeError, ValueError):
            source_row = index
        rows.append(
            {
                "source_file": str(source_file),
                "source_row": source_row,
                "row_data": raw_data,
            }
        )
    return sorted(rows, key=lambda row: (row["source_file"], row["source_row"]))


def _identifier(row: Mapping[str, Any]) -> dict[str, Any]:
    return {"source_file": row["source_file"], "source_row": row["source_row"]}


def _unique_identifiers(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    identifiers: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for row in rows:
        identity = (row["source_file"], row["source_row"])
        if identity not in seen:
            seen.add(identity)
            identifiers.append(_identifier(row))
    return identifiers


def _check(
    name: str,
    column: str | None,
    checked: int,
    failed: int,
    passed: bool,
    sample_rows: Iterable[Mapping[str, Any]],
    reason: str,
    failed_values: Iterable[Mapping[str, Any]] = (),
) -> CheckResult:
    rate = failed / checked if checked else 0.0
    details = {
        "check": name,
        "column": column,
        "passed": passed,
        "checked": checked,
        "failed": failed,
        "failure_rate": rate,
        "sample_rows": _unique_identifiers(sample_rows)[:_MAX_SAMPLE_ROWS],
        "reason": reason,
        "failed_values": list(failed_values),
    }
    return CheckResult.model_validate(details)


def _conversion_rate_passes(failed: int, checked: int) -> bool:
    if checked == 0:
        return True
    return Decimal(failed) / Decimal(checked) <= _CONVERSION_THRESHOLD


def _row_value(row: Mapping[str, Any], source_name: str) -> Any:
    return row["row_data"].get(source_name)


def _column_checks(
    column: Any,
    rows: list[dict[str, Any]],
) -> list[CheckResult]:
    source_name = str(_field(column, "source_name", ""))
    value_type = str(_field(column, "type", ""))
    format_value = _field(column, "format")
    empty_values = _field(column, "empty_values", []) or []
    can_be_empty = bool(_field(column, "can_be_empty", True))
    checks: list[CheckResult] = []

    exists = any(source_name in row["row_data"] for row in rows)
    checks.append(
        _check(
            "column_exists",
            source_name,
            1,
            0 if exists else 1,
            exists,
            (),
            f"Source column '{source_name}' appears in at least one raw row."
            if exists
            else f"Source column '{source_name}' appears in no raw rows.",
        )
    )

    non_empty_values = [
        (row, _row_value(row, source_name))
        for row in rows
        if not is_empty(_row_value(row, source_name), empty_values)
    ]
    if value_type != "text":
        failed_values: list[dict[str, Any]] = []
        failed_rows: list[Mapping[str, Any]] = []
        for row, original in non_empty_values:
            try:
                convert_value(original, value_type, format_value)
            except ValueError as exc:
                failed_values.append(
                    {
                        **_identifier(row),
                        "column": source_name,
                        "value": original,
                        "reason": str(exc),
                    }
                )
                failed_rows.append(row)
        checked = len(non_empty_values)
        failed = len(failed_values)
        passes = _conversion_rate_passes(failed, checked)
        rate = failed / checked if checked else 0.0
        if failed == 0:
            reason = f"All {checked} non-empty values convert as {value_type}."
        elif passes:
            reason = (
                f"{failed} of {checked} non-empty values fail conversion "
                f"({rate:.3%}), within the 0.1% threshold."
            )
        else:
            reason = (
                f"{failed} of {checked} non-empty values fail conversion "
                f"({rate:.3%}), above the 0.1% threshold."
            )
        checks.append(
            _check("type_cast", source_name, checked, failed, passes, failed_rows, reason, failed_values)
        )

    if value_type in {"integer", "decimal"}:
        leading_values = [
            {
                **_identifier(row),
                "column": source_name,
                "value": original,
                "reason": "Numeric value has a leading zero followed by another digit.",
            }
            for row, original in non_empty_values
            if has_leading_zero(original)
        ]
        leading_rows = [
            row for row, original in non_empty_values if has_leading_zero(original)
        ]
        checks.append(
            _check(
                "leading_zeros",
                source_name,
                len(non_empty_values),
                len(leading_values),
                not leading_values,
                leading_rows,
                f"{len(leading_values)} values have leading zeros."
                if leading_values
                else "No non-empty numeric values have leading zeros.",
                leading_values,
            )
        )

    if value_type == "date" and format_value in {
        "DD/MM/YYYY",
        "MM/DD/YYYY",
        "DD-MM-YYYY",
        "MM-DD-YYYY",
    }:
        valid_dates: list[tuple[dict[str, Any], Any]] = []
        for row, original in non_empty_values:
            try:
                convert_value(original, value_type, format_value)
            except ValueError:
                continue
            valid_dates.append((row, original))
        ambiguous_values = [
            {
                **_identifier(row),
                "column": source_name,
                "value": original,
                "reason": "Date is also valid when day and month are swapped.",
            }
            for row, original in valid_dates
            if is_ambiguous_date(original, format_value)
        ]
        ambiguous_rows = [
            row for row, original in valid_dates if is_ambiguous_date(original, format_value)
        ]
        fails = bool(valid_dates) and len(ambiguous_values) == len(valid_dates)
        checks.append(
            _check(
                "date_ambiguous",
                source_name,
                len(valid_dates),
                len(ambiguous_values),
                not fails,
                ambiguous_rows if fails else (),
                (
                    "Every value that converts with the proposed format is also valid with day and month swapped."
                    if fails
                    else f"{len(ambiguous_values)} of {len(valid_dates)} valid dates are ambiguous; at least one value distinguishes the date order."
                ),
                ambiguous_values,
            )
        )

    if not can_be_empty:
        missing_rows = [
            row for row in rows if is_empty(_row_value(row, source_name), empty_values)
        ]
        missing_values = [
            {
                **_identifier(row),
                "column": source_name,
                "value": _row_value(row, source_name),
                "reason": "Required column value is empty or missing.",
            }
            for row in missing_rows
        ]
        checks.append(
            _check(
                "not_empty",
                source_name,
                len(rows),
                len(missing_rows),
                not missing_rows,
                missing_rows,
                f"{len(missing_rows)} rows have an empty or missing required value."
                if missing_rows
                else "Every row has a non-empty required value.",
                missing_values,
            )
        )
    return checks


def _id_checks(columns: list[Any], rows: list[dict[str, Any]]) -> list[CheckResult]:
    id_columns = [column for column in columns if bool(_field(column, "part_of_id", False))]
    present = bool(id_columns)
    checks = [
        _check(
            "id_present",
            None,
            1,
            0 if present else 1,
            present,
            (),
            "At least one column is part of the ID."
            if present
            else "No column is marked as part of the ID.",
        )
    ]
    if not present:
        return checks

    id_values_by_row: list[tuple[dict[str, Any], list[Any], bool]] = []
    empty_rows: list[dict[str, Any]] = []
    empty_values: list[dict[str, Any]] = []
    for row in rows:
        values: list[Any] = []
        missing_components: list[tuple[str, Any]] = []
        for column in id_columns:
            source_name = str(_field(column, "source_name", ""))
            original = _row_value(row, source_name)
            values.append(original)
            column_empty_values = _field(column, "empty_values", []) or []
            if is_empty(original, column_empty_values):
                missing_components.append((source_name, original))
                empty_values.append(
                    {
                        **_identifier(row),
                        "column": source_name,
                        "value": original,
                        "reason": "Composite ID component is empty or missing.",
                    }
                )
        complete = not missing_components
        id_values_by_row.append((row, values, complete))
        if missing_components:
            empty_rows.append(row)

    checks.append(
        _check(
            "id_not_empty",
            None,
            len(rows),
            len(empty_rows),
            not empty_rows,
            empty_rows,
            f"{len(empty_rows)} rows have at least one empty composite ID component."
            if empty_rows
            else "Every row has all composite ID components.",
            empty_values,
        )
    )

    seen: dict[tuple[str, ...], dict[str, Any]] = {}
    duplicate_rows: list[dict[str, Any]] = []
    duplicate_values: list[dict[str, Any]] = []
    checked = 0
    for row, values, complete in id_values_by_row:
        if not complete:
            continue
        checked += 1
        composite = tuple(str(value).strip() for value in values)
        first_row = seen.get(composite)
        if first_row is None:
            seen[composite] = row
            continue
        duplicate_rows.append(row)
        duplicate_values.append(
            {
                **_identifier(row),
                "column": None,
                "columns": [str(_field(column, "source_name", "")) for column in id_columns],
                "value": values,
                "first_seen": _identifier(first_row),
                "reason": "Composite ID repeats an earlier row.",
            }
        )
    checks.append(
        _check(
            "id_unique",
            None,
            checked,
            len(duplicate_rows),
            not duplicate_rows,
            duplicate_rows,
            f"{len(duplicate_rows)} complete composite IDs repeat an earlier row."
            if duplicate_rows
            else "All complete composite IDs are unique.",
            duplicate_values,
        )
    )
    return checks


def validate_suggestion(
    suggestion: Suggestion | Mapping[str, Any],
    rows: Iterable[Any],
    suggestion_id: str,
) -> SuggestionResult:
    suggestion_model = (
        suggestion
        if isinstance(suggestion, Suggestion)
        else Suggestion.model_validate(suggestion)
    )
    normalized_rows = _normalized_rows(rows)
    columns = list(suggestion_model.columns)
    checks: list[CheckResult] = []
    for column in columns:
        checks.extend(_column_checks(column, normalized_rows))
    checks.extend(_id_checks(columns, normalized_rows))

    missing_columns = [check for check in checks if check.check == "column_exists" and not check.passed]
    if missing_columns:
        decision = "rejected"
    elif any(not check.passed for check in checks):
        decision = "needs_review"
    else:
        decision = "approved"
    reasons = [check.reason for check in checks if not check.passed]
    return SuggestionResult.model_validate(
        {
            "suggestion_id": suggestion_id,
            "dataset": suggestion_model.dataset,
            "decision": decision,
            "version": None,
            "change_type": None,
            "checks": checks,
            "reasons": reasons,
        }
    )
