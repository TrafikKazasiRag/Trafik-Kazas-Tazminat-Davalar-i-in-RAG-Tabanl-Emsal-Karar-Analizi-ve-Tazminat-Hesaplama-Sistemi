"""POST /api/analyze endpoint birim testleri."""
from decimal import Decimal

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


VALID_PAYLOAD = {
    "case_type": "yaralanma",
    "narrative": "Kavşakta kırmızı ışık ihlali sonucu araç çarptı.",
    "accident_type": "carpisma",
    "victim_role": "surucu",
    "seatbelt_or_helmet": True,
    "non_pecuniary_claim": 50000,
    "age": 30,
    "gender": "E",
    "monthly_income": 35000,
    "income_basis": "net",
    "disability_rate": 0.15,
    "plaintiff_fault": 0.0,
    "temporary_incapacity_months": 2,
    "accident_date": "2024-05-10",
}


def test_analyze_death_case_without_other_fields_returns_out_of_scope():
    response = client.post("/api/analyze", json={"case_type": "olum"})
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "kapsam_disi"
    assert "kapsam dışı" in data["message"].lower()


def test_analyze_empty_body_returns_422():
    response = client.post("/api/analyze", json={})
    assert response.status_code == 422


def test_analyze_seatbelt_is_optional_for_driver():
    payload = {**VALID_PAYLOAD, "seatbelt_or_helmet": None}
    response = client.post("/api/analyze", json=payload)
    assert response.status_code == 200
    assert response.json()["status"] == "success"


def test_analyze_unfastened_seatbelt_adds_tbk52_warning():
    payload = {**VALID_PAYLOAD, "seatbelt_or_helmet": False}
    response = client.post("/api/analyze", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert any("TBK m. 52" in w for w in data["calculation_results"]["warnings"])


def test_analyze_unknown_income_uses_minimum_wage_without_monthly_income():
    payload = {**VALID_PAYLOAD, "monthly_income": None, "income_basis": "bilinmiyor"}
    response = client.post("/api/analyze", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert Decimal(data["calculation_results"]["compensation"]["net_total"]) > 0
    assert any("asgari" in w.lower() for w in data["calculation_results"]["warnings"])


def test_analyze_pedestrian_does_not_require_seatbelt():
    payload = {**VALID_PAYLOAD, "victim_role": "yaya", "seatbelt_or_helmet": None}
    response = client.post("/api/analyze", json=payload)
    assert response.status_code == 200
    assert response.json()["status"] == "success"


def test_analyze_fractional_plaintiff_fault_percent_returns_422():
    for fault in (0.125, 1.5, -0.1):
        response = client.post("/api/analyze", json={**VALID_PAYLOAD, "plaintiff_fault": fault})
        assert response.status_code == 422, fault


def test_analyze_accepts_report_style_fault_and_discounts_by_it():
    """%30 kusur (bilirkişi raporlarında sık): kabul edilir ve brüt tutardan %30 indirilir."""
    base = client.post("/api/analyze", json=VALID_PAYLOAD).json()["calculation_results"]["compensation"]
    response = client.post("/api/analyze", json={**VALID_PAYLOAD, "plaintiff_fault": 0.3})
    assert response.status_code == 200
    comp = response.json()["calculation_results"]["compensation"]
    assert comp["gross_total"] == base["gross_total"]
    expected = (Decimal(comp["gross_total"]) * Decimal("0.7")).quantize(Decimal("0.01"))
    assert abs(Decimal(comp["net_total"]) - expected) <= Decimal("0.01")


def test_analyze_full_plaintiff_fault_returns_zero_directly():
    payload = {**VALID_PAYLOAD, "plaintiff_fault": 1.0}
    response = client.post("/api/analyze", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    comp = data["calculation_results"]["compensation"]
    assert comp["gross_total"] == "0.00"
    assert comp["net_total"] == "0.00"
    assert any("%100" in w for w in data["calculation_results"]["warnings"])


def test_analyze_invalid_date_returns_422():
    response = client.post("/api/analyze", json={**VALID_PAYLOAD, "accident_date": "31-12-2024"})
    assert response.status_code == 422


def test_analyze_engine_validation_error_does_not_return_success():
    response = client.post("/api/analyze", json={**VALID_PAYLOAD, "gender": "erkek"})
    assert response.status_code == 200
    data = response.json()
    assert data["status"] != "success"
    assert data["status"] == "error"
    assert len(data["calculation_results"]["errors"]) > 0
    assert data["precedent_citations"] == []
    assert "net_total" not in data["calculation_results"]["compensation"]


def test_analyze_valid_case_returns_method_and_totals():
    response = client.post("/api/analyze", json=VALID_PAYLOAD)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert data["precedent_citations"] == []
    assert data["calculation_results"]["risk"] == "emsal_aranmadi"
    assert data["precedent_analysis"] is None
    assert EMSAL_KAPALI_UYARI in data["calculation_results"]["warnings"]
    comp = data["calculation_results"]["compensation"]
    assert "rule_version" in comp
    assert "net_total" in comp
    assert float(comp["net_total"]) > 0