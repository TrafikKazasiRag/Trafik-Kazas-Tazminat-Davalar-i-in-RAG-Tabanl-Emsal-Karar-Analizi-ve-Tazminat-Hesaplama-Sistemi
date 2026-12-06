"""Veritabanı modelleri ve DSN yardımcıları için birim testleri."""
import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from trafikrag.adapters.lexical.pg_fts import PgFtsIndex
from trafikrag.adapters.vector_stores.pgvector import EMBEDDING_DIM, PgVectorStore
from trafikrag.db import (
    Base,
    ChunkRecord,
    DecisionRecord,
    ExtractedFactsRecord,
    ReportRecord,
    UserRecord,
    get_database_url,
    to_psycopg_dsn,
    to_sqlalchemy_url,
)


def test_dsn_conversions():
    pg_url = "postgresql://trafik:trafik@localhost:5432/trafikrag"
    sa_url = "postgresql+psycopg://trafik:trafik@localhost:5432/trafikrag"

    assert to_sqlalchemy_url(pg_url) == sa_url
    assert to_sqlalchemy_url(sa_url) == sa_url
    assert to_sqlalchemy_url("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"

    assert to_psycopg_dsn(sa_url) == pg_url
    assert to_psycopg_dsn(pg_url) == pg_url


def test_get_database_url_reads_and_normalizes(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost:5432/db")
    assert get_database_url() == "postgresql+psycopg://u:p@localhost:5432/db"

    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        get_database_url()


def test_pg_adapters_normalize_sqlalchemy_dsn():
    sa_url = "postgresql+psycopg://trafik:trafik@localhost:5432/trafikrag"
    expected = "postgresql://trafik:trafik@localhost:5432/trafikrag"

    assert PgVectorStore(sa_url)._dsn == expected
    assert PgFtsIndex(sa_url)._dsn == expected


def test_expected_tables_registered_on_metadata():
    expected = {"decisions", "chunks", "extracted_facts", "users", "reports"}
    assert expected.issubset(set(Base.metadata.tables))


def test_chunks_table_matches_pgvector_and_pgfts_schema():
    table = ChunkRecord.__table__
    col_names = set(table.columns.keys())
    assert {"id", "decision_id", "section_kind", "text", "metadata", "embedding", "tsv"} == col_names

    index_names = {idx.name for idx in table.indexes}
    assert {
        "ix_chunks_embedding_hnsw",
        "ix_chunks_metadata_gin",
        "ix_chunks_tsv",
        "ix_chunks_decision_id",
    }.issubset(index_names)

    ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))
    assert f"vector({EMBEDDING_DIM})" in ddl.lower()
    assert "generated always as" in ddl.lower()


def test_all_models_compile_postgresql_ddl():
    dialect = postgresql.dialect()
    for model in (DecisionRecord, ChunkRecord, ExtractedFactsRecord, UserRecord, ReportRecord):
        ddl = str(CreateTable(model.__table__).compile(dialect=dialect))
        assert f"CREATE TABLE {model.__tablename__}" in ddl


def test_alembic_initial_migration_generates_valid_offline_sql(capsys):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[2]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "src" / "trafikrag" / "db" / "migrations"))

    command.upgrade(cfg, "head", sql=True)
    sql = capsys.readouterr().out
    assert "CREATE EXTENSION IF NOT EXISTS vector" in sql
    for table_name in ("decisions", "chunks", "extracted_facts", "users", "reports"):
        assert f"CREATE TABLE IF NOT EXISTS {table_name}" in sql
    assert "ix_chunks_embedding_hnsw" in sql
    assert "ix_chunks_tsv" in sql
    assert "court_level" in sql
    assert "expires_at" in sql

    command.downgrade(cfg, "002_court_level_and_report_ttl:base", sql=True)
    down_sql = capsys.readouterr().out
    for table_name in ("reports", "users", "extracted_facts", "chunks", "decisions"):
        assert f"DROP TABLE IF EXISTS {table_name}" in down_sql


def test_detect_court_level():
    from trafikrag.db import detect_court_level

    assert detect_court_level("Yargıtay 4. Hukuk Dairesi") == "yargitay"
    assert detect_court_level("Hukuk Genel Kurulu") == "yargitay"
    assert detect_court_level("İstanbul Bölge Adliye Mahkemesi 9. Hukuk Dairesi") == "bam"
    assert detect_court_level("Antalya 4. Asliye Ticaret Mahkemesi") == "ilk_derece"
    assert detect_court_level("Bilinmeyen Merci") == "diger"


def test_json_safe_converts_decimal_tuple_and_date():
    from datetime import date
    from decimal import Decimal
    import json

    from trafikrag.db.repositories import _json_safe

    payload = {
        "accident_date": date(2025, 4, 1),
        "total": Decimal("123456.78"),
        "wilson_95_ci": (Decimal("0.42"), Decimal("0.88")),
        "nested": [{"amount": Decimal("500.00"), "pair": (1, 2)}],
    }
    converted = _json_safe(payload)
    assert converted == {
        "accident_date": "2025-04-01",
        "total": "123456.78",
        "wilson_95_ci": ["0.42", "0.88"],
        "nested": [{"amount": "500.00", "pair": [1, 2]}],
    }
    # Gerçek JSON serileştirmesinden hatasız geçmeli
    assert json.dumps(converted)


def test_get_db_reuses_cached_default_session_factory(monkeypatch):
    from trafikrag.db import session as db_session_mod

    db_session_mod.get_default_session_factory.cache_clear()
    calls = 0

    class _DummySession:
        def __init__(self):
            self.closed = False

        def close(self):
            self.closed = True

    def _fake_create_session_factory():
        nonlocal calls
        calls += 1
        return _DummySession

    monkeypatch.setattr(db_session_mod, "create_session_factory", _fake_create_session_factory)
    try:
        for _ in range(3):
            gen = db_session_mod.get_db()
            sess = next(gen)
            with pytest.raises(StopIteration):
                next(gen)
            assert sess.closed is True
        assert calls == 1
    finally:
        db_session_mod.get_default_session_factory.cache_clear()
