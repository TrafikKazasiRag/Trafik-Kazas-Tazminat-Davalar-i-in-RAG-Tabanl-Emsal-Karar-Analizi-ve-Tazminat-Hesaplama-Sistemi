"""Leave-one-out değerlendirme seti: her kararın olgusal anlatımından sorgu üretir.

Sorgu, kararın `olay` ve `gerekce` bölümlerindeki uzun (anlatım) satırlardan, bu sırayla oluşur; kısa satırlar
(künye, başlık) alınmaz. Birçok kararda `olay` yalnızca künye ve giriş cümlesidir, tarafların iddiaları
`gerekce` bölümünün başındadır. Sorgu en fazla `max_chars` karakter olduğundan mahkemenin değerlendirme ve
hüküm kısımlarına (sonucu ele verecek bölümler) genellikle ulaşmaz.
Sorgu kararın kendisini aramaz: `filters.exclude_decision_ids` ile karar sonuçtan çıkarılır.

Soru satırı: {"id", "query", "outcome", "level", "relevant_decision_ids", "filters"}
`relevant_decision_ids` yalnızca run_eval uyumluluğu içindir (aynı düzey ve sonuçlu diğer kararlar); sonuç
tahmini için asıl ölçüm evaluation/outcome_eval.py'dedir.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

LEVELS = ("ilk_derece", "istinaf", "yargitay")
NARRATIVE_MIN_CHARS = 150  # bundan kısa satırlar künye/başlık sayılır
DEFAULT_QUERY_CHARS = 1500
QUERY_SECTIONS = ("olay", "gerekce")


def court_level(court: str) -> str:
    lowered = court.replace("İ", "i").replace("I", "ı").lower()
    if "yargıtay" in lowered:
        return "yargitay"
    if "bölge adliye" in lowered or "istinaf" in lowered:
        return "istinaf"
    return "ilk_derece"


def make_query(text: str, max_chars: int = DEFAULT_QUERY_CHARS) -> str:
    """Metnin anlatım satırlarını sırayla birleştirir, max_chars'ta keser (kelime ortasında kesmez)."""
    lines = [line.strip() for line in text.split("\n")]
    text = " ".join(line for line in lines if len(line) >= NARRATIVE_MIN_CHARS)
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars]
    return cut.rsplit(" ", 1)[0] if " " in cut else cut


def read_decisions(path: str | Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def build_questions(
    decisions: list[dict],
    outcomes: dict[str, str],
    *,
    level: str = "ilk_derece",
    labels: tuple[str, ...] = ("kabul", "kismen_kabul", "ret"),
    max_chars: int = DEFAULT_QUERY_CHARS,
    min_query_chars: int = 200,
) -> list[dict]:
    """Seçilen düzeydeki, sonucu `labels` içinde olan ve yeterli anlatımı bulunan kararlar için soru üretir."""
    if level not in LEVELS:
        raise ValueError(f"level {LEVELS} değerlerinden biri olmalı: {level!r}")
    pool = []
    for decision in decisions:
        outcome = outcomes.get(decision["id"])
        if outcome in labels and court_level(decision["court"]) == level:
            body = "\n".join(s["text"] for kind in QUERY_SECTIONS for s in decision["sections"] if s["kind"] == kind)
            query = make_query(body, max_chars)
            if len(query) >= min_query_chars:
                pool.append((decision["id"], outcome, query))
    by_outcome: dict[str, list[str]] = {}
    for decision_id, outcome, _ in pool:
        by_outcome.setdefault(outcome, []).append(decision_id)
    return [
        {
            "id": decision_id,
            "query": query,
            "outcome": outcome,
            "level": level,
            "relevant_decision_ids": [d for d in by_outcome[outcome] if d != decision_id],
            "filters": {"exclude_decision_ids": [decision_id]},
        }
        for decision_id, outcome, query in pool
    ]


def summarize(questions: list[dict]) -> dict:
    counts = Counter(q["outcome"] for q in questions)
    total = len(questions)
    majority = counts.most_common(1)[0] if counts else ("", 0)
    return {
        "questions": total,
        "outcomes": dict(counts),
        "majority_class": majority[0],
        "majority_baseline": round(majority[1] / total, 4) if total else 0.0,
    }


def write_jsonl(questions: list[dict], path: str | Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for question in questions:
            f.write(json.dumps(question, ensure_ascii=False) + "\n")
