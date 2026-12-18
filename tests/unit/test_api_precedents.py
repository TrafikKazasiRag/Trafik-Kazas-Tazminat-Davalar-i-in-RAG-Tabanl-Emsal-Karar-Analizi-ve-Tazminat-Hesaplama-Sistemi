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
    "accident_type": "yaya_carpmasi", "victim_role": "yaya", "seatbelt_or_helmet": None,
    "non_pecuniary_claim": 0, "temporary_incapacity_months": 2,
    "age": 30, "gender": "E", "monthly_income": 30000, "income_basis": "net",
    "disability_rate": 0.1, "plaintiff_fault": 0.25, "accident_date": "2024-05-10",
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


class StreamingLLM(FakeLLM):
    """on_event/think destekleyen sahte LLM: düşünme ve içerik parçalarını sırayla bildirir."""

    def __init__(self):
        super().__init__()
        self.think = None

    def complete(self, prompt, *, system=None, json_schema=None, think=False, on_event=None):
        self.think = think
        raw = super().complete(prompt, system=system, json_schema=json_schema)
        if on_event:
            if think:
                on_event({"type": "thinking", "text": "Parçaları okuyorum."})
            for i in range(0, len(raw), 40):
                on_event({"type": "content", "text": raw[i:i + 40]})
            on_event({"type": "done", "prompt_tokens": 100, "output_tokens": 20})
        return raw


def _events(client, payload):
    with client.stream("POST", "/api/analyze/stream", json=payload) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/x-ndjson")
        return [json.loads(line) for line in response.iter_lines() if line]


def test_stream_reports_stages_llm_events_and_final_result(client):
    llm = StreamingLLM()
    _use(PrecedentBackend(retriever=FakeRetriever(), llm=llm))
    events = _events(client, {**PAYLOAD, "show_thinking": True})
    assert events[0] == {"type": "plan", "stages": [
        {"key": "hesap", "label": "Tazminat hesabı"},
        {"key": "arama", "label": "Benzer kararların aranması"},
        {"key": "dagilim", "label": "Karar bilgileri ve sonuç dağılımı"},
        {"key": "ozet", "label": "Kaynaklı özetin yazılması (dil modeli)"},
    ]}
    stages = [(e["key"], e["status"]) for e in events if e["type"] == "stage"]
    assert stages == [("hesap", "start"), ("hesap", "done"), ("arama", "start"), ("arama", "done"),
                      ("dagilim", "start"), ("dagilim", "done"), ("ozet", "start"), ("ozet", "done")]
    types = [e["type"] for e in events]
    assert types.index("prompt") < types.index("thinking") < types.index("content") < types.index("done")
    assert llm.think is True
    assert "".join(e["text"] for e in events if e["type"] == "content").startswith('{"statements"')
    final = events[-1]
    assert final["type"] == "result"
    assert final["data"]["precedent_analysis"]["summary"].endswith("[1]")
    assert final["data"] == client.post("/api/analyze", json={**PAYLOAD, "include_summary": True}).json()


def test_stream_without_summary_has_no_llm_stage(client):
    llm = StreamingLLM()
    _use(PrecedentBackend(retriever=FakeRetriever(), llm=llm))
    events = _events(client, {**PAYLOAD, "include_summary": False, "show_thinking": True})
    assert [s["key"] for s in events[0]["stages"]] == ["hesap", "arama", "dagilim"]
    assert llm.calls == 0
    assert events[-1]["type"] == "result"


def test_stream_retrieval_failure_reports_error_then_calculation(client):
    _use(PrecedentBackend(retriever=FakeRetriever(fail=True)))
    events = _events(client, PAYLOAD)
    assert {"type": "stage", "key": "arama", "status": "error", "message": EMSAL_KAPALI_UYARI} in events
    assert events[-1]["data"]["precedent_analysis"] is None
    assert float(events[-1]["data"]["calculation_results"]["compensation"]["net_total"]) > 0


def test_statements_carry_short_court_and_year(client):
    _use(PrecedentBackend(retriever=FakeRetriever(), llm=FakeLLM()))
    pa = client.post("/api/analyze", json=PAYLOAD).json()["precedent_analysis"]
    assert pa["statements"] == [{
        "number": 1, "text": "Benzer bir kararda davacının kusuru %10 kabul edilmiştir.",
        "decision_id": "karar_0", "court_short": "Ankara 3. ATM", "year": "2021", "case_no": "E. 2020/0, K. 2021/0",
    }]
    assert pa["precedents"][0]["excerpt"] == {"section": "gerekce", "text": "Davacının kusuru %10 olarak belirlenmiştir."}


def test_short_court_abbreviates_known_names():
    from trafikrag.services.precedents import short_court

    assert short_court("İstanbul Bölge Adliye Mahkemesi 9. Hukuk Dairesi") == "İstanbul BAM 9. HD"
    assert short_court("Bakırköy 7. Asliye Ticaret Mahkemesi") == "Bakırköy 7. ATM"
    assert short_court("Ankara 2. Sulh Hukuk Mahkemesi") == "Ankara 2. Sulh Hukuk Mahkemesi"


def test_missing_database_url_falls_back_to_calculation(client, monkeypatch):
    """DATABASE_URL yoksa (ör. .env oluşturulmamış) emsal tarafı kapalı sayılır; 500 yerine yalnızca hesap."""
    from trafikrag.db.session import get_default_session_factory

    monkeypatch.delenv("DATABASE_URL", raising=False)
    get_default_session_factory.cache_clear()
    try:
        assert get_session_factory() is None
    finally:
        get_default_session_factory.cache_clear()

    llm = FakeLLM()
    _use(PrecedentBackend(retriever=FakeRetriever(), llm=llm))
    app.dependency_overrides[get_session_factory] = lambda: None
    data = client.post("/api/analyze", json=PAYLOAD).json()
    assert data["status"] == "success"
    assert data["precedent_analysis"] is None
    assert EMSAL_KAPALI_UYARI in data["calculation_results"]["warnings"]
    events = _events(client, PAYLOAD)
    assert [s["key"] for s in events[0]["stages"]] == ["hesap"]
    assert events[-1]["type"] == "result"
    assert llm.calls == 0
