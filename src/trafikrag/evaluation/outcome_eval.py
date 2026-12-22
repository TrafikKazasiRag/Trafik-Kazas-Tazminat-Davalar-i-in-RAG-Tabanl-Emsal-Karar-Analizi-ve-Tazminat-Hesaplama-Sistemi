"""Komşu kararların sonucundan karar sonucu tahmini (leave-one-out) ve çoğunluk taban çizgisi.

Kullanım:
    python -m trafikrag.evaluation.outcome_eval --config configs/experiments/d_rerank.yaml [--k 5]
        Config'teki gerçek bileşenlerle (indekslenmiş veritabanı gerekir).
    python -m trafikrag.evaluation.outcome_eval --bm25 data/interim/decisions.jsonl [--k 5]
        Model ve veritabanı gerektirmeyen bellek içi BM25 taban çizgisi.

Her soru için retriever çalıştırılır, sonuçlardaki benzersiz kararlardan etiketli olanlar (en fazla k tane) oy
verir. Tahmin, retrieval'ın çoğunluk sınıfını sürekli tahmin eden kuraldan daha iyi olup olmadığını gösterir.
Etiketli havuz soru dosyasının kendisidir; havuz dışı kararlar (ör. başka düzey) oy kullanamaz.
"""
from __future__ import annotations

import json
import sys
from collections import Counter

DEFAULT_K = 5


def _unique(ids: list[str]) -> list[str]:
    return list(dict.fromkeys(ids))


def vote(neighbor_outcomes: list[str]) -> str | None:
    """Çoğunluk oyu; eşitlikte en üst sıradaki komşunun sonucu kazanır. Komşu yoksa None."""
    if not neighbor_outcomes:
        return None
    counts = Counter(neighbor_outcomes)
    best = max(counts.values())
    for outcome in neighbor_outcomes:  # sıra: en yakın komşu önce
        if counts[outcome] == best:
            return outcome
    return None


def evaluate_outcome(retriever, questions: list[dict], k: int = DEFAULT_K) -> dict:
    labels = {q["id"]: q["outcome"] for q in questions}
    classes = sorted(set(labels.values()))
    majority = Counter(labels.values()).most_common(1)[0][0] if labels else None
    correct = baseline_correct = predicted_total = 0
    confusion: dict[str, Counter] = {c: Counter() for c in classes}
    neighbors_used = []
    for question in questions:
        results = retriever.retrieve(question["query"], question.get("filters"))
        ranked = [d for d in _unique([r.chunk.decision_id for r in results]) if d in labels and d != question["id"]]
        neighbors = [labels[d] for d in ranked[:k]]
        predicted = vote(neighbors)
        truth = question["outcome"]
        baseline_correct += majority == truth
        if predicted is None:
            confusion[truth]["(tahmin yok)"] += 1
            continue
        predicted_total += 1
        neighbors_used.append(len(neighbors))
        correct += predicted == truth
        confusion[truth][predicted] += 1
    total = len(questions)
    recall = {c: round(confusion[c][c] / sum(confusion[c].values()), 4) for c in classes if sum(confusion[c].values())}
    return {
        "questions": total,
        "k": k,
        "predicted": predicted_total,
        "accuracy": round(correct / total, 4) if total else 0.0,  # tahmin yapılamayanlar yanlış sayılır
        "majority_class": majority,
        "majority_baseline": round(baseline_correct / total, 4) if total else 0.0,
        "avg_neighbors": round(sum(neighbors_used) / len(neighbors_used), 2) if neighbors_used else 0.0,
        "balanced_accuracy": round(sum(recall.values()) / len(classes), 4) if classes else 0.0,  # sınıf recall ortalaması; rastgele/çoğunluk tahmini 1/sınıf sayısı
        "recall_by_class": recall,
        "confusion": {c: dict(v) for c, v in confusion.items()},
    }


def build_bm25_retriever(decisions_path: str, top_k: int = 40, max_tokens: int = 400):
    """decisions.jsonl'den bölüm bazlı parçalar üretip bellek içi BM25 ile arayan Retriever kurar."""
    from trafikrag.adapters.chunkers import by_section
    from trafikrag.adapters.lexical import bm25
    from trafikrag.domain.decision import Decision, Section
    from trafikrag.retrieval.retriever import Retriever

    chunker = by_section.build({"max_tokens": max_tokens})
    index = bm25.build({})
    chunks = []
    with open(decisions_path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            item = json.loads(line)
            decision = Decision(
                id=item["id"], court=item["court"], esas_no=item["esas_no"], karar_no=item["karar_no"],
                date=item["date"], source_url=item.get("source_url", ""),
                sections=[Section(sec["kind"], sec["text"]) for sec in item["sections"]],
            )
            chunks.extend(chunker.chunk(decision))
    index.add(chunks)
    return Retriever(None, None, index, None, mode="lexical", top_k=top_k)


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--config", help="experiment config (gerçek bileşenler)")
    source.add_argument("--bm25", metavar="DECISIONS_JSONL", help="bellek içi BM25 taban çizgisi")
    parser.add_argument("--questions", default="data/eval/outcome_loo.jsonl")
    parser.add_argument("--k", type=int, default=DEFAULT_K, help="oy veren en fazla komşu karar sayısı")
    args = parser.parse_args(argv)

    from trafikrag.evaluation.run_eval import load_questions

    if args.bm25:
        retriever = build_bm25_retriever(args.bm25)
    else:
        from trafikrag.bootstrap import build_container
        from trafikrag.env import load_env_file
        from trafikrag.retrieval.retriever import build_retriever

        load_env_file()
        retriever = build_retriever(build_container(args.config, skip={"llm"}))
    report = evaluate_outcome(retriever, load_questions(args.questions), args.k)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
