import pytest

from trafikrag.domain.decision import Chunk, ScoredChunk
from trafikrag.evaluation.eval_set import build_questions, court_level, make_query, summarize
from trafikrag.evaluation.outcome_eval import evaluate_outcome, vote

LONG = "Davacı vekili dava dilekçesinde müvekkilinin trafik kazasında yaralandığını belirterek tazminat istemiştir. " * 3


def _decision(decision_id, court, olay):
    return {"id": decision_id, "court": court, "sections": [{"kind": "olay", "text": olay}]}


def test_court_level_handles_turkish_capitals():
    assert court_level("İstanbul Bölge Adliye Mahkemesi 9. Hukuk Dairesi") == "istinaf"
    assert court_level("Yargıtay 17. Hukuk Dairesi") == "yargitay"
    assert court_level("İzmir 1. Asliye Ticaret Mahkemesi") == "ilk_derece"
    assert court_level("ANKARA BÖLGE ADLİYE MAHKEMESİ") == "istinaf"


def test_make_query_drops_short_header_lines_and_cuts_on_word_boundary():
    olay = f"ESAS NO: 2020/1\nDAVA: Tazminat\n{LONG}"
    query = make_query(olay, max_chars=120)
    assert "ESAS NO" not in query and "DAVA:" not in query
    assert len(query) <= 120 and not query.endswith(" ") and LONG.startswith(query)


def test_build_questions_filters_level_label_and_excludes_self():
    decisions = [
        _decision("a", "İzmir Asliye Ticaret", LONG),
        _decision("b", "Ankara Asliye Ticaret", LONG),
        _decision("c", "Ankara Asliye Ticaret", LONG),
        _decision("d", "Ankara Bölge Adliye Mahkemesi", LONG),  # istinaf: dışarıda
        _decision("e", "Ankara Asliye Ticaret", "kısa"),  # anlatım yok: dışarıda
        _decision("f", "Ankara Asliye Ticaret", LONG),  # sonuç belirsiz: dışarıda
    ]
    outcomes = {"a": "kismen_kabul", "b": "kismen_kabul", "c": "ret", "d": "kismen_kabul", "e": "kabul", "f": "belirsiz"}
    questions = build_questions(decisions, outcomes)
    assert [q["id"] for q in questions] == ["a", "b", "c"]
    first = questions[0]
    assert first["filters"] == {"exclude_decision_ids": ["a"]}
    assert first["relevant_decision_ids"] == ["b"]  # aynı sonuçlu, kendisi hariç
    assert summarize(questions) == {"questions": 3, "outcomes": {"kismen_kabul": 2, "ret": 1},
                                    "majority_class": "kismen_kabul", "majority_baseline": 0.6667}


def test_build_questions_takes_claims_from_gerekce_when_olay_is_only_header():
    decision = {"id": "g", "court": "İzmir Asliye Ticaret", "sections": [
        {"kind": "olay", "text": "T.C.\nESAS NO : 1\nMahkememizde görülen davada,"},
        {"kind": "gerekce", "text": LONG + "\nKısa başlık\n" + "Mahkememizin değerlendirmesi: " + LONG * 10},
        {"kind": "hukum", "text": "Davanın kısmen kabulüne" * 20},
    ]}
    (question,) = build_questions([decision], {"g": "ret"}, max_chars=400)
    assert question["query"].startswith("Davacı vekili dava dilekçesinde")
    assert "ESAS NO" not in question["query"] and "kabulüne" not in question["query"]
    assert len(question["query"]) <= 400


def test_build_questions_rejects_unknown_level():
    with pytest.raises(ValueError):
        build_questions([], {}, level="uydurma")


def test_vote_majority_and_tie_goes_to_nearest():
    assert vote([]) is None
    assert vote(["ret", "kabul", "kabul"]) == "kabul"
    assert vote(["ret", "kabul"]) == "ret"  # eşitlik: en yakın komşu


class _FakeRetriever:
    def __init__(self, ranking_by_query):
        self.ranking_by_query = ranking_by_query

    def retrieve(self, query, filters=None):
        return [ScoredChunk(Chunk(f"{d}:0", d, "olay", "x", {}), 1.0) for d in self.ranking_by_query[query]]


def test_evaluate_outcome_accuracy_baseline_and_unlabeled_neighbors():
    questions = [
        {"id": "a", "query": "qa", "outcome": "kismen_kabul"},
        {"id": "b", "query": "qb", "outcome": "kismen_kabul"},
        {"id": "c", "query": "qc", "outcome": "ret"},
        {"id": "d", "query": "qd", "outcome": "kabul"},
    ]
    retriever = _FakeRetriever({
        "qa": ["b", "c", "b"],  # b kismen, c ret -> eşitlik: en yakın (b) -> doğru
        "qb": ["x", "a", "a"],  # x havuz dışı, yok sayılır; a -> doğru
        "qc": ["a", "b", "a"],  # kismen -> yanlış (gerçek: ret)
        "qd": ["x", "y"],  # etiketli komşu yok -> tahmin yok, yanlış sayılır
    })
    report = evaluate_outcome(retriever, questions, k=3)
    assert report["questions"] == 4 and report["predicted"] == 3
    assert report["accuracy"] == 0.5  # 2/4
    assert report["majority_class"] == "kismen_kabul" and report["majority_baseline"] == 0.5
    assert report["recall_by_class"]["kismen_kabul"] == 1.0
    assert report["balanced_accuracy"] == round((1.0 + 0.0 + 0.0) / 3, 4)  # kabul ve ret sınıfları hiç bulunamadı
    assert report["confusion"]["kabul"] == {"(tahmin yok)": 1}
    assert report["confusion"]["ret"] == {"kismen_kabul": 1}


def test_bm25_baseline_end_to_end_on_tiny_corpus(tmp_path):
    import json as _json

    from trafikrag.evaluation.outcome_eval import build_bm25_retriever

    def decision(decision_id, text):
        return {"id": decision_id, "court": "İzmir Asliye Ticaret", "esas_no": "1", "karar_no": "2", "date": "2020-01-01",
                "sections": [{"kind": "olay", "text": text}]}

    rows = [decision("a", "motosiklet kask kusur indirimi"), decision("b", "motosiklet kask kusur oranı"),
            decision("c", "yaya geçidi çarpma bakıcı gideri")]
    # BM25'te bir terim belgelerin yarısından fazlasında geçerse IDF'i sıfırlanır; küçük korpusa alakasız belgeler ekle
    rows += [decision(f"x{i}", f"alakasız{i} konu{i} metin{i} sözcük{i}") for i in range(8)]
    path = tmp_path / "decisions.jsonl"
    path.write_text("\n".join(_json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    retriever = build_bm25_retriever(str(path), top_k=5)
    questions = [
        {"id": "a", "query": "motosiklet kask kusur", "outcome": "kismen_kabul", "filters": {"exclude_decision_ids": ["a"]}},
        {"id": "b", "query": "motosiklet kask kusur", "outcome": "kismen_kabul", "filters": {"exclude_decision_ids": ["b"]}},
        {"id": "c", "query": "yaya çarpma bakıcı", "outcome": "ret", "filters": {"exclude_decision_ids": ["c"]}},
    ]
    report = evaluate_outcome(retriever, questions, k=3)
    assert report["confusion"]["kismen_kabul"] == {"kismen_kabul": 2}  # a ve b birbirinin komşusu
    assert report["confusion"]["ret"] == {"(tahmin yok)": 1}  # c'nin etiketli komşusu yok
