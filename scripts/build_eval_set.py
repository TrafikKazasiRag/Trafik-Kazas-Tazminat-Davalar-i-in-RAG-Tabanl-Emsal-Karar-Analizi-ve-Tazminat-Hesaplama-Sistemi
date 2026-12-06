"""data/interim/decisions.jsonl'dan leave-one-out sonuç tahmini eval seti üretir.

Kullanım:
    python scripts/build_eval_set.py
    python scripts/build_eval_set.py --level istinaf --labels istinaf_reddi kismen_kabul kabul ret
Çıktı data/eval/outcome_loo.jsonl (karar metninden türediği için git'e girmez).
"""
import argparse
import json
from pathlib import Path

from trafikrag.evaluation.eval_set import (
    DEFAULT_QUERY_CHARS, LEVELS, build_questions, read_decisions, summarize, write_jsonl,
)
from trafikrag.ingestion.steps.topic_filter import detect_outcome


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--decisions", type=Path, default=Path("data/interim/decisions.jsonl"))
    parser.add_argument("--texts", type=Path, default=Path("data/txt_dosyalar"), help="sonuç tespiti için ham metinler")
    parser.add_argument("--out", type=Path, default=Path("data/eval/outcome_loo.jsonl"))
    parser.add_argument("--level", choices=LEVELS, default="ilk_derece")
    parser.add_argument("--labels", nargs="+", default=["kabul", "kismen_kabul", "ret"])
    parser.add_argument("--max-chars", type=int, default=DEFAULT_QUERY_CHARS)
    args = parser.parse_args(argv)

    decisions = read_decisions(args.decisions)
    outcomes = {}
    for decision in decisions:
        text_path = args.texts / f"{decision['id']}.txt"
        full_text = text_path.read_text(encoding="utf-8") if text_path.exists() else "\n".join(
            s["text"] for s in decision["sections"])
        outcomes[decision["id"]] = detect_outcome(full_text)
    questions = build_questions(decisions, outcomes, level=args.level, labels=tuple(args.labels),
                                max_chars=args.max_chars)
    write_jsonl(questions, args.out)
    print(json.dumps(summarize(questions), ensure_ascii=False, indent=2))
    print(f"{len(questions)} soru -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
