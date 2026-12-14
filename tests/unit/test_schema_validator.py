import json

import pytest
from pydantic import ValidationError

from app.schemas import Suggestion
from app.services.schema_validator import validate_suggestion


def column(
    source_name,
    meaning,
    kind="text",
    *,
    required=False,
    part_of_id=False,
    format=None,
    empty_values=None,
):
    item = {
        "source_name": source_name,
        "meaning": meaning,
        "type": kind,
        "can_be_empty": not required,
        "part_of_id": part_of_id,
    }
    if format is not None:
        item["format"] = format
    if empty_values is not None:
        item["empty_values"] = empty_values
    return item


def suggestion(*columns):
    return Suggestion.model_validate({"dataset": "records", "columns": list(columns)})


def raw_row(row_number, **row_data):
    return {
        "source_file": "school.csv",
        "source_row": row_number,
        "row_data": row_data,
    }


def check(result, name, column_name=None):
    return next(
        item
        for item in result.checks
        if item.check.value == name and item.column == column_name
    )


def test_valid_text_integer_decimal_date_and_boolean_values_approve():
    spec = suggestion(
        column("id", "student_id", "integer", part_of_id=True),
        column("name", "student_name", "text"),
        column("score", "marks", "decimal"),
        column("dob", "date_of_birth", "date", format="YYYY-MM-DD"),
        column("active", "attendance_status", "boolean"),
    )
    result = validate_suggestion(
        spec,
        [
            raw_row(
                1,
                id="81",
                name="  Morgan ",
                score="78.5",
                dob="2010-05-21",
                active="yes",
            )
        ],
        "s-valid",
    )
    assert result.decision.value == "approved"
    assert check(result, "type_cast", "id").passed
    assert check(result, "type_cast", "score").passed
    assert check(result, "type_cast", "dob").passed
    assert check(result, "type_cast", "active").passed


@pytest.mark.parametrize(
    ("total", "failures", "expected_pass"),
    [(2000, 1, True), (1000, 1, True), (1000, 2, False)],
)
def test_conversion_failure_rate_threshold(total, failures, expected_pass):
    spec = suggestion(
        column("id", "student_id", part_of_id=True),
        column("count", "class_strength", "integer"),
    )
    rows = [raw_row(index + 1, id=f"id-{index}", count="invalid" if index < failures else "10") for index in range(total)]
    result = validate_suggestion(spec, rows, "s-threshold")
    cast_check = check(result, "type_cast", "count")
    assert cast_check.checked == total
    assert cast_check.failed == failures
    assert cast_check.passed is expected_pass
    assert len(cast_check.failed_values) == failures
    assert (result.decision.value == "needs_review") is (not expected_pass)


def test_leading_zero_numeric_id_requires_review_and_keeps_rows():
    spec = suggestion(column("student_number", "student_id", "integer", part_of_id=True))
    result = validate_suggestion(
        spec,
        [raw_row(3, student_number="000123"), raw_row(1, student_number="07")],
        "s-zero",
    )
    leading = check(result, "leading_zeros", "student_number")
    assert result.decision.value == "needs_review"
    assert leading.failed == 2
    assert [entry["source_row"] for entry in leading.failed_values] == [1, 3]
    assert leading.failed_values[0]["value"] == "07"


def test_invalid_calendar_date_is_preserved_as_failed_conversion():
    spec = suggestion(
        column("id", "student_id", part_of_id=True),
        column("exam_date", "date", "date", format="DD/MM/YYYY"),
    )
    result = validate_suggestion(
        spec,
        [raw_row(5, id="a", exam_date="31/02/2026")],
        "s-date-invalid",
    )
    cast_check = check(result, "type_cast", "exam_date")
    assert result.decision.value == "needs_review"
    assert cast_check.failed_values[0]["value"] == "31/02/2026"
    assert cast_check.failed_values[0]["source_row"] == 5
    with pytest.raises(ValidationError):
        suggestion(column("exam_date", "date", "date", format="YYYY/MM/DD"))
    with pytest.raises(ValidationError):
        suggestion(column("exam_date", "date", "date"))


def test_ambiguous_day_first_dates_require_review_when_all_valid_values_ambiguous():
    spec = suggestion(
        column("id", "student_id", part_of_id=True),
        column("exam_date", "date", "date", format="DD/MM/YYYY"),
    )
    all_ambiguous = validate_suggestion(
        spec,
        [raw_row(1, id="a", exam_date="05/07/2026"), raw_row(2, id="b", exam_date="06/08/2026")],
        "s-ambiguous",
    )
    mixed = validate_suggestion(
        spec,
        [raw_row(1, id="a", exam_date="05/07/2026"), raw_row(2, id="b", exam_date="13/08/2026")],
        "s-mixed-dates",
    )
    assert not check(all_ambiguous, "date_ambiguous", "exam_date").passed
    assert all_ambiguous.decision.value == "needs_review"
    assert check(mixed, "date_ambiguous", "exam_date").passed
    assert mixed.decision.value == "approved"


