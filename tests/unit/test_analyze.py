"""POST /api/analyze endpoint birim testleri."""
import pytest
from fastapi.testclient import TestClient

from trafikrag.api.main import app
from trafikrag.api.routers.analyze import EMSAL_KAPALI_UYARI, get_precedent_backend

client = TestClient(app)


@pytest.fixture(autouse=True)
def _no_precedent_backend():
    """Bu dosyadaki testler emsal tarafı olmadan (veritabanı ve Ollama yok) çalışır."""
    app.dependency_overrides[get_precedent_backend] = lambda: None
    yield
    app.dependency_overrides.pop(get_precedent_backend, None)


def test_analyze_empty_body_returns_200_and_empty_citations():
    response = client.post("/api/analyze", json={})
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert data["precedent_citations"] == []
    assert data["calculation_results"]["risk"] == "emsal_aranmadi"
    assert data["precedent_analysis"] is None
    assert EMSAL_KAPALI_UYARI in data["calculation_results"]["warnings"]


def test_analyze_invalid_date_returns_422():
    response = client.post("/api/analyze", json={"accident_date": "31-12-2024"})
    assert response.status_code == 422


def test_analyze_engine_validation_error_does_not_return_success():
    response = client.post("/api/analyze", json={"gender": "erkek"})
    assert response.status_code == 200
    data = response.json()
    assert data["status"] != "success"
    assert data["status"] == "error"
    assert len(data["calculation_results"]["errors"]) > 0
    assert data["precedent_citations"] == []
    assert "net_total" not in data["calculation_results"]["compensation"]


def test_analyze_valid_case_returns_method_and_totals():
    payload = {
        "accident_type": "carpisma",
        "victim_role": "surucu",
        "age": 30,
        "gender": "E",
        "monthly_income": 35000,
        "income_basis": "net",
        "disability_rate": 0.15,
        "plaintiff_fault": 0.0,
        "temporary_incapacity_months": 2,
        "accident_date": "2024-05-10",
    }
    response = client.post("/api/analyze", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert data["precedent_citations"] == []
    comp = data["calculation_results"]["compensation"]
    assert "rule_version" in comp
    assert "net_total" in comp
    assert float(comp["net_total"]) > 0