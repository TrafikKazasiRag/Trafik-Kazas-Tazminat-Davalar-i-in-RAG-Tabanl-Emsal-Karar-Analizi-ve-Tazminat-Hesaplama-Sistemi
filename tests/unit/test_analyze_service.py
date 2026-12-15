"""services/analyze.py: normal, kapsam dışı, yetersiz emsal ve gevşetme yolları (ağ ve model gerekmez)."""
import json
from datetime import date

import pytest

from trafikrag.domain.analysis import CaseInput
from trafikrag.domain.decision import Chunk, ScoredChunk
from trafikrag.domain.facts import ExtractedFacts
from trafikrag.services.analyze import (
    GEVSETME_DAGILIM_UYARI,
    GEVSETME_UYARI,
    KAPSAM_DISI_UYARI,
    analyze,
    build_query_text,
)


def _chunk(i: int, topics=("yaralanma",)) -> Chunk:
    return Chunk(
        id=f"c{i}", decision_id=f"karar_{i}", section_kind="gerekce",
        text=f"Davacının kusuru %{10 + i} olarak belirlenmiştir ve maluliyeti bulunmaktadır.",
        metadata={"topics": list(topics)},
    )


class FakeRetriever:
    """Filtrelere uyan parçaları döner; çağrılan filtreleri kaydeder."""

    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks
        self.calls: list[dict | None] = []

    def retrieve(self, query, filters=None, case_type=None):
        self.calls.append(filters)
        wanted = set((filters or {}).get("topics") or [])
        hits = [c for c in self.chunks if not wanted or wanted & set(c.metadata["topics"])]
        return [ScoredChunk(chunk=c, score=1.0 - n / 100) for n, c in enumerate(hits)]


class FakeLLM:
    def __init__(self, payload: dict):
        self.payload = payload
        self.calls = 0

    def complete(self, prompt, *, system=None, json_schema=None):
        self.calls += 1
        return json.dumps(self.payload, ensure_ascii=False)


def _case(**kw) -> CaseInput:
    base = dict(
        narrative="Yaya olarak karşıdan karşıya geçerken araç çarptı, bacağımda kırık oluştu.",
        case_type="yaralanma", age=30, gender="E", monthly_income=30000, income_basis="net",
        disability_rate=0.1, plaintiff_fault=0.25, accident_date=date(2024, 5, 10),
        calculation_date=date(2026, 12, 4),
    )
    base.update(kw)
    return CaseInput(**base)


def _facts(n: int, outcome="kismen_kabul") -> dict[str, ExtractedFacts]:
    return {
        f"karar_{i}": ExtractedFacts(
            decision_id=f"karar_{i}", outcome=outcome, plaintiff_fault=(10 + i) / 100,
            evidence={"plaintiff_fault": f"Davacının kusuru %{10 + i}"},
        )
        for i in range(n)
    }


def test_normal_path_has_calculation_precedents_distribution_and_citations():
    retriever = FakeRetriever([_chunk(i) for i in range(12)])
    llm = FakeLLM({"statements": [{
        "text": "Benzer bir kararda davacının kusuru %10 kabul edilmiştir.",
        "chunk_id": "c0",
        "quote": "Davacının kusuru %10 olarak belirlenmiştir",
    }]})
    levels = {f"karar_{i}": "ilk_derece" for i in range(12)}
    result = analyze(_case(), retriever=retriever, llm=llm, facts=_facts(12), court_levels=levels)

    assert result.compensation.get("net_total") is not None  # tutar hesap motorundan
    assert result.risk["status"] == "ok"
    assert result.risk["retrieval"] == {"decisions": 12, "relaxed": False, "filters": {"topics": ["yaralanma"]}}
    distribution = result.risk["outcome_distribution"]
    assert distribution["level"] == "ilk_derece" and distribution["sample_size"] == 12
    assert "expected_value" not in result.risk  # beklenen değer / kazanma olasılığı üretilmez
    assert result.risk["precedent_facts"][0] == {
        "decision_id": "karar_0", "plaintiff_fault": 0.1, "outcome": "kismen_kabul",
        "evidence": {"plaintiff_fault": "Davacının kusuru %10"},
        "excerpt": {"section": "gerekce",
                    "text": "Davacının kusuru %10 olarak belirlenmiştir ve maluliyeti bulunmaktadır."},
    }
    assert [c.decision_id for c in result.citations] == ["karar_0"]
    assert "[1]" in result.summary
    assert any("tahmin veya kazanma olasılığı değildir" in w for w in result.warnings)


