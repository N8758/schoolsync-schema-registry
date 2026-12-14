from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_rejected_column_nullable"
down_revision: Union[str, None] = "0001_initial_application_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("rejected_values", "column_name", existing_type=sa.String(length=255), nullable=True)


def downgrade() -> None:
    op.execute("UPDATE rejected_values SET column_name = '' WHERE column_name IS NULL")
    op.alter_column("rejected_values", "column_name", existing_type=sa.String(length=255), nullable=False)
