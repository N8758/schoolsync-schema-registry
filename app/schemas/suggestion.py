from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.common import Column, ColumnType, Meaning

_DATASET_PATTERN = r"^[a-z][a-z0-9_]{0,62}$"
_DATE_FORMATS = {
    "DD/MM/YYYY",
    "MM/DD/YYYY",
    "DD-MM-YYYY",
    "MM-DD-YYYY",
    "YYYY-MM-DD",
    "DD-Mon-YYYY",
}


class Suggestion(BaseModel):
    model_config = ConfigDict(extra="allow")

    tenant_id: str = None
    dataset: str = Field(pattern=_DATASET_PATTERN)
    columns: list[Column] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_columns(self) -> Suggestion:
        source_names = [column.source_name for column in self.columns]
        meanings = [column.meaning for column in self.columns]
        if len(source_names) != len(set(source_names)):
            raise ValueError("columns must have unique source_name values")
        if len(meanings) != len(set(meanings)):
            raise ValueError("columns must have unique meaning values")
        for column in self.columns:
            if column.type is ColumnType.date:
                if column.format is None:
                    raise ValueError("date columns require format")
                if column.format not in _DATE_FORMATS:
                    raise ValueError("date column format is not supported")
        return self


class ColumnOverride(BaseModel):
    model_config = ConfigDict(extra="allow")

    source_name: str
    meaning: Meaning = None
    type: ColumnType = None
    format: str = None
    can_be_empty: bool = None
    part_of_id: bool = None
    empty_values: list[str] = None


class Approval(BaseModel):
    model_config = ConfigDict(extra="allow")

    approved_by: str = None
    columns: list[ColumnOverride] = None