def test_required_column_reports_empty_missing_and_custom_empty_values():
    spec = suggestion(
        column("id", "student_id", part_of_id=True),
        column("room", "room", required=True, empty_values=["N/A"]),
    )
    result = validate_suggestion(
        spec,
        [
            raw_row(1, id="a", room=""),
            raw_row(2, id="b", room="   "),
            raw_row(3, id="c", room=None),
            raw_row(4, id="d"),
            raw_row(5, id="e", room="N/A"),
            raw_row(6, id="f", room="101"),
        ],
        "s-required",
    )
    required = check(result, "not_empty", "room")
    assert result.decision.value == "needs_review"
    assert required.failed == 5
    assert [item["source_row"] for item in required.failed_values] == [1, 2, 3, 4, 5]
    assert required.failed_values[2]["value"] is None
    assert required.failed_values[3]["value"] is None


def test_composite_id_uses_combined_values_for_uniqueness():
    spec = suggestion(
        column("student", "student_id", part_of_id=True),
        column("section", "section", part_of_id=True),
    )
    result = validate_suggestion(
        spec,
        [raw_row(1, student="7", section="A"), raw_row(2, student="7", section="B")],
        "s-composite-unique",
    )
    assert result.decision.value == "approved"
    assert check(result, "id_unique").checked == 2
    assert check(result, "id_unique").failed == 0


def test_composite_id_duplicate_is_deterministic_and_identifies_later_row():
    spec = suggestion(
        column("student", "student_id", part_of_id=True),
        column("section", "section", part_of_id=True),
    )
    result = validate_suggestion(
        spec,
        [
            raw_row(3, student="7", section="A"),
            raw_row(1, student="7", section="A"),
            raw_row(2, student="7", section="B"),
        ],
        "s-composite-duplicate",
    )
    unique = check(result, "id_unique")
    assert result.decision.value == "needs_review"
    assert unique.failed == 1
    assert unique.failed_values[0]["source_row"] == 3
    assert unique.failed_values[0]["first_seen"]["source_row"] == 1
    assert unique.failed_values[0]["value"] == ["7", "A"]


def test_composite_id_empty_component_fails_and_is_excluded_from_uniqueness():
    spec = suggestion(
        column("student", "student_id", part_of_id=True),
        column("section", "section", part_of_id=True),
    )
    result = validate_suggestion(
        spec,
        [raw_row(1, student="7", section="A"), raw_row(2, student="7", section="")],
        "s-composite-empty",
    )
    assert result.decision.value == "needs_review"
    assert check(result, "id_not_empty").failed == 1
    assert check(result, "id_unique").checked == 1
    assert check(result, "id_unique").failed == 0
    assert check(result, "id_not_empty").failed_values[0]["column"] == "section"


def test_multiple_simultaneous_failures_are_reported():
    spec = suggestion(
        column("student", "student_id", "integer", required=True, part_of_id=True),
        column("section", "section", part_of_id=True),
        column("score", "marks", "decimal"),
    )
    result = validate_suggestion(
        spec,
        [
            raw_row(1, student="001", section="A", score="bad"),
            raw_row(2, student="001", section="A", score="2.5"),
            raw_row(3, student="", section="B", score="3"),
        ],
        "s-multiple",
    )
    assert result.decision.value == "needs_review"
    failed_names = {item.check.value for item in result.checks if not item.passed}
    assert {"leading_zeros", "type_cast", "not_empty", "id_not_empty", "id_unique"} <= failed_names


def test_empty_dataset_and_present_but_empty_column():
    spec = suggestion(
        column("id", "student_id", "integer", part_of_id=True),
        column("code", "other", "integer"),
    )
    empty = validate_suggestion(spec, [], "s-empty")
    assert empty.decision.value == "rejected"
    assert check(empty, "type_cast", "id").checked == 0
    assert check(empty, "type_cast", "id").passed
    present_empty = validate_suggestion(
        spec,
        [raw_row(1, id=None, code="  ")],
        "s-present-empty",
    )
    assert present_empty.decision.value == "needs_review"
    assert check(present_empty, "column_exists", "id").passed
    assert check(present_empty, "type_cast", "id").checked == 0


def test_all_columns_missing_rejects_suggestion():
    spec = suggestion(
        column("student", "student_id", part_of_id=True),
        column("name", "student_name"),
    )
    result = validate_suggestion(spec, [raw_row(1, something_else="value")], "s-rejected")
    assert result.decision.value == "rejected"
    assert not check(result, "column_exists", "student").passed
    assert not check(result, "column_exists", "name").passed


def test_one_suggested_column_missing_rejects_suggestion():
    spec = suggestion(
        column("student", "student_id", part_of_id=True),
        column("invented", "student_name"),
    )
    result = validate_suggestion(
        spec,
        [raw_row(1, student="101")],
        "s-one-column-missing",
    )
    assert result.decision.value == "rejected"
    assert check(result, "column_exists", "student").passed
    assert not check(result, "column_exists", "invented").passed


def test_failure_details_preserve_original_value_and_row_identifier_and_serialize():
    spec = suggestion(
        column("id", "student_id", part_of_id=True),
        column("age", "class_strength", "integer"),
    )
    result = validate_suggestion(
        spec,
        [raw_row(27, id="a", age=" 12x ")],
        "s-preserve",
    )
    details = check(result, "type_cast", "age").failed_values[0]
    assert details["source_file"] == "school.csv"
    assert details["source_row"] == 27
    assert details["value"] == " 12x "
    serialized = json.loads(result.model_dump_json())
    cast_result = next(
        item
        for item in serialized["checks"]
        if item["check"] == "type_cast" and item["column"] == "age"
    )
    assert cast_result["failed_values"][0]["value"] == " 12x "
    assert cast_result["failed_values"][0]["source_row"] == 27
