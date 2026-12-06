"""Kararları parçalayıp gömer ve vektör deposu + sözcük indeksine yazar.

Kullanım:
    python scripts/index_corpus.py                       # configs/default.yaml, gerçek model ve Postgres
    python scripts/index_corpus.py --config configs/experiments/a_naive.yaml
    python scripts/index_corpus.py --dry-run             # sahte embedder + bellek içi depolar, model/DB gerekmez

Veri hattı (clean, dedupe, topic_filter, split, index) çalışıp data/interim/decisions.jsonl üretilmediyse
önce o çalıştırılır; --rerun-ingestion ile zorlanabilir. Komut tekrar çalıştırılabilir (upsert).
"""
import argparse
import os
import sys
import time
from pathlib import Path

from trafikrag.env import load_env_file
from trafikrag.bootstrap import build_component, load_config
from trafikrag.db import DecisionRepository, create_session_factory
from trafikrag.ingestion.runner import run_pipeline
from trafikrag.ingestion.steps.index import (
    drop_header_chunks,
    extract_decision_topics,
    index_chunks,
    read_decisions_jsonl,
)

DRY_RUN_OVERRIDES = {
    "embedder": {"type": "fake", "dim": 16},
    "vector_store": {"type": "memory"},
    "lexical": {"type": "bm25"},
}


def prepare_chunks(decisions, chunker, keep_headers: bool = False) -> tuple[list, int, int]:
    chunks = [chunk for decision in decisions for chunk in chunker.chunk(decision)]
    if keep_headers:
        return chunks, 0, 0
    return drop_header_chunks(chunks)


def sync_decisions_to_db(decisions) -> int:
    """Kararları ve konu etiketlerini PostgreSQL `decisions` tablosuna upsert eder."""
    topics_by_id = {d.id: extract_decision_topics(d) for d in decisions}
    session_factory = create_session_factory()
    with session_factory() as session:
        written = DecisionRepository(session).upsert_many(decisions, topics_by_id=topics_by_id)
        session.commit()
    return written


def main(argv: list[str] | None = None) -> int:
    load_env_file()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, default=Path("configs/default.yaml"))
    parser.add_argument("--limit", type=int, default=None, help="yalnızca ilk N karar")
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--keep-headers", action="store_true", help="künye parçalarını atma")
    parser.add_argument("--rerun-ingestion", action="store_true", help="veri hattını yeniden çalıştır")
    parser.add_argument("--decisions-only", action="store_true", help="yalnızca decisions tablosunu doldur (embedding yok)")
    parser.add_argument("--dry-run", action="store_true", help="sahte embedder ve bellek içi depolarla dene")
    args = parser.parse_args(argv)

    config = load_config(args.config)
    interim_dir = Path(config.get("ingestion", {}).get("interim_dir", "data/interim"))
    decisions_path = interim_dir / "decisions.jsonl"
    if args.rerun_ingestion or not decisions_path.exists():
        print("Veri hattı çalışıyor...")
        run_pipeline(config)
    decisions = read_decisions_jsonl(decisions_path)
    if args.limit is not None:
        decisions = decisions[: args.limit]

    if not args.dry_run and (args.decisions_only or os.environ.get("DATABASE_URL")):
        started_db = time.perf_counter()
        synced = sync_decisions_to_db(decisions)
        print(f"{synced} karar `decisions` tablosuna yazıldı ({time.perf_counter() - started_db:.1f} sn)")
        if args.decisions_only:
            return 0

    if args.dry_run:
        config = {**config, **DRY_RUN_OVERRIDES}
    chunker = build_component("chunker", config["chunker"])
    chunks, trimmed, dropped = prepare_chunks(decisions, chunker, args.keep_headers)
    print(f"{len(decisions)} karar -> {len(chunks)} parça (künye: {trimmed} kırpıldı, {dropped} atıldı)")

    embedder = build_component("embedder", config["embedder"])
    vector_store = build_component("vector_store", config["vector_store"])
    lexical = build_component("lexical", config["lexical"]) if "lexical" in config else None

    started = time.perf_counter()
    written = index_chunks(chunks, embedder, vector_store, lexical, batch_size=args.batch_size)
    print(f"{written} parça yazıldı ({time.perf_counter() - started:.1f} sn)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
