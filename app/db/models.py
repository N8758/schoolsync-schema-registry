from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class SchemaVersion(Base):
    __tablename__ = "schema_versions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "dataset", "version_number", name="uq_schema_versions_tenant_dataset_version"),
        CheckConstraint("version_number > 0", name="ck_schema_versions_positive_version"),
        Index("ix_schema_versions_tenant_dataset", "tenant_id", "dataset"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(String(100), nullable=False)
    dataset: Mapped[str] = mapped_column(String(255), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    schema_definition: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    change_type: Mapped[str] = mapped_column(String(50), nullable=False)
    previous_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schema_versions.id", ondelete="RESTRICT")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class BuildJob(Base):
    __tablename__ = "build_jobs"
    __table_args__ = (
        CheckConstraint("rows_received >= 0", name="ck_build_jobs_rows_received_nonnegative"),
        CheckConstraint("rows_loaded >= 0", name="ck_build_jobs_rows_loaded_nonnegative"),
        CheckConstraint("rows_rejected >= 0", name="ck_build_jobs_rows_rejected_nonnegative"),
        Index("ix_build_jobs_tenant_dataset_created", "tenant_id", "dataset", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(String(100), nullable=False)
    dataset: Mapped[str] = mapped_column(String(255), nullable=False)
    version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schema_versions.id", ondelete="RESTRICT")
    )
    version_number: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'queued'"))
    rows_received: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    rows_loaded: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    rows_rejected: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    error_information: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Suggestion(Base):
    __tablename__ = "suggestions"
    __table_args__ = (
        Index("ix_suggestions_tenant_dataset_created", "tenant_id", "dataset", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(String(100), nullable=False)
    dataset: Mapped[str] = mapped_column(String(255), nullable=False)
    original_columns: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    validation_decision: Mapped[str] = mapped_column(String(30), nullable=False)
    validation_results: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    approved_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schema_versions.id", ondelete="SET NULL")
    )


class CleanTableRegistry(Base):
    __tablename__ = "clean_table_registry"
    __table_args__ = (
        UniqueConstraint("physical_table_name", name="uq_clean_registry_physical_table_name"),
        Index("ix_clean_registry_tenant_dataset", "tenant_id", "dataset"),
    )

    tenant_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    dataset: Mapped[str] = mapped_column(String(255), primary_key=True)
    version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schema_versions.id", ondelete="RESTRICT"), primary_key=True
    )
    physical_table_name: Mapped[str] = mapped_column(String(63), nullable=False)
    build_job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("build_jobs.id", ondelete="RESTRICT"), nullable=False
    )
    loaded_row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class RejectedValue(Base):
    __tablename__ = "rejected_values"
    __table_args__ = (
        CheckConstraint("source_row > 0", name="ck_rejected_values_positive_source_row"),
        Index("ix_rejected_values_tenant_dataset_version", "tenant_id", "dataset", "version_id"),
        Index("ix_rejected_values_source", "source_file", "source_row"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(String(100), nullable=False)
    dataset: Mapped[str] = mapped_column(String(255), nullable=False)
    version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schema_versions.id", ondelete="CASCADE"), nullable=False
    )
    source_file: Mapped[str] = mapped_column(Text, nullable=False)
    source_row: Mapped[int] = mapped_column(Integer, nullable=False)
    column_name: Mapped[str | None] = mapped_column(String(255))
    original_value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    rejection_reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
