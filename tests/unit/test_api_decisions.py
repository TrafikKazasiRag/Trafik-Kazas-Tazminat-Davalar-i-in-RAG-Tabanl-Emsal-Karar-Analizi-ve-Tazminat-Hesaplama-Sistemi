"""GET /api/decisions: sahte repository'lerle (veritabanı gerekmez)."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from trafikrag.api.deps import get_decision_repo, get_facts_repo
from trafikrag.api.main import app
from trafikrag.api.routers.decisions import VERITABANI_YOK


def record(i, level="ilk_derece"):
    return SimpleNamespace(
        id=f"karar_{i}", court="Antalya 2. Asliye Ticaret Mahkemesi", court_level=level,
        esas_no=f"2022/{i}", karar_no=f"2026/{i}", date="2026-09-23", source_url=f"uyap-emsal:{i}",
        topics=["yaralanma"],
        sections=[{"kind": "olay", "text": "Kaza 2021'de oldu."}, {"kind": "hukum", "text": "Davanın kabulüne."}],
    )


class FakeDecisions:
    def __init__(self, fail=False):
        self.fail = fail
        self.records = [record(1), record(2), record(3, "bam")]

    def _check(self):
        if self.fail:
            raise OperationalError("SELECT", {}, Exception("bağlantı yok"))

    def list(self, *, court_level=None, limit=50, offset=0, **_):
        self._check()
        rows = [r for r in self.records if court_level in (None, r.court_level)]
        return rows[offset:offset + limit]

    def count(self, *, court_level=None):
        self._check()
        return len([r for r in self.records if court_level in (None, r.court_level)])

    def get(self, decision_id):
        self._check()
        return next((r for r in self.records if r.id == decision_id), None)


class FakeFacts:
    def get(self, decision_id):
        if decision_id != "karar_1":
            return None
        return SimpleNamespace(
            decision_id="karar_1", plaintiff_fault=0.25, defendant_fault=None, disability_rate=0.08,
            injury_type=None, awarded_items={"manevi_tazminat": 40000.0}, outcome="kabul",
            accident_date=None, age_at_accident=None, gender=None, monthly_income=None,
            temporary_incapacity_months=None, caregiver_months=None, life_table=None,
            evidence={"disability_rate": "%8 oranında maluliyet"},
        )


@pytest.fixture
def client():
    decisions = FakeDecisions()
    app.dependency_overrides[get_decision_repo] = lambda: decisions
    app.dependency_overrides[get_facts_repo] = lambda: FakeFacts()
    yield TestClient(app), decisions
    app.dependency_overrides.clear()


def test_list_returns_headers_without_sections(client):
    c, _ = client
    body = c.get("/api/decisions").json()
    assert body["total"] == 3
    item = body["items"][0]
    assert item["decision_id"] == "karar_1"
    assert item["court_short"] == "Antalya 2. ATM"
    assert item["case_no"] == "E. 2022/1, K. 2026/1"
    assert item["court_level"] == "İlk derece"
    assert "sections" not in item


def test_list_filters_by_court_level_and_pages(client):
    c, _ = client
    body = c.get("/api/decisions", params={"court_level": "ilk_derece", "limit": 1, "offset": 1}).json()
    assert body["total"] == 2
    assert [i["decision_id"] for i in body["items"]] == ["karar_2"]


def test_list_rejects_unknown_court_level_and_bad_limit(client):
    c, _ = client
    assert c.get("/api/decisions", params={"court_level": "xx"}).status_code == 422
    assert c.get("/api/decisions", params={"limit": 0}).status_code == 422


def test_detail_has_sections_and_facts(client):
    c, _ = client
    body = c.get("/api/decisions/karar_1").json()
    assert [s["kind"] for s in body["sections"]] == ["olay", "hukum"]
    assert body["topics"] == ["yaralanma"]
    assert body["facts"]["outcome"] == "kabul"
    assert body["facts"]["evidence"]["disability_rate"] == "%8 oranında maluliyet"
    assert "decision_id" not in body["facts"]


def test_detail_without_facts(client):
    c, _ = client
    assert c.get("/api/decisions/karar_2").json()["facts"] is None


def test_detail_not_found(client):
    c, _ = client
    response = c.get("/api/decisions/yok")
    assert response.status_code == 404
    assert response.json()["detail"] == "Karar bulunamadı."


def test_database_unavailable_returns_503(client):
    c, decisions = client
    decisions.fail = True
    for path in ("/api/decisions", "/api/decisions/karar_1"):
        response = c.get(path)
        assert response.status_code == 503
        assert response.json()["detail"] == VERITABANI_YOK


def test_missing_database_url_returns_503_not_500(monkeypatch):
    """DATABASE_URL yoksa (ör. .env oluşturulmamış) bağımlılık 500 yerine 503 döner."""
    from trafikrag.api import deps

    monkeypatch.delenv("DATABASE_URL", raising=False)
    deps._session_factory.cache_clear()
    app.dependency_overrides.clear()
    try:
        c = TestClient(app, raise_server_exceptions=False)
        for path in ("/api/decisions", "/api/decisions/karar_1"):
            response = c.get(path)
            assert response.status_code == 503, path
            assert response.json()["detail"] == VERITABANI_YOK
    finally:
        deps._session_factory.cache_clear()
