from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_application_tables"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "schema_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("dataset", sa.String(length=255), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("schema_definition", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("change_type", sa.String(length=50), nullable=False),
        sa.Column("previous_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("version_number > 0", name="ck_schema_versions_positive_version"),
        sa.ForeignKeyConstraint(["previous_version_id"], ["schema_versions.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "dataset", "version_number", name="uq_schema_versions_tenant_dataset_version"),
    )
    op.create_index("ix_schema_versions_tenant_dataset", "schema_versions", ["tenant_id", "dataset"], unique=False)

    op.create_table(
        "build_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("dataset", sa.String(length=255), nullable=False),
        sa.Column("version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("version_number", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=30), server_default=sa.text("'queued'"), nullable=False),
        sa.Column("rows_received", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("rows_loaded", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("rows_rejected", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("error_information", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("rows_received >= 0", name="ck_build_jobs_rows_received_nonnegative"),
        sa.CheckConstraint("rows_loaded >= 0", name="ck_build_jobs_rows_loaded_nonnegative"),
        sa.CheckConstraint("rows_rejected >= 0", name="ck_build_jobs_rows_rejected_nonnegative"),
        sa.ForeignKeyConstraint(["version_id"], ["schema_versions.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_build_jobs_tenant_dataset_created", "build_jobs", ["tenant_id", "dataset", "created_at"], unique=False)

    op.create_table(
        "suggestions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("dataset", sa.String(length=255), nullable=False),
        sa.Column("original_columns", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("validation_decision", sa.String(length=30), nullable=False),
        sa.Column("validation_results", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("approved_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(["approved_version_id"], ["schema_versions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_suggestions_tenant_dataset_created", "suggestions", ["tenant_id", "dataset", "created_at"], unique=False)

    op.create_table(
        "clean_table_registry",
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("dataset", sa.String(length=255), nullable=False),
        sa.Column("version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("physical_table_name", sa.String(length=63), nullable=False),
        sa.Column("build_job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("loaded_row_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["build_job_id"], ["build_jobs.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["version_id"], ["schema_versions.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("tenant_id", "dataset", "version_id"),
        sa.UniqueConstraint("physical_table_name", name="uq_clean_registry_physical_table_name"),
    )
    op.create_index("ix_clean_registry_tenant_dataset", "clean_table_registry", ["tenant_id", "dataset"], unique=False)

    op.create_table(
        "rejected_values",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("dataset", sa.String(length=255), nullable=False),
        sa.Column("version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_file", sa.Text(), nullable=False),
        sa.Column("source_row", sa.Integer(), nullable=False),
        sa.Column("column_name", sa.String(length=255), nullable=False),
        sa.Column("original_value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("rejection_reason", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("source_row > 0", name="ck_rejected_values_positive_source_row"),
        sa.ForeignKeyConstraint(["version_id"], ["schema_versions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_rejected_values_tenant_dataset_version", "rejected_values", ["tenant_id", "dataset", "version_id"], unique=False)
    op.create_index("ix_rejected_values_source", "rejected_values", ["source_file", "source_row"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_rejected_values_source", table_name="rejected_values")
    op.drop_index("ix_rejected_values_tenant_dataset_version", table_name="rejected_values")
    op.drop_table("rejected_values")
    op.drop_index("ix_clean_registry_tenant_dataset", table_name="clean_table_registry")
    op.drop_table("clean_table_registry")
    op.drop_index("ix_suggestions_tenant_dataset_created", table_name="suggestions")
    op.drop_table("suggestions")
    op.drop_index("ix_build_jobs_tenant_dataset_created", table_name="build_jobs")
    op.drop_table("build_jobs")
    op.drop_index("ix_schema_versions_tenant_dataset", table_name="schema_versions")
    op.drop_table("schema_versions")
