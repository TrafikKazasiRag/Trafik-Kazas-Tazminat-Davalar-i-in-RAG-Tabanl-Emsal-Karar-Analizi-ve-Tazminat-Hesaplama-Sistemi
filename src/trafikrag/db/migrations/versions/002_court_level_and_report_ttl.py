"""Add court_level to decisions and expires_at to reports.

Revision ID: 002_court_level_and_report_ttl
Revises: 001_initial_schema
Create Date: 2026-12-05
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "002_court_level_and_report_ttl"
down_revision: Union[str, Sequence[str], None] = "001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "decisions",
        sa.Column(
            "court_level",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'diger'"),
        ),
        if_not_exists=True,
    )
    op.create_index(
        "ix_decisions_court_level",
        "decisions",
        ["court_level"],
        if_not_exists=True,
    )

    op.add_column(
        "reports",
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        if_not_exists=True,
    )
    op.create_index(
        "ix_reports_expires_at",
        "reports",
        ["expires_at"],
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_index("ix_reports_expires_at", table_name="reports", if_exists=True)
    op.drop_column("reports", "expires_at", if_exists=True)

    op.drop_index("ix_decisions_court_level", table_name="decisions", if_exists=True)
    op.drop_column("decisions", "court_level", if_exists=True)
