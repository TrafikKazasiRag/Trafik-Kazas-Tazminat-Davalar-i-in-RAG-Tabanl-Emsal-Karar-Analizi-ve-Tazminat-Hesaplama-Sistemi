import json

import pytest

from trafikrag.adapters.lexical import bm25, pg_fts
from trafikrag.adapters.rerankers import bge_reranker
from trafikrag.adapters.vector_stores import memory
from trafikrag.domain.decision import Chunk, ScoredChunk
from trafikrag.evaluation import metrics, run_eval
from trafikrag.retrieval.fusion import rrf
from trafikrag.retrieval.retriever import Retriever


def _sc(chunk_id: str, score: float = 1.0, decision_id: str | None = None) -> ScoredChunk:
    return ScoredChunk(Chunk(chunk_id, decision_id or chunk_id, "hukum", chunk_id, {}), score)


class _KeywordEmbedder:
    """Metinde geçen anahtar sözcüğe göre 2 boyutlu vektör üretir."""

    def embed(self, texts):
        return [[1.0, 0.0] if "araç" in t else [0.0, 1.0] for t in texts]


def _retriever(mode="hybrid", reranker=None, top_k=3, top_n=None) -> Retriever:
    chunks = [
        Chunk("c1", "d1", "hukum", "araç sürücü kusur oranı", {}),
        Chunk("c2", "d2", "hukum", "maluliyet oranı hesaplanır", {}),
        Chunk("c3", "d3", "hukum", "araç kavşakta çarpmıştır", {}),
        Chunk("c4", "d4", "hukum", "tedavi giderleri", {}),
        Chunk("c5", "d5", "hukum", "bakıcı gideri", {}),
        Chunk("c6", "d6", "hukum", "destekten yoksun kalma", {}),
    ]
    embedder = _KeywordEmbedder()
    store = memory.build({})
    store.add(chunks, embedder.embed([c.text for c in chunks]))
    lexical = bm25.build({})
    lexical.add(chunks)
    return Retriever(embedder, store, lexical, reranker, mode=mode, top_k=top_k, top_n=top_n)


def test_rrf_rewards_agreement_between_rankings():
    fused = rrf([[_sc("a"), _sc("b"), _sc("c")], [_sc("b"), _sc("d")]])
    assert fused[0].chunk.id == "b"
    assert {s.chunk.id for s in fused} == {"a", "b", "c", "d"}
    assert fused[0].score == pytest.approx(1 / 62 + 1 / 61)


def test_rrf_top_k_and_invalid_k():
    assert len(rrf([[_sc("a"), _sc("b")], [_sc("c")]], top_k=2)) == 2
    with pytest.raises(ValueError):
        rrf([], k=0)
    assert rrf([]) == []


def test_retriever_modes():
    assert _retriever("vector").retrieve("araç")[0].chunk.id in {"c1", "c3"}
    assert _retriever("lexical").retrieve("maluliyet")[0].chunk.id == "c2"
    hybrid = [r.chunk.id for r in _retriever("hybrid").retrieve("araç kusur")]
    assert hybrid[0] == "c1"


def test_retriever_filters_and_empty_query():
    retriever = _retriever("hybrid")
    assert retriever.retrieve("   ") == []
    assert {r.chunk.id for r in retriever.retrieve("araç", {"decision_id": "d3"})} == {"c3"}


def test_retriever_validates_mode_and_lexical():
    with pytest.raises(ValueError):
        Retriever(_KeywordEmbedder(), memory.build({}), mode="bogus")
    with pytest.raises(ValueError):
        Retriever(_KeywordEmbedder(), memory.build({}), mode="hybrid")


def test_retriever_applies_reranker_and_top_n():
    class Reverse:
        def rerank(self, query, candidates, top_n):
            return list(reversed(candidates))[:top_n]

    plain = [r.chunk.id for r in _retriever("hybrid", top_k=3).retrieve("araç kusur")]
    reranked = [r.chunk.id for r in _retriever("hybrid", Reverse(), top_k=3, top_n=2).retrieve("araç kusur")]
    assert reranked == list(reversed(plain))[:2]
    assert len(_retriever("vector", top_k=5, top_n=2).retrieve("araç")) == 2


def test_bge_reranker_orders_by_model_score():
    class FakeModel:
        def compute_score(self, pairs, **kwargs):
            return [0.1, 0.9, 0.5]

    reranker = bge_reranker.BgeReranker(FakeModel())
    result = reranker.rerank("q", [_sc("a"), _sc("b"), _sc("c")], top_n=2)
    assert [r.chunk.id for r in result] == ["b", "c"]
    assert reranker.rerank("q", [], 3) == []


