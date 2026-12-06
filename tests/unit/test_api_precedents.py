"""POST /api/analyze emsal tarafı: sahte retriever, LLM ve veritabanı ile (ağ ve model gerekmez)."""
import json

import pytest
from fastapi.testclient import TestClient

from trafikrag.api import routers
from trafikrag.api.main import app
from trafikrag.api.routers.analyze import EMSAL_KAPALI_UYARI, get_precedent_backend, get_session_factory
from trafikrag.domain.decision import Chunk, ScoredChunk
from trafikrag.domain.facts import ExtractedFacts
from trafikrag.services.precedents import Corpus, PrecedentBackend

N = 12


class FakeRetriever:
    def __init__(self, fail: bool = False):
        self.fail = fail

    def retrieve(self, query, filters=None, case_type=None):
        if self.fail:
            raise ConnectionError("veritabanı yok")
        return [
            ScoredChunk(
                chunk=Chunk(
                    id=f"c{i}", decision_id=f"karar_{i}", section_kind="gerekce",
                    text=f"Davacının kusuru %{10 + i} olarak belirlenmiştir.",
                    metadata={"topics": ["yaralanma"]},
                ),
                score=1 - i / 100,
            )
            for i in range(N)
        ]


class FakeLLM:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.calls = 0

    def complete(self, prompt, *, system=None, json_schema=None):
        self.calls += 1
        if self.fail:
            raise TimeoutError("ollama yanıt vermedi")
        return json.dumps({"statements": [{
            "text": "Benzer bir kararda davacının kusuru %10 kabul edilmiştir.",
            "chunk_id": "c0",
            "quote": "Davacının kusuru %10 olarak belirlenmiştir",
        }]}, ensure_ascii=False)


def _corpus() -> Corpus:
    facts = {
        f"karar_{i}": ExtractedFacts(decision_id=f"karar_{i}", outcome="kismen_kabul" if i % 3 else "kabul")
        for i in range(N)
    }
    headers = {
        f"karar_{i}": {"court": "Ankara 3. Asliye Ticaret Mahkemesi", "court_level": "ilk_derece",
                       "esas_no": f"2020/{i}", "karar_no": f"2021/{i}", "date": "2021-03-01", "source_url": ""}
        for i in range(N)
    }
    return Corpus(facts=facts, court_levels={k: "ilk_derece" for k in facts}, headers=headers)


class _Session:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(routers.analyze, "load_corpus", lambda session: _corpus())
    app.dependency_overrides[get_session_factory] = lambda: _Session
    yield TestClient(app)
    app.dependency_overrides.pop(get_session_factory, None)
    app.dependency_overrides.pop(get_precedent_backend, None)


PAYLOAD = {
    "case_type": "yaralanma", "narrative": "Yaya olarak geçerken araç çarptı.",
    "age": 30, "gender": "E", "monthly_income": 30000, "income_basis": "net",
    "disability_rate": 0.1, "plaintiff_fault": 0.2, "accident_date": "2024-05-10",
}


def _use(backend):
    app.dependency_overrides[get_precedent_backend] = lambda: backend


def test_precedents_distribution_and_cited_summary(client):
    llm = FakeLLM()
    _use(PrecedentBackend(retriever=FakeRetriever(), llm=llm))
    data = client.post("/api/analyze", json=PAYLOAD).json()
    assert data["status"] == "success"
    pa = data["precedent_analysis"]
    assert pa["status"] == "ok"
    assert pa["retrieved_decisions"] == N
    assert pa["outcome_distribution"]["sample_size"] == N
    assert pa["precedents"][0]["case_no"] == "E. 2020/0, K. 2021/0"
    assert pa["precedents"][0]["court_level"] == "İlk derece"
    assert pa["summary"].endswith("[1]")
    assert data["precedent_citations"][0]["quote"] == "Davacının kusuru %10 olarak belirlenmiştir"
    # hesap özeti emsal özetini içermez; tutarlar yalnızca hesap motorundan
    assert pa["summary"] not in data["calculation_results"]["summary"]
    assert float(data["calculation_results"]["compensation"]["net_total"]) > 0


def test_include_summary_false_skips_llm(client):
    llm = FakeLLM()
    _use(PrecedentBackend(retriever=FakeRetriever(), llm=llm))
    data = client.post("/api/analyze", json={**PAYLOAD, "include_summary": False}).json()
    assert llm.calls == 0
    assert data["precedent_analysis"]["summary"] == ""
    assert data["precedent_analysis"]["precedents"]


def test_llm_failure_keeps_calculation_and_precedents(client):
    _use(PrecedentBackend(retriever=FakeRetriever(), llm=FakeLLM(fail=True)))
    data = client.post("/api/analyze", json=PAYLOAD).json()
    assert data["status"] == "success"
    assert data["precedent_analysis"]["precedents"]
    assert any("özet üretilemedi" in w for w in data["calculation_results"]["warnings"])


def test_retrieval_failure_falls_back_to_calculation_only(client):
    _use(PrecedentBackend(retriever=FakeRetriever(fail=True)))
    data = client.post("/api/analyze", json=PAYLOAD).json()
    assert data["status"] == "success"
    assert data["precedent_analysis"] is None
    assert EMSAL_KAPALI_UYARI in data["calculation_results"]["warnings"]
    assert float(data["calculation_results"]["compensation"]["net_total"]) > 0


def test_death_case_is_out_of_scope_without_search(client):
    _use(PrecedentBackend(retriever=FakeRetriever(fail=True)))
    data = client.post("/api/analyze", json={**PAYLOAD, "case_type": "olum"}).json()
    assert data["status"] == "kapsam_disi"
    assert data["precedent_analysis"] is None
    assert EMSAL_KAPALI_UYARI not in data["calculation_results"]["warnings"]
