"""Repository katmanı için canlı PostgreSQL entegrasyon testleri.

Her test bir transaction içinde çalışır ve sonunda rollback yapar; veritabanı temiz kalır.
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import os

import pytest
from sqlalchemy.orm import Session

from trafikrag.db import (
    DecisionRepository,
    FactsRepository,
    ReportRepository,
    UserRepository,
    create_db_engine,
)
from trafikrag.domain.analysis import AnalysisResult, CaseInput, Citation
from trafikrag.domain.decision import Decision, Section
from trafikrag.domain.facts import ExtractedFacts

pytestmark = pytest.mark.integration


@pytest.fixture
def db_session():
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        pytest.skip("DATABASE_URL tanımlı değil")
    engine = create_db_engine(dsn)
    try:
        conn = engine.connect()
    except Exception as exc:
        pytest.skip(f"Veritabanına bağlanılamadı: {exc}")
    tx = conn.begin()
    session = Session(bind=conn)
    try:
        yield session
    finally:
        session.close()
        tx.rollback()
        conn.close()
        engine.dispose()


def test_decision_repository_upsert_filter_and_domain_roundtrip(db_session):
    repo = DecisionRepository(db_session)
    d1 = Decision(
        id="it_repo_d1",
        court="Yargıtay 4. Hukuk Dairesi",
        esas_no="2022/100",
        karar_no="2023/200",
        date="2023-05-10",
        source_url="https://example.com/1",
        sections=[Section(kind="olay", text="Kaza özeti"), Section(kind="hukum", text="Kabul")],
    )
    d2 = Decision(
        id="it_repo_d2",
        court="İstanbul Bölge Adliye Mahkemesi 9. Hukuk Dairesi",
        esas_no="2021/50",
        karar_no="2021/90",
        date="2021-08-20",
        source_url="",
        sections=[Section(kind="gerekce", text="Gerekçe metni")],
    )

    written = repo.upsert_many(
        [d1, d2],
        topics_by_id={"it_repo_d1": ["maluliyet", "kusur"], "it_repo_d2": ["deger_kaybi"]},
    )
    assert written == 2

    # Güncelleme (upsert) aynı id üzerinde yeni kayıt oluşturmamalı
    d1_updated = Decision(
        id="it_repo_d1",
        court="Yargıtay 4. Hukuk Dairesi",
        esas_no="2022/100",
        karar_no="2023/200",
        date="2023-05-10",
        source_url="https://example.com/1-v2",
        sections=[Section(kind="hukum", text="Kısmen kabul")],
    )
    rec = repo.upsert(d1_updated, topics=["maluliyet"])
    assert rec.source_url == "https://example.com/1-v2"
    assert rec.court_level == "yargitay"

    by_level = [r.id for r in repo.list(court_level="yargitay")]
    assert "it_repo_d1" in by_level
    assert "it_repo_d2" not in by_level
    assert repo.count(court_level="yargitay") == len(by_level)

    domain = repo.to_domain(rec)
    assert domain.id == "it_repo_d1"
    assert len(domain.sections) == 1
    assert domain.sections[0].text == "Kısmen kabul"

    by_topic = [r.id for r in repo.list(topic="maluliyet")]
    assert "it_repo_d1" in by_topic
    assert "it_repo_d2" not in by_topic

    by_date = [r.id for r in repo.list(date_from="2023-01-01", date_to="2023-12-31")]
    assert "it_repo_d1" in by_date
    assert "it_repo_d2" not in by_date

    assert repo.delete("it_repo_d2") is True
    assert repo.get("it_repo_d2") is None


def test_facts_repository_upsert_and_cascade(db_session):
    decisions = DecisionRepository(db_session)
    facts_repo = FactsRepository(db_session)

    decisions.upsert(
        Decision(
            id="it_repo_facts_d1",
            court="4. Hukuk Dairesi",
            esas_no="2023/1",
            karar_no="2024/2",
            date="2024-01-15",
            source_url="",
        )
    )
    facts = ExtractedFacts(
        decision_id="it_repo_facts_d1",
        plaintiff_fault=0.25,
        defendant_fault=0.75,
        disability_rate=0.18,
        injury_type="kalici_maluliyet",
        awarded_items={"surekli_is_goremezlik": 450000.0},
        outcome="kismen_kabul",
        age_at_accident=34,
        gender="E",
        life_table="TRH-2010",
        evidence={"disability_rate": "%18 maluliyet raporu"},
    )
    rec = facts_repo.upsert(facts)
    assert rec.outcome == "kismen_kabul"

    batch = facts_repo.get_many(["it_repo_facts_d1", "nonexistent_id"])
    assert set(batch.keys()) == {"it_repo_facts_d1"}
    assert batch["it_repo_facts_d1"].outcome == "kismen_kabul"
    assert facts_repo.get_many([]) == {}

    roundtrip = facts_repo.to_domain(rec)
    assert roundtrip == facts

    # Karar silinince facts CASCADE ile silinmeli
    decisions.delete("it_repo_facts_d1")
    db_session.expire_all()
    assert facts_repo.get("it_repo_facts_d1") is None


def test_user_and_report_repositories(db_session):
    users = UserRepository(db_session)
    reports = ReportRepository(db_session)

    user = users.create(
        email="Avukat@Example.com",
        password_hash="hashed-pw",
        full_name="Test Avukat",
    )
    assert user.email == "avukat@example.com"
    assert users.get_by_email("AVUKAT@example.com") is user

    case = CaseInput(
        narrative="Yaya geçidinde çarpma",
        age=32,
        gender="K",
        disability_rate=0.15,
        plaintiff_fault=0.0,
        accident_date=date(2025, 3, 10),
    )
    result = AnalysisResult(
        summary="Emsal karar özeti",
        citations=[Citation(decision_id="d1", chunk_id="d1_0", quote="kusursuz")],
        compensation={"total": Decimal("320000.50")},
        costs={"harc": Decimal("5000.25")},
        risk={"proportion": Decimal("0.80"), "wilson_95_ci": (Decimal("0.62"), Decimal("0.91"))},
        warnings=["Gelir bilinmiyor: asgari ücret kullanılacak"],
    )
    report = reports.create(
        case_input=case,
        result=result,
        user_id=user.id,
        title="Örnek Trafik Kazası Analizi",
    )
    assert report.case_input["accident_date"] == "2025-03-10"
    assert report.compensation["total"] == "320000.50"
    assert report.costs["harc"] == "5000.25"
    assert report.risk["wilson_95_ci"] == ["0.62", "0.91"]

    user_reports = reports.list_by_user(user.id)
    assert [r.id for r in user_reports] == [report.id]

    now = datetime.now(timezone.utc)
    expired = reports.create(
        case_input=case,
        result=result,
        user_id=user.id,
        title="Süresi Dolmuş Rapor",
        expires_at=now - timedelta(minutes=1),
    )
    deleted = reports.delete_expired(now=now)
    assert deleted >= 1
    assert reports.get(expired.id) is None
    assert reports.get(report.id) is not None

    assert reports.delete(report.id) is True
    assert reports.get(report.id) is None
