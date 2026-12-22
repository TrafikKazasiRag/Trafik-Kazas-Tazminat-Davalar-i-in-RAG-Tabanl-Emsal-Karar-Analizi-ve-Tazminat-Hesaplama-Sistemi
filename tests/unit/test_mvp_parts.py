"""Ollama embedder, karar bilgisi yükleme ve .env okuma (ağ ve veritabanı gerekmez)."""
import json
import math
import os

import pytest

from trafikrag.adapters.embedders.ollama import OllamaEmbedder, build
from trafikrag.env import load_env_file
from trafikrag.extraction.loading import build_facts, collect_facts

HUKUM_KISMEN = "HÜKÜM: Gerekçesi yukarıda açıklandığı üzere; davanın KISMEN KABULÜNE, 10.000,00 TL tazminatın"


def test_ollama_embedder_batches_and_normalizes():
    calls = []

    def post(url, payload, timeout):
        calls.append(payload)
        return {"embeddings": [[3.0, 4.0] for _ in payload["input"]]}

    embedder = OllamaEmbedder(model="bge-m3", batch_size=2, dim=2, post=post)
    vectors = embedder.embed(["a", "b", "c"])
    assert [len(c["input"]) for c in calls] == [2, 1]
    assert calls[0]["model"] == "bge-m3" and calls[0]["truncate"] is True
    assert vectors[0] == pytest.approx([0.6, 0.8])
    assert all(math.isclose(sum(v * v for v in vec), 1.0) for vec in vectors)


def test_ollama_embedder_rejects_wrong_dimension_and_count():
    wrong_dim = OllamaEmbedder(dim=1024, post=lambda u, p, t: {"embeddings": [[1.0, 0.0]]})
    with pytest.raises(RuntimeError, match="boyutlu"):
        wrong_dim.embed(["a"])
    missing = OllamaEmbedder(dim=None, post=lambda u, p, t: {"embeddings": []})
    with pytest.raises(RuntimeError, match="vektör"):
        missing.embed(["a"])


def test_build_reads_config():
    embedder = build({"type": "ollama", "model": "bge-m3", "batch_size": 8})
    assert embedder._model == "bge-m3" and embedder._batch_size == 8 and embedder._dim == 1024


def test_build_facts_outcome_from_rules_overrides_llm():
    llm = {"decision_id": "x", "plaintiff_fault": 0.3, "outcome": "ret",
           "evidence": {"plaintiff_fault": "%30 kusurlu", "outcome": "uydurma"}, "bilinmeyen_alan": 1}
    facts = build_facts("karar_1", "Davacının %30 kusurlu olduğu anlaşılmıştır.\n" + HUKUM_KISMEN, llm)
    assert facts.decision_id == "karar_1"
    assert facts.outcome == "kismen_kabul"
    assert facts.plaintiff_fault == 0.3
    assert facts.evidence == {"plaintiff_fault": "%30 kusurlu"}


def test_build_facts_revalidates_cached_values():
    """Eski doğrulayıcıdan geçmiş önbellek değeri, yüklenirken güncel kurallarla yeniden denetlenir."""
    text = "Davacının %40 oranında malul kaldığı anlaşılmıştır.\n" + HUKUM_KISMEN
    evidence = {"disability_rate": "Davacının %40 oranında malul kaldığı"}
    assert build_facts("k", text, {"disability_rate": 0.1, "evidence": dict(evidence)}).disability_rate is None
    assert build_facts("k", text, {"disability_rate": 0.4, "evidence": dict(evidence)}).disability_rate == 0.4


def test_collect_facts_uses_only_ok_batch_records(tmp_path):
    raw, cache = tmp_path / "raw", tmp_path / "cache"
    raw.mkdir(); cache.mkdir()
    for i in (1, 2, 3):
        (raw / f"karar_{i}.txt").write_text("Davacının %20 oranında malul kaldığı anlaşılmıştır.\n" + HUKUM_KISMEN,
                                            encoding="utf-8")
    (cache / "karar_1.json").write_text(json.dumps({"status": "ok", "facts": {
        "disability_rate": 0.2, "evidence": {"disability_rate": "%20 oranında malul"}}}))
    (cache / "karar_2.json").write_text(json.dumps({"status": "json_hatasi", "facts": {"disability_rate": 0.9}}))
    facts, with_llm = collect_facts(["karar_1", "karar_2", "karar_3", "karar_yok"], raw, cache)
    assert [f.decision_id for f in facts] == ["karar_1", "karar_2", "karar_3"]
    assert with_llm == 1
    assert facts[0].disability_rate == 0.2 and facts[1].disability_rate is None
    assert {f.outcome for f in facts} == {"kismen_kabul"}


def test_load_env_file_does_not_override(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("# yorum\nTRAFIKRAG_T1=dosya\nTRAFIKRAG_T2='tırnaklı'\nTRAFIKRAG_T3=\n", encoding="utf-8")
    monkeypatch.setenv("TRAFIKRAG_T1", "ortam")
    monkeypatch.delenv("TRAFIKRAG_T2", raising=False)
    monkeypatch.delenv("TRAFIKRAG_T3", raising=False)
    load_env_file(env)
    assert os.environ["TRAFIKRAG_T1"] == "ortam"
    assert os.environ["TRAFIKRAG_T2"] == "tırnaklı"
    assert "TRAFIKRAG_T3" not in os.environ
