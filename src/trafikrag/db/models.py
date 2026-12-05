"""SQLAlchemy 2.0 ORM modelleri (PostgreSQL + pgvector)."""
from datetime import datetime
import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    Computed,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
    text as sa_text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

EMBEDDING_DIM = 1024  # bge_m3 boyutu


class Base(DeclarativeBase):
    """Tüm ORM modellerinin ortak taban sınıfı."""


class DecisionRecord(Base):
    """Emsal kararların ana kaydı ve bölümleri."""

    __tablename__ = "decisions"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    court: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    court_level: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="diger",
        server_default=sa_text("'diger'"),
        index=True,
    )
    esas_no: Mapped[str] = mapped_column(Text, nullable=False, default="", index=True)
    karar_no: Mapped[str] = mapped_column(Text, nullable=False, default="", index=True)
    date: Mapped[str] = mapped_column(Text, nullable=False, default="", index=True)
    source_url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    topics: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=sa_text("'[]'::jsonb"),
    )
    sections: Mapped[list[dict]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=sa_text("'[]'::jsonb"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    facts: Mapped["ExtractedFactsRecord | None"] = relationship(
        back_populates="decision",
        uselist=False,
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_decisions_topics_gin", "topics", postgresql_using="gin"),
    )


class ChunkRecord(Base):
    """Vektör (pgvector) ve tam metin (pg_fts) arama parçaları.

    `PgVectorStore` ve `PgFtsIndex` adaptörlerinin kullandığı `chunks` tablosuyla
    birebir uyumludur. Doğrudan chunk ekleyen akışları kırmamak için `decision_id`
    üzerinde zorunlu FK kısıtı yerine indeks tutulur.
    """

    __tablename__ = "chunks"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    decision_id: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    section_kind: Mapped[str] = mapped_column(Text, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    chunk_metadata: Mapped[dict] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
        server_default=sa_text("'{}'::jsonb"),
    )
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(EMBEDDING_DIM),
        nullable=True,
    )
    tsv: Mapped[str | None] = mapped_column(
        TSVECTOR,
        Computed(
            "to_tsvector('turkish', text || ' ' || coalesce(metadata->>'esas_no', '') "
            "|| ' ' || coalesce(metadata->>'karar_no', ''))",
            persisted=True,
        ),
        nullable=True,
    )

    __table_args__ = (
        Index(
            "ix_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index("ix_chunks_metadata_gin", "metadata", postgresql_using="gin"),
        Index("ix_chunks_tsv", "tsv", postgresql_using="gin"),
    )


class ExtractedFactsRecord(Base):
    """Kararlardan çıkarılan yapılandırılmış hukuki ve aktüeryal alanlar."""

    __tablename__ = "extracted_facts"

    decision_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("decisions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    plaintiff_fault: Mapped[float | None] = mapped_column(Float, nullable=True)
    defendant_fault: Mapped[float | None] = mapped_column(Float, nullable=True)
    disability_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    injury_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    awarded_items: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=sa_text("'{}'::jsonb"),
    )
    outcome: Mapped[str | None] = mapped_column(Text, nullable=True, index=True)
    accident_date: Mapped[str | None] = mapped_column(Text, nullable=True)
    age_at_accident: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gender: Mapped[str | None] = mapped_column(String(1), nullable=True)
    monthly_income: Mapped[float | None] = mapped_column(Float, nullable=True)
    temporary_incapacity_months: Mapped[float | None] = mapped_column(Float, nullable=True)
    caregiver_months: Mapped[float | None] = mapped_column(Float, nullable=True)
    life_table: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=sa_text("'{}'::jsonb"),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    decision: Mapped[DecisionRecord] = relationship(back_populates="facts")


class UserRecord(Base):
    """Kimlik doğrulama ve rapor sahipliği için kullanıcı tablosu."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    full_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    role: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="user",
        server_default=sa_text("'user'"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=sa_text("true"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    reports: Mapped[list["ReportRecord"]] = relationship(back_populates="user")


class ReportRecord(Base):
    """Kullanıcıların oluşturduğu emsal analiz ve tazminat hesaplama raporları."""

    __tablename__ = "reports"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    case_input: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=sa_text("'{}'::jsonb"),
    )
    summary: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
        server_default=sa_text("''"),
    )
    citations: Mapped[list[dict]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=sa_text("'[]'::jsonb"),
    )
    compensation: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=sa_text("'{}'::jsonb"),
    )
    costs: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=sa_text("'{}'::jsonb"),
    )
    risk: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=sa_text("'{}'::jsonb"),
    )
    warnings: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=sa_text("'[]'::jsonb"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True,
    )

    user: Mapped[UserRecord | None] = relationship(back_populates="reports")
