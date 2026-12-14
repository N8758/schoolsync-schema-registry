from datetime import date
from decimal import Decimal

import pytest

from app.services.type_converter import (
    convert_value,
    has_leading_zero,
    is_ambiguous_date,
    is_empty,
)


@pytest.mark.parametrize(
    ("value", "kind", "format", "expected"),
    [
        ("  Alice  ", "text", None, "Alice"),
        ("+0078", "integer", None, 78),
        (".5", "decimal", None, Decimal("0.5")),
        ("78.50", "decimal", None, Decimal("78.50")),
        ("05/07/2026", "date", "DD/MM/YYYY", date(2026, 7, 5)),
        ("2026-07-05", "date", "YYYY-MM-DD", date(2026, 7, 5)),
        ("05-Jul-2026", "date", "DD-Mon-YYYY", date(2026, 7, 5)),
        ("YES", "boolean", None, True),
        ("f", "boolean", None, False),
    ],
)
def test_convert_supported_values(value, kind, format, expected):
    assert convert_value(value, kind, format) == expected


@pytest.mark.parametrize(
    ("value", "kind", "format"),
    [
        ("1,000", "integer", None),
        ("1.0", "integer", None),
        ("1,000.5", "decimal", None),
        ("nope", "decimal", None),
        ("maybe", "boolean", None),
        ("31/02/2026", "date", "DD/MM/YYYY"),
        ("5/7/2026", "date", "DD/MM/YYYY"),
        ("2026-07-05", "date", "DD/MM/YYYY"),
        ("05/07/2026", "date", None),
    ],
)
def test_convert_rejects_invalid_values(value, kind, format):
    with pytest.raises(ValueError):
        convert_value(value, kind, format)


def test_empty_values_and_leading_zero_detection():
    assert is_empty(None)
    assert is_empty("   ")
    assert is_empty(" N/A ", ["N/A"])
    assert not is_empty("0", ["N/A"])
    assert has_leading_zero("000123")
    assert has_leading_zero("07.5")
    assert not has_leading_zero("0")
    assert not has_leading_zero("0.5")
    assert not has_leading_zero("07x")


def test_ambiguous_date_detection():
    assert is_ambiguous_date("05/07/2026", "DD/MM/YYYY")
    assert not is_ambiguous_date("13/07/2026", "DD/MM/YYYY")
    assert not is_ambiguous_date("2026-07-05", "YYYY-MM-DD")