def test_bge_reranker_scalar_score_and_length_mismatch():
    class Scalar:
        def compute_score(self, pairs, **kwargs):
            return 0.7

    assert bge_reranker.BgeReranker(Scalar()).rerank("q", [_sc("a")], 1)[0].score == 0.7

    class Wrong:
        def compute_score(self, pairs, **kwargs):
            return [0.1]

    with pytest.raises(RuntimeError):
        bge_reranker.BgeReranker(Wrong()).rerank("q", [_sc("a"), _sc("b")], 2)


def test_pg_fts_query_builder_and_validation(monkeypatch):
    assert pg_fts.build_tsquery("madde 85, kusur!") == "madde or 85 or kusur"
    assert pg_fts.build_tsquery("or OR kusur") == "kusur"
    assert pg_fts.build_tsquery("   ") == ""
    assert pg_fts.PgFtsIndex("dsn").search("   ", 5) == []
    with pytest.raises(ValueError):
        pg_fts.PgFtsIndex("dsn", config="x'; DROP TABLE chunks;--")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError):
        pg_fts.build({})


def test_metrics():
    ranked = ["a", "b", "c"]
    assert metrics.hit_rate(ranked, {"c"}, 3) == 1.0
    assert metrics.hit_rate(ranked, {"c"}, 2) == 0.0
    assert metrics.reciprocal_rank(ranked, {"b", "c"}) == 0.5
    assert metrics.reciprocal_rank(ranked, {"z"}) == 0.0
    assert metrics.ndcg(["a", "b"], {"a", "b"}, 2) == pytest.approx(1.0)
    assert metrics.ndcg(["x", "a"], {"a"}, 2) == pytest.approx(1 / 1.5849625007)
    assert metrics.ndcg(["a"], set(), 3) == 0.0
    assert metrics.mean([]) == 0.0


def test_run_eval_reports_metrics(tmp_path):
    questions = tmp_path / "q.jsonl"
    questions.write_text(
        json.dumps({"query": "maluliyet", "relevant_decision_ids": ["d2"]}) + "\n"
        + json.dumps({"query": "tedavi", "relevant_decision_ids": ["d9"]}) + "\n",
        encoding="utf-8",
    )
    report = run_eval.evaluate(_retriever("lexical"), run_eval.load_questions(questions), k=3)
    assert report["questions"] == 2
    assert report["hit_rate@3"] == 0.5
    assert report["mrr@3"] == 0.5


def test_run_eval_missing_files_return_error(tmp_path, capsys):
    config = tmp_path / "c.yaml"
    config.write_text("{}", encoding="utf-8")
    missing = str(tmp_path / "yok.jsonl")
    assert run_eval.main([str(config), missing]) == 2
    assert missing in capsys.readouterr().err


def test_run_eval_rejects_bad_question_file(tmp_path):
    bad = tmp_path / "bad.jsonl"
    bad.write_text(json.dumps({"query": "x"}) + "\n", encoding="utf-8")
    with pytest.raises(ValueError):
        run_eval.load_questions(bad)


def test_index_chunks_reports_failing_batch_range():
    from trafikrag.adapters.embedders.fake import FakeEmbedder
    from trafikrag.ingestion.steps.index import index_chunks

    class Broken:
        def add(self, chunks):
            raise OSError("db down")

    chunks = [Chunk(f"c{i}", "d", "hukum", "t", {}) for i in range(3)]
    with pytest.raises(RuntimeError, match="0-2"):
        index_chunks(chunks, FakeEmbedder(4), memory.build({}), Broken(), batch_size=2)


def test_index_chunks_writes_to_both_stores_in_batches():
    from trafikrag.adapters.embedders.fake import FakeEmbedder
    from trafikrag.ingestion.steps.index import index_chunks

    chunks = [Chunk(f'c{i}', 'd', 'hukum', f'metin {i}', {}) for i in range(5)]
    store, lexical = memory.build({}), bm25.build({})
    assert index_chunks(chunks, FakeEmbedder(4), store, lexical, batch_size=2) == 5
    assert len(store.search([1.0] * 4, top_k=10)) == 5
    assert len(lexical.search('metin 3', top_k=10)) >= 1
    with pytest.raises(ValueError):
        index_chunks(chunks, FakeEmbedder(4), store, batch_size=0)



