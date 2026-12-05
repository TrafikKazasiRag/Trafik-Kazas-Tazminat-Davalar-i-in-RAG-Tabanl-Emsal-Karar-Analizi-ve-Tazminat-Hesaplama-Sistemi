"""Alembic ortam yapılandırması.

Bağlantı adresi `DATABASE_URL` ortam değişkeninden (veya varsa kök `.env` dosyasından) okunur.
"""
from logging.config import fileConfig
import os
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

from trafikrag.db.models import Base
from trafikrag.db.session import to_sqlalchemy_url

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _read_env_file_database_url() -> str | None:
    env_path = Path(__file__).resolve().parents[4] / ".env"
    if not env_path.exists():
        return None
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key.strip() == "DATABASE_URL":
            cleaned = value.strip().strip('"').strip("'")
            if cleaned:
                return cleaned
    return None


def get_url() -> str:
    url = (
        os.environ.get("DATABASE_URL")
        or config.get_main_option("sqlalchemy.url")
        or _read_env_file_database_url()
    )
    if not url:
        raise RuntimeError(
            "DATABASE_URL ortam değişkeni veya .env içinde veritabanı adresi tanımlı değil"
        )
    return to_sqlalchemy_url(url)


def run_migrations_offline() -> None:
    """Bağlantısız (SQL çıktısı) modda migration çalıştırır."""
    url = os.environ.get("DATABASE_URL") or config.get_main_option("sqlalchemy.url")
    context.configure(
        url=to_sqlalchemy_url(url) if url else "postgresql+psycopg://",
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Canlı veritabanına bağlanarak migration çalıştırır."""
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = get_url()

    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
