from app.schemas import ChangeType
from app.services.version_service import classify_schema_change, requires_human_review


def col(name, meaning, kind="text", *, required=True, is_id=False):
    return {
        "source_name": name,
        "meaning": meaning,
        "type": kind,
        "can_be_empty": not required,
        "part_of_id": is_id,
        "empty_values": [],
    }


def test_first_version_and_unchanged_schema():
    schema = [col("id", "student_id", is_id=True)]
    assert classify_schema_change(None, schema) is ChangeType.first_version
    assert classify_schema_change(schema, list(reversed(schema))) is None


def test_column_added_and_removed():
    previous = [col("id", "student_id", is_id=True)]
    assert classify_schema_change(previous, previous + [col("name", "student_name")]) is ChangeType.column_added
    assert classify_schema_change(previous + [col("name", "student_name")], previous) is ChangeType.column_removed


def test_integer_to_decimal_is_type_widened():
    before = [col("id", "student_id", is_id=True), col("marks", "marks", "integer")]
    after = [col("id", "student_id", is_id=True), col("marks", "marks", "decimal")]
    assert classify_schema_change(before, after) is ChangeType.type_widened


def test_integer_to_decimal_remains_widened_when_confidence_changes():
    before = [
        {**col("id", "student_id", is_id=True), "confidence": 0.93},
        {**col("marks", "marks", "integer"), "confidence": 0.9},
    ]
    after = [
        {**col("id", "student_id", is_id=True), "confidence": 0.95},
        {**col("marks", "marks", "decimal"), "confidence": 0.93},
    ]
    assert classify_schema_change(before, after) is ChangeType.type_widened


def test_column_rename_requires_same_other_fields_and_type():
    before = [col("id", "student_id", is_id=True), col("Full Name", "student_name")]
    renamed = [col("id", "student_id", is_id=True), col("Name", "student_name")]
    assert classify_schema_change(before, renamed) is ChangeType.column_renamed
    changed = [col("id", "student_id", is_id=True), col("Name", "student_name", "integer")]
    assert classify_schema_change(before, changed) is ChangeType.other


def test_other_changes_and_review_requirements():
    previous = [col("id", "student_id", is_id=True), col("name", "student_name")]
    changed = [col("id", "student_id", is_id=False), col("name", "student_name")]
    change_type = classify_schema_change(previous, changed)
    required, reasons = requires_human_review(previous, changed, change_type)
    assert change_type is ChangeType.other
    assert required
    assert any("ID columns" in reason for reason in reasons)


def test_removing_required_column_and_id_rename_require_human_review():
    previous = [
        col("id", "student_id", required=False, is_id=True),
        col("legal_name", "student_name", required=True),
    ]
    removed = [col("id", "student_id", required=False, is_id=True)]
    removed_type = classify_schema_change(previous, removed)
    review_required, reasons = requires_human_review(previous, removed, removed_type)
    assert removed_type is ChangeType.column_removed
    assert review_required
    assert any("required column" in reason for reason in reasons)

    renamed = [
        col("student_no", "student_id", required=False, is_id=True),
        col("legal_name", "student_name"),
    ]
    rename_type = classify_schema_change(previous, renamed)
    review_required, reasons = requires_human_review(previous, renamed, rename_type)
    assert rename_type is ChangeType.column_renamed
    assert not review_required
    assert reasons == []
