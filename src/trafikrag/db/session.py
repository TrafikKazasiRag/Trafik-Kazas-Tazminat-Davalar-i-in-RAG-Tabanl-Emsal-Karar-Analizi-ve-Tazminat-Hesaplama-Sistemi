"""Veritabanı bağlantı (DSN), SQLAlchemy engine ve oturum yönetimi."""
from collections.abc import Generator
from functools import lru_cache
import os

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

DEFAULT_DSN_ENV = "DATABASE_URL"


def to_sqlalchemy_url(dsn: str) -> str:
    """PostgreSQL DSN'ini SQLAlchemy psycopg3 sürücüsü biçimine dönüştürür."""
    if dsn.startswith("postgresql+psycopg://"):
        return dsn
    if dsn.startswith("postgresql://"):
        return dsn.replace("postgresql://", "postgresql+psycopg://", 1)
    if dsn.startswith("postgres://"):
        return dsn.replace("postgres://", "postgresql+psycopg://", 1)
    return dsn


def to_psycopg_dsn(dsn: str) -> str:
    """SQLAlchemy sürücü önekini temizleyerek doğrudan psycopg.connect() uyumlu DSN döner."""
    if dsn.startswith("postgresql+psycopg://"):
        return dsn.replace("postgresql+psycopg://", "postgresql://", 1)
    if dsn.startswith("postgres+psycopg://"):
        return dsn.replace("postgres+psycopg://", "postgresql://", 1)
    return dsn


def get_database_url(env_name: str = DEFAULT_DSN_ENV) -> str:
    """Ortam değişkeninden veritabanı adresini okur ve SQLAlchemy biçiminde döner."""
    raw = os.environ.get(env_name)
    if not raw:
        raise RuntimeError(f"{env_name} ortam değişkeni tanımlı değil")
    return to_sqlalchemy_url(raw)


def create_db_engine(dsn: str | None = None, *, echo: bool = False) -> Engine:
    """SQLAlchemy Engine örneği oluşturur."""
    url = to_sqlalchemy_url(dsn) if dsn else get_database_url()
    return create_engine(url, echo=echo, pool_pre_ping=True)


def create_session_factory(engine: Engine | None = None) -> sessionmaker[Session]:
    """Session fabrikası döner."""
    bind = engine or create_db_engine()
    return sessionmaker(bind=bind, autoflush=False, autocommit=False, expire_on_commit=False)


@lru_cache(maxsize=1)
def get_default_session_factory() -> sessionmaker[Session]:
    """Varsayılan DB oturum fabrikasını tekil (cached) olarak döner."""
    return create_session_factory()


def get_db(
    session_factory: sessionmaker[Session] | None = None,
) -> Generator[Session, None, None]:
    """FastAPI Depends veya with-benzeri kullanım için DB oturumu üretir."""
    factory = session_factory or get_default_session_factory()
    session = factory()
    try:
        yield session
    finally:
        session.close()
