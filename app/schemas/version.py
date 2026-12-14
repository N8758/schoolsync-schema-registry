from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.schemas.common import ChangeType, Column


class VersionSummary(BaseModel):
    model_config = ConfigDict(extra="allow")

    version: int
    change_type: ChangeType
    created_at: datetime


class VersionList(BaseModel):
    model_config = ConfigDict(extra="allow")

    dataset: str
    versions: list[VersionSummary]


class VersionDetail(BaseModel):
    model_config = ConfigDict(extra="allow")

    dataset: str
    version: int
    change_type: ChangeType
    columns: list[Column]
    created_at: datetime


class ActivationResult(BaseModel):
    model_config = ConfigDict(extra="allow")

    dataset: str
    active_version: int
