from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Meaning(str, Enum):
    student_id = "student_id"
    student_name = "student_name"
    class_ = "class"
    section = "section"
    date_of_birth = "date_of_birth"
    admission_date = "admission_date"
    house = "house"
    class_teacher = "class_teacher"
    room = "room"
    class_strength = "class_strength"
    date = "date"
    attendance_status = "attendance_status"
    subject = "subject"
    exam = "exam"
    exam_date = "exam_date"
    marks = "marks"
    max_marks = "max_marks"
    remarks = "remarks"
    other = "other"


class ColumnType(str, Enum):
    text = "text"
    integer = "integer"
    decimal = "decimal"
    date = "date"
    boolean = "boolean"


class ChangeType(str, Enum):
    first_version = "first_version"
    column_added = "column_added"
    column_removed = "column_removed"
    column_renamed = "column_renamed"
    type_widened = "type_widened"
    other = "other"


class Decision(str, Enum):
    approved = "approved"
    needs_review = "needs_review"
    rejected = "rejected"


class CheckName(str, Enum):
    column_exists = "column_exists"
    type_cast = "type_cast"
    leading_zeros = "leading_zeros"
    date_ambiguous = "date_ambiguous"
    not_empty = "not_empty"
    id_present = "id_present"
    id_not_empty = "id_not_empty"
    id_unique = "id_unique"


class Column(BaseModel):
    model_config = ConfigDict(extra="allow")

    source_name: str = Field(min_length=1, max_length=200)
    meaning: Meaning
    type: ColumnType
    format: str = None
    can_be_empty: bool
    part_of_id: bool
    empty_values: list[str] = Field(default_factory=list)
    confidence: float = Field(default=None, ge=0, le=1)


class SampleRow(BaseModel):
    model_config = ConfigDict(extra="allow")

    source_file: str = None
    source_row: int = None


class CheckResult(BaseModel):
    model_config = ConfigDict(extra="allow")

    check: CheckName
    column: str | None
    passed: bool
    checked: int
    failed: int
    failure_rate: float
    sample_rows: list[SampleRow]


class SuggestionResult(BaseModel):
    model_config = ConfigDict(extra="allow")

    suggestion_id: str
    dataset: str
    decision: Decision
    version: int | None
    change_type: ChangeType | None
    checks: list[CheckResult]


class Problem(BaseModel):
    model_config = ConfigDict(extra="allow")

    type: str
    title: str
    status: int
    detail: str
    result: SuggestionResult = None


class PageRows(BaseModel):
    model_config = ConfigDict(extra="allow")

    dataset: str
    version: int
    rows: list[dict[str, Any]]
    next_cursor: str | None


class RejectionReason(str, Enum):
    cannot_convert = "cannot_convert"
    empty_not_allowed = "empty_not_allowed"
    duplicate_id = "duplicate_id"


class RejectedItem(BaseModel):
    model_config = ConfigDict(extra="allow")

    source_file: str
    source_row: int
    column: str | None
    value: str | None
    reason: RejectionReason


class RejectedPage(BaseModel):
    model_config = ConfigDict(extra="allow")

    dataset: str
    version: int
    items: list[RejectedItem]
    next_cursor: str | None


class JoinKind(str, Enum):
    one_to_one = "one_to_one"
    many_to_one = "many_to_one"
    one_to_many = "one_to_many"
    many_to_many = "many_to_many"


class JoinDecision(str, Enum):
    safe = "safe"
    unsafe = "unsafe"


class JoinSide(BaseModel):
    model_config = ConfigDict(extra="allow")

    dataset: str
    column: Meaning
    version: int = None


class JoinRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    left: JoinSide
    right: JoinSide


class JoinResult(BaseModel):
    model_config = ConfigDict(extra="allow")

    left_rows: int
    right_rows: int
    left_unique: bool
    right_unique: bool
    match_rate: float
    kind: JoinKind
    double_counts: bool
    decision: JoinDecision
