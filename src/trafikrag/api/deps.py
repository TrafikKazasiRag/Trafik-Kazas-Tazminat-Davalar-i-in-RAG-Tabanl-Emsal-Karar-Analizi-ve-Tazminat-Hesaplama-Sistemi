"""FastAPI bağımlılık enjeksiyonu (DB oturumu ve repository'ler)."""
from collections.abc import Generator
from functools import lru_cache

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session, sessionmaker

from trafikrag.db import (
    DecisionRepository,
    FactsRepository,
    ReportRepository,
    UserRepository,
    create_session_factory,
)


@lru_cache(maxsize=1)
def _session_factory() -> sessionmaker[Session]:
    return create_session_factory()


VERITABANI_YOK = "Karar veritabanına şu an ulaşılamıyor."


def get_db_session() -> Generator[Session, None, None]:
    """Her istek için veritabanı oturumu açar ve istek bitince kapatır.

    DATABASE_URL tanımlı değilse (ör. .env oluşturulmamış) 500 yerine 503 döner.
    """
    try:
        factory = _session_factory()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=VERITABANI_YOK) from exc
    session = factory()
    try:
        yield session
    finally:
        session.close()


def get_decision_repo(
    session: Session = Depends(get_db_session),
) -> DecisionRepository:
    return DecisionRepository(session)


def get_facts_repo(
    session: Session = Depends(get_db_session),
) -> FactsRepository:
    return FactsRepository(session)


def get_user_repo(
    session: Session = Depends(get_db_session),
) -> UserRepository:
    return UserRepository(session)


def get_report_repo(
    session: Session = Depends(get_db_session),
) -> ReportRepository:
    return ReportRepository(session)
