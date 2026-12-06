"""Karar bilgilerini (sonuç + varsa LLM çıkarımı) PostgreSQL `extracted_facts` tablosuna yükler.

Önce `decisions` tablosu dolu olmalı (FK): python scripts/index_corpus.py --decisions-only

Kullanım:
    python scripts/load_facts.py
    python scripts/load_facts.py --cache-dir data/interim/facts/local_qwen3_8b
"""
import argparse
import sys
from collections import Counter
from pathlib import Path

from trafikrag.env import load_env_file
from trafikrag.db import DecisionRepository, FactsRepository, create_session_factory
from trafikrag.extraction.loading import collect_facts


def main(argv: list[str] | None = None) -> int:
    load_env_file()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--raw-dir", type=Path, default=Path("data/txt_dosyalar"))
    parser.add_argument("--cache-dir", type=Path, default=Path("data/interim/facts/local_qwen3_8b"),
                        help="extract_batch karar başına çıktı klasörü")
    args = parser.parse_args(argv)

    session_factory = create_session_factory()
    with session_factory() as session:
        decision_ids = [record.id for record in DecisionRepository(session).list(limit=100_000)]
        if not decision_ids:
            print("decisions tablosu boş: önce `python scripts/index_corpus.py --decisions-only` çalıştırın")
            return 1
        cache_dir = args.cache_dir if args.cache_dir.exists() else None
        facts, with_llm = collect_facts(decision_ids, args.raw_dir, cache_dir)
        repo = FactsRepository(session)
        for item in facts:
            repo.upsert(item)
        session.commit()

    outcomes = Counter(f.outcome or "belirsiz" for f in facts)
    print(f"{len(facts)} karar yüklendi; LLM çıkarımı olan: {with_llm}")
    print("Sonuç dağılımı:", dict(outcomes.most_common()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
