from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any


_INTEGER_PATTERN = re.compile(r"^[+-]?\d+$")
_DECIMAL_PATTERN = re.compile(r"^[+-]?(?:\d+(?:\.\d+)?|\.\d+)$")
_LEADING_ZERO_PATTERN = re.compile(r"^[+-]?0\d+(?:\.\d+)?$")
_DATE_FORMATS = {
    "DD/MM/YYYY": ("%d/%m/%Y", re.compile(r"^\d{2}/\d{2}/\d{4}$")),
    "MM/DD/YYYY": ("%m/%d/%Y", re.compile(r"^\d{2}/\d{2}/\d{4}$")),
    "DD-MM-YYYY": ("%d-%m-%Y", re.compile(r"^\d{2}-\d{2}-\d{4}$")),
    "MM-DD-YYYY": ("%m-%d-%Y", re.compile(r"^\d{2}-\d{2}-\d{4}$")),
    "YYYY-MM-DD": ("%Y-%m-%d", re.compile(r"^\d{4}-\d{2}-\d{2}$")),
    "DD-Mon-YYYY": ("%d-%b-%Y", re.compile(r"^\d{2}-[A-Za-z]{3}-\d{4}$")),
}
_ALTERNATE_DATE_FORMATS = {
    "DD/MM/YYYY": "MM/DD/YYYY",
    "MM/DD/YYYY": "DD/MM/YYYY",
    "DD-MM-YYYY": "MM-DD-YYYY",
    "MM-DD-YYYY": "DD-MM-YYYY",
}
_BOOLEAN_VALUES = {
    "y": True,
    "yes": True,
    "true": True,
    "t": True,
    "1": True,
    "n": False,
    "no": False,
    "false": False,
    "f": False,
    "0": False,
}


def is_empty(value: Any, empty_values: tuple[str, ...] | list[str] = ()) -> bool:
    if value is None:
        return True
    normalized = str(value).strip()
    return not normalized or normalized in {item.strip() for item in empty_values}


def convert_value(value: Any, value_type: str, format: str | None = None) -> Any:
    normalized = str(value).strip()
    if value_type == "text":
        return normalized
    if value_type == "integer":
        if not _INTEGER_PATTERN.fullmatch(normalized):
            raise ValueError("expected an optional sign followed by digits")
        return int(normalized)
    if value_type == "decimal":
        if not _DECIMAL_PATTERN.fullmatch(normalized):
            raise ValueError("expected a decimal number without grouping separators")
        try:
            return Decimal(normalized)
        except InvalidOperation as exc:
            raise ValueError("invalid decimal value") from exc
    if value_type == "boolean":
        result = _BOOLEAN_VALUES.get(normalized.lower())
        if result is None:
            raise ValueError("expected y, yes, true, t, 1, n, no, false, f, or 0")
        return result
    if value_type == "date":
        if format not in _DATE_FORMATS:
            raise ValueError("date format is missing or unsupported")
        python_format, pattern = _DATE_FORMATS[format]
        if not pattern.fullmatch(normalized):
            raise ValueError(f"value does not match date format {format}")
        try:
            return datetime.strptime(normalized, python_format).date()
        except ValueError as exc:
            raise ValueError(f"value is not a valid calendar date for {format}") from exc
    raise ValueError(f"unsupported column type: {value_type}")


def has_leading_zero(value: Any) -> bool:
    return bool(_LEADING_ZERO_PATTERN.match(str(value).strip()))


def is_ambiguous_date(value: Any, format: str | None) -> bool:
    alternate_format = _ALTERNATE_DATE_FORMATS.get(format or "")
    if alternate_format is None:
        return False
    try:
        convert_value(value, "date", format)
        convert_value(value, "date", alternate_format)
    except ValueError:
        return False
    return True
