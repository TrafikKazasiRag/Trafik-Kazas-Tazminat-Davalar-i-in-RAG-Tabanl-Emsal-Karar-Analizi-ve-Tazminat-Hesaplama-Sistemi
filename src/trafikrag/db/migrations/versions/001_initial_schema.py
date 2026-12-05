"""Initial schema: decisions, chunks, extracted_facts, users, reports.

Revision ID: 001_initial_schema
Revises:
Create Date: 2026-12-04
"""
from typing import Sequence, Union

from alembic import op
from pgvector.sqlalchemy import Vector
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "001_initial_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

EMBEDDING_DIM = 1024


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "decisions",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("court", sa.Text(), nullable=False),
        sa.Column("esas_no", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("karar_no", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("date", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("source_url", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column(
            "topics",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "sections",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        if_not_exists=True,
    )
    op.create_index("ix_decisions_court", "decisions", ["court"], if_not_exists=True)
    op.create_index("ix_decisions_esas_no", "decisions", ["esas_no"], if_not_exists=True)
    op.create_index("ix_decisions_karar_no", "decisions", ["karar_no"], if_not_exists=True)
    op.create_index("ix_decisions_date", "decisions", ["date"], if_not_exists=True)
    op.create_index(
        "ix_decisions_topics_gin",
        "decisions",
        ["topics"],
        postgresql_using="gin",
        if_not_exists=True,
    )

    op.create_table(
        "chunks",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("decision_id", sa.Text(), nullable=False),
        sa.Column("section_kind", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("embedding", Vector(EMBEDDING_DIM), nullable=True),
        sa.Column(
            "tsv",
            postgresql.TSVECTOR(),
            sa.Computed(
                "to_tsvector('turkish', text || ' ' || coalesce(metadata->>'esas_no', '') "
                "|| ' ' || coalesce(metadata->>'karar_no', ''))",
                persisted=True,
            ),
            nullable=True,
        ),
        if_not_exists=True,
    )
    op.create_index("ix_chunks_decision_id", "chunks", ["decision_id"], if_not_exists=True)
    op.create_index(
        "ix_chunks_embedding_hnsw",
        "chunks",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
        if_not_exists=True,
    )
    op.create_index(
        "ix_chunks_metadata_gin",
        "chunks",
        ["metadata"],
        postgresql_using="gin",
        if_not_exists=True,
    )
    op.create_index(
        "ix_chunks_tsv",
        "chunks",
        ["tsv"],
        postgresql_using="gin",
        if_not_exists=True,
    )

    op.create_table(
        "extracted_facts",
        sa.Column(
            "decision_id",
            sa.Text(),
            sa.ForeignKey("decisions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("plaintiff_fault", sa.Float(), nullable=True),
        sa.Column("defendant_fault", sa.Float(), nullable=True),
        sa.Column("disability_rate", sa.Float(), nullable=True),
        sa.Column("injury_type", sa.Text(), nullable=True),
        sa.Column(
            "awarded_items",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("outcome", sa.Text(), nullable=True),
        sa.Column("accident_date", sa.Text(), nullable=True),
        sa.Column("age_at_accident", sa.Integer(), nullable=True),
        sa.Column("gender", sa.String(length=1), nullable=True),
        sa.Column("monthly_income", sa.Float(), nullable=True),
        sa.Column("temporary_incapacity_months", sa.Float(), nullable=True),
        sa.Column("caregiver_months", sa.Float(), nullable=True),
        sa.Column("life_table", sa.Text(), nullable=True),
        sa.Column(
            "evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        if_not_exists=True,
    )
    op.create_index(
        "ix_extracted_facts_outcome", "extracted_facts", ["outcome"], if_not_exists=True
    )

    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("full_name", sa.Text(), nullable=True),
        sa.Column("role", sa.String(length=32), nullable=False, server_default=sa.text("'user'")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        if_not_exists=True,
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True, if_not_exists=True)

    op.create_table(
        "reports",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column(
            "case_input",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("summary", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column(
            "citations",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "compensation",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "costs",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "risk",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "warnings",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        if_not_exists=True,
    )
    op.create_index("ix_reports_user_id", "reports", ["user_id"], if_not_exists=True)
    op.create_index("ix_reports_created_at", "reports", ["created_at"], if_not_exists=True)


def downgrade() -> None:
    op.drop_index("ix_reports_created_at", table_name="reports", if_exists=True)
    op.drop_index("ix_reports_user_id", table_name="reports", if_exists=True)
    op.drop_table("reports", if_exists=True)

    op.drop_index("ix_users_email", table_name="users", if_exists=True)
    op.drop_table("users", if_exists=True)

    op.drop_index("ix_extracted_facts_outcome", table_name="extracted_facts", if_exists=True)
    op.drop_table("extracted_facts", if_exists=True)

    op.drop_index("ix_chunks_tsv", table_name="chunks", if_exists=True)
    op.drop_index("ix_chunks_metadata_gin", table_name="chunks", if_exists=True)
    op.drop_index("ix_chunks_embedding_hnsw", table_name="chunks", if_exists=True)
    op.drop_index("ix_chunks_decision_id", table_name="chunks", if_exists=True)
    op.drop_table("chunks", if_exists=True)

    op.drop_index("ix_decisions_topics_gin", table_name="decisions", if_exists=True)
    op.drop_index("ix_decisions_date", table_name="decisions", if_exists=True)
    op.drop_index("ix_decisions_karar_no", table_name="decisions", if_exists=True)
    op.drop_index("ix_decisions_esas_no", table_name="decisions", if_exists=True)
    op.drop_index("ix_decisions_court", table_name="decisions", if_exists=True)
    op.drop_table("decisions", if_exists=True)
