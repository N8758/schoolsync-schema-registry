from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class BuildRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    version: int


class BuildAccepted(BaseModel):
    model_config = ConfigDict(extra="allow")

    job_id: str


class JobStatus(str, Enum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"


class Job(BaseModel):
    model_config = ConfigDict(extra="allow")

    job_id: str
    dataset: str
    version: int
    status: JobStatus
    rows_received: int | None
    rows_loaded: int | None
    rows_rejected: int | None
    error: str | None = None


class RowsQuery(BaseModel):
    model_config = ConfigDict(extra="allow")

    version: int = None
    limit: int = Field(default=100, le=1000)
    cursor: str = None


class RejectedQuery(BaseModel):
    model_config = ConfigDict(extra="allow")

    version: int
    limit: int = Field(default=100, le=1000)
    cursor: str = None
