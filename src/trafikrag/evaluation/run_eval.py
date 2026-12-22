"""Bir experiment config'iyle tüm değerlendirme setini çalıştırır.

Kullanım: python -m trafikrag.evaluation.run_eval configs/experiments/a_naive.yaml data/eval/questions.jsonl

Değerlendirme seti JSONL: her satır {"query": "...", "relevant_decision_ids": ["..."], "filters": {...}, "case_type": "..."}
(`filters` ve `case_type` opsiyonel; case_type yumuşak konu boost'u içindir). İlgililik karar düzeyinde
ölçülür: aynı karardan gelen tekrarlar bir sayılır. Rapora sorgu başına gecikme (ms) de eklenir.
"""
import json
import sys
import time
from pathlib import Path

from trafikrag.bootstrap import build_container
from trafikrag.env import load_env_file
from trafikrag.evaluation.metrics import hit_rate, mean, ndcg, reciprocal_rank
from trafikrag.retrieval.retriever import Retriever, build_retriever

DEFAULT_K = 8


def load_questions(path: str | Path) -> list[dict]:
    questions = []
    with open(path, encoding="utf-8") as f:
        for number, line in enumerate(f, start=1):
            if not line.strip():
                continue
            item = json.loads(line)
            if not item.get("query") or not item.get("relevant_decision_ids"):
                raise ValueError(f"{path}:{number}: 'query' ve 'relevant_decision_ids' gerekli")
            questions.append(item)
    return questions


def _unique(ids: list[str]) -> list[str]:
    return list(dict.fromkeys(ids))


def evaluate(retriever: Retriever, questions: list[dict], k: int = DEFAULT_K) -> dict:
    hits, rrs, ndcgs, latencies = [], [], [], []
    for item in questions:
        started = time.perf_counter()
        results = retriever.retrieve(item["query"], item.get("filters"), item.get("case_type"))
        latencies.append((time.perf_counter() - started) * 1000)
        ranked = _unique([r.chunk.decision_id for r in results])
        relevant = set(item["relevant_decision_ids"])
        hits.append(hit_rate(ranked, relevant, k))
        rrs.append(reciprocal_rank(ranked, relevant, k))
        ndcgs.append(ndcg(ranked, relevant, k))
    latencies.sort()
    p95 = latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))] if latencies else 0.0
    return {
        "questions": len(questions),
        "k": k,
        f"hit_rate@{k}": mean(hits),
        f"mrr@{k}": mean(rrs),
        f"ndcg@{k}": mean(ndcgs),
        "latency_ms_mean": mean(latencies),
        "latency_ms_p95": p95,
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    config_path, questions_path = argv
    for path in (config_path, questions_path):
        if not Path(path).is_file():
            print(f"Dosya bulunamadı: {path}", file=sys.stderr)
            return 2
    load_env_file()
    container = build_container(config_path, skip={"llm"})
    k = container["config"].get("retrieval", {}).get("eval_k", DEFAULT_K)
    report = evaluate(build_retriever(container), load_questions(questions_path), k)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