def test_death_case_is_out_of_scope_without_calculation_or_search():
    retriever = FakeRetriever([_chunk(0)])
    llm = FakeLLM({"statements": []})
    # maluliyet ve gelir girilmemiş: hesap uyarıları kapsam dışı sonuca taşınmamalı
    result = analyze(_case(case_type="olum", disability_rate=None, monthly_income=None), retriever=retriever, llm=llm)
    assert result.compensation == {"status": "kapsam_disi"}
    assert result.warnings == [KAPSAM_DISI_UYARI]
    assert retriever.calls == [] and llm.calls == 0


def test_insufficient_precedents_return_calculation_without_distribution():
    retriever = FakeRetriever([_chunk(i) for i in range(6)])
    result = analyze(_case(), retriever=retriever, facts=_facts(6), min_decisions=5)
    assert result.risk["status"] == "yetersiz_emsal"
    assert result.risk["outcome_distribution"]["probabilities"] is None
    assert not any("Bu oranlar" in w for w in result.warnings)
    assert retriever.calls == [{"topics": ["yaralanma"]}]  # başka kümeden doldurma yok
    assert result.compensation.get("net_total") is not None


def test_no_distribution_from_relaxed_results_even_with_enough_samples():
    # dar kümede 1 karar, gevşetilince 12 karar (11'i başka dava türü) ve hepsinin sonucu var
    chunks = [_chunk(0)] + [_chunk(i, topics=("diger",)) for i in range(1, 12)]
    levels = {f"karar_{i}": "ilk_derece" for i in range(12)}
    result = analyze(_case(), retriever=FakeRetriever(chunks), facts=_facts(12), court_levels=levels,
                     min_decisions=5, min_samples=10)
    assert result.risk["retrieval"]["relaxed"] is True
    assert result.risk["status"] == "konu_gevsetildi"
    assert result.risk["outcome_distribution"]["probabilities"] is None
    assert GEVSETME_DAGILIM_UYARI in result.warnings
    assert len(result.risk["precedent_facts"]) == 12  # emsaller yine listelenir, yalnızca dağılım kapalı


def test_topic_filter_is_relaxed_only_when_too_few_decisions():
    chunks = [_chunk(0)] + [_chunk(i, topics=("diger",)) for i in range(1, 7)]
    retriever = FakeRetriever(chunks)
    result = analyze(_case(), retriever=retriever, min_decisions=5)
    assert retriever.calls == [{"topics": ["yaralanma"]}, None]
    assert result.risk["retrieval"]["relaxed"] is True
    assert GEVSETME_UYARI in result.warnings


def test_istinaf_precedents_do_not_count_in_distribution():
    retriever = FakeRetriever([_chunk(i) for i in range(12)])
    facts = _facts(12)
    levels = {f"karar_{i}": ("istinaf" if i % 2 else "ilk_derece") for i in range(12)}
    result = analyze(_case(), retriever=retriever, facts=facts, court_levels=levels, min_samples=5)
    assert result.risk["outcome_distribution"]["sample_size"] == 6


def test_without_retriever_only_calculation_runs():
    result = analyze(_case())
    assert result.risk == {"status": "emsal_aranmadi"}
    assert result.compensation.get("net_total") is not None


def test_invalid_input_stops_before_calculation():
    result = analyze(_case(disability_rate=1.5), retriever=FakeRetriever([]))
    assert result.compensation["errors"]


@pytest.mark.parametrize("narrative,expected", [
    ("", "trafik kazası yaralanma yaya carpmasi sürekli iş göremezlik maluliyet"),
    ("  Anlatım  ", "Anlatım"),
])
def test_query_text(narrative, expected):
    assert build_query_text(_case(narrative=narrative, accident_type="yaya_carpmasi")) == expected


def test_best_excerpts_takes_top_chunk_per_decision_and_trims():
    from trafikrag.services.analyze import best_excerpts

    long_text = "kelime " * 200
    results = [
        ScoredChunk(Chunk("a1", "karar_a", "gerekce", "  ilk   parça\n metni "), 0.9),
        ScoredChunk(Chunk("b1", "karar_b", "hukum", long_text), 0.8),
        ScoredChunk(Chunk("a2", "karar_a", "olay", "ikinci parça"), 0.7),
    ]
    out = best_excerpts(results, max_chars=50)
    assert out["karar_a"] == {"section": "gerekce", "text": "ilk parça metni"}
    assert out["karar_b"]["section"] == "hukum"
    assert out["karar_b"]["text"].endswith(" …") and len(out["karar_b"]["text"]) <= 52