def test_header_strip_and_drop():
    from trafikrag.ingestion.steps.index import drop_header_chunks, strip_header

    header = "T.C.\nİSTANBUL\nESAS NO: 2018/1\nKARAR NO: 2020/2\nDAVA: Tazminat\nKARAR TARİHİ: 01/01/2020\n"
    body = "Davacı vekili dava dilekçesinde kazada yaralandığını belirterek tazminat talep etmiştir. " * 4
    assert strip_header(header + body) == body.strip()
    assert strip_header(body) == body  # künye yoksa dokunulmaz
    only_header = Chunk("d:olay:0", "d", "olay", header, {"part": 0})
    with_body = Chunk("e:olay:0", "e", "olay", header + body, {"part": 0})
    other = Chunk("e:gerekce:0", "e", "gerekce", "ESAS NO: 1\nKARAR NO: 2\n" + body, {"part": 0})
    kept, trimmed, dropped = drop_header_chunks([only_header, with_body, other])
    assert [c.id for c in kept] == ["e:olay:0", "e:gerekce:0"]
    assert kept[0].text == body.strip() and kept[1] is other
    assert (trimmed, dropped) == (1, 1)


def test_strip_header_keeps_narrative_lines_starting_with_dava():
    from trafikrag.ingestion.steps.index import strip_header

    text = (
        "ESAS NO: 2018/1\nKARAR NO: 2020/2\n"
        "Dava konusu kaza nedeniyle maddi ve manevi tazminat talebine ilişkindir.\n"
        "Davacı vekili dava dilekçesinde kazada yaralandığını belirtmiştir.\n"
        "DAVA konusu olayda kusur oranı tartışmalıdır.\n"
    )
    result = strip_header(text)
    assert result.startswith("Dava konusu kaza nedeniyle")
    assert "Davacı vekili" in result and "DAVA konusu olayda" in result
    # künye bloğundan sonra uzun anlatım satırı gelince tarama durur, sonraki "DAVA:" satırı silinmez
    long_line = "Davacı vekili " + "kazada yaralandığını belirtmiştir " * 6
    text2 = f"KARAR NO: 1/2\n{long_line}\nDAVA: sonradan geçen satır\nson"
    assert strip_header(text2) == f"{long_line}\nDAVA: sonradan geçen satır\nson"


def test_strip_header_mixed_case_turkish():
    from trafikrag.ingestion.steps.index import strip_header

    assert strip_header("Dava Tarihi: 01/01/2020\nMahkemesi: Ankara\nGerçek metin") == "Gerçek metin"


def test_boost_negative_scores_still_rise():
    from trafikrag.retrieval.boost import apply_boost

    a = ScoredChunk(Chunk("a", "d1", "hukum", "t", {}), -1.0)
    b = ScoredChunk(Chunk("b", "d2", "hukum", "t", {"topics": ["olum"]}), -1.1)
    assert [r.chunk.id for r in apply_boost([a, b], "olum", {"topic": 0.2})] == ["b", "a"]


def test_read_decisions_jsonl_roundtrip(tmp_path):
    from trafikrag.domain.decision import Decision, Section
    from trafikrag.ingestion.steps.index import read_decisions_jsonl, write_decisions_jsonl

    decision = Decision("k1", "9. HD", "2018/1", "2020/2", "2020-01-01", "u", [Section("hukum", "destekten yoksun kalma")])
    path = write_decisions_jsonl([decision], tmp_path / "d.jsonl")
    assert read_decisions_jsonl(path) == [decision]


def test_boost_reorders_without_filtering():
    from trafikrag.retrieval.boost import apply_boost

    a = ScoredChunk(Chunk("a", "d1", "hukum", "t", {"topics": ["hasar"], "court": "İstanbul BAM"}), 1.0)
    b = ScoredChunk(Chunk("b", "d2", "hukum", "t", {"topics": ["yaralanma"], "court": "Yargıtay 17. Hukuk Dairesi"}), 0.9)
    weights = {"topic": 0.2, "court_level": {"yargıtay": 0.1}}
    assert [r.chunk.id for r in apply_boost([a, b], "yaralanma", weights)] == ["b", "a"]
    assert apply_boost([a, b], None, {"topic": 0.2}) == [a, b]
    assert apply_boost([a, b], "yaralanma", None) == [a, b]
    assert len(apply_boost([a, b], "olum", weights)) == 2


def test_retriever_boost_uses_case_type():
    chunks = [
        Chunk("c1", "d1", "hukum", "araç kusur", {"topics": ["hasar"]}),
        Chunk("c2", "d2", "hukum", "araç kusur oranı", {"topics": ["olum"]}),
        Chunk("c3", "d3", "hukum", "tedavi", {}),
        Chunk("c4", "d4", "hukum", "bakıcı", {}),
    ]
    embedder = _KeywordEmbedder()
    store = memory.build({})
    store.add(chunks, embedder.embed([c.text for c in chunks]))
    retriever = Retriever(embedder, store, mode="vector", top_k=4, boost_weights={"topic": 5.0})
    assert retriever.retrieve("araç")[0].chunk.id == "c1"
    assert retriever.retrieve("araç", case_type="olum")[0].chunk.id == "c2"
