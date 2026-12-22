"""Karar metinlerinden toplu LLM bilgi çıkarımı (kaldığı yerden devam / resume destekli).

Her karar için `<cache-dir>/<decision_id>.json` dosyası üretir:
- Başarılıysa: `{"decision_id": ..., "status": "ok", "facts": ..., "warnings": ...}`
- Hata olursa: `{"decision_id": ..., "status": "error", "error": ...}` (süreç durmaz)

Çıktılar `src/trafikrag/extraction/loading.py` ve `scripts/load_facts.py` ile doğrudan uyumludur.

Kullanım:
    python scripts/extract_batch.py --backend local --model qwen3:8b
    python scripts/extract_batch.py --backend local --model qwen3:8b --limit 10
    python scripts/extract_batch.py --backend claude --retry-errors
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import asdict
from pathlib import Path

from trafikrag.adapters.llms.claude import ClaudeLLM
from trafikrag.adapters.llms.local import DEFAULT_MODEL as DEFAULT_LOCAL_MODEL
from trafikrag.adapters.llms.local import LocalLLM
from trafikrag.env import load_env_file
from trafikrag.extraction.extractor import extract_facts
from trafikrag.ingestion.steps.clean import clean_text
from trafikrag.ports.llm import LLM

DEFAULT_RAW_DIR = Path("data/txt_dosyalar")
DEFAULT_FACTS_ROOT = Path("data/interim/facts")


def _natural_key(path: Path) -> tuple[str, int, str]:
    match = re.match(r"^(.*?)(\d+)$", path.stem)
    if match:
        return (match.group(1), int(match.group(2)), path.name)
    return (path.stem, -1, path.name)


def sanitize_model_name(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", model.strip()).strip("_") or "default"


def default_cache_dir(backend: str, model: str | None) -> Path:
    effective_model = model or (DEFAULT_LOCAL_MODEL if backend == "local" else "default")
    return DEFAULT_FACTS_ROOT / f"{backend}_{sanitize_model_name(effective_model)}"


def build_llm(backend: str, model: str | None, *, num_predict: int | None = None) -> tuple[LLM, str]:
    if backend == "local":
        effective = model or DEFAULT_LOCAL_MODEL
        return LocalLLM(model=effective, num_predict=num_predict), effective
    if backend == "claude":
        llm = ClaudeLLM(model=model) if model else ClaudeLLM()
        return llm, getattr(llm, "model", model or "claude")
    raise ValueError(f"Desteklenmeyen backend: {backend}")


def _write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(path)


def _existing_status(cache_file: Path) -> str | None:
    if not cache_file.exists():
        return None
    try:
        data = json.loads(cache_file.read_text(encoding="utf-8"))
        return data.get("status")
    except (OSError, json.JSONDecodeError):
        return None


def run_batch(
    *,
    raw_dir: Path,
    cache_dir: Path,
    llm: LLM,
    backend: str = "local",
    model_name: str = DEFAULT_LOCAL_MODEL,
    limit: int | None = None,
    retry_errors: bool = False,
    quiet: bool = False,
) -> dict[str, int]:
    """`raw_dir` içindeki tüm kararları işleyip `cache_dir`'e yazar. Özet sayaçları döner."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(raw_dir.glob("*.txt"), key=_natural_key)
    total = len(files)

    counts = {"total": total, "ok": 0, "error": 0, "skipped": 0, "processed": 0}

    for idx, raw_path in enumerate(files, start=1):
        decision_id = raw_path.stem
        cache_file = cache_dir / f"{decision_id}.json"
        prev_status = _existing_status(cache_file)

        if prev_status == "ok" or (prev_status == "error" and not retry_errors):
            counts["skipped"] += 1
            continue

        if limit is not None and counts["processed"] >= limit:
            break

        started = time.perf_counter()
        try:
            text = clean_text(raw_path.read_text(encoding="utf-8"))
            facts, warnings = extract_facts(decision_id, text, llm)
            elapsed = round(time.perf_counter() - started, 2)

            if warnings == ["json çözülemedi"]:
                record = {
                    "decision_id": decision_id,
                    "status": "error",
                    "backend": backend,
                    "model": model_name,
                    "elapsed_seconds": elapsed,
                    "error": "json çözülemedi",
                    "warnings": warnings,
                }
                counts["error"] += 1
            else:
                record = {
                    "decision_id": decision_id,
                    "status": "ok",
                    "backend": backend,
                    "model": model_name,
                    "elapsed_seconds": elapsed,
                    "facts": asdict(facts),
                    "warnings": warnings,
                }
                counts["ok"] += 1
        except Exception as exc:  # noqa: BLE001 — tekil karar hatası toplu akışı durdurmamalı
            elapsed = round(time.perf_counter() - started, 2)
            record = {
                "decision_id": decision_id,
                "status": "error",
                "backend": backend,
                "model": model_name,
                "elapsed_seconds": elapsed,
                "error": f"{type(exc).__name__}: {exc}",
            }
            counts["error"] += 1

        _write_json_atomic(cache_file, record)
        counts["processed"] += 1

        if not quiet:
            status = record["status"]
            extra = f" ({record.get('error', '')[:80]})" if status == "error" else ""
            print(
                f"[{idx}/{total}] {decision_id}: {status} ({elapsed:.1f}s)"
                f" | ok={counts['ok']} err={counts['error']} skip={counts['skipped']}{extra}",
                flush=True,
            )

    return counts


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--backend", choices=("local", "claude"), default="local", help="LLM arka ucu")
    parser.add_argument("--model", default=None, help="Model adı (local için varsayılan: qwen3:8b)")
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR, help="Ham karar .txt klasörü")
    parser.add_argument("--cache-dir", type=Path, default=None, help="Karar başına JSON çıktı klasörü")
    parser.add_argument("--limit", type=int, default=None, help="Bu çalıştırmada işlenecek en fazla karar sayısı")
    parser.add_argument(
        "--retry-errors",
        action="store_true",
        help="Önceden status='error' olarak kaydedilmiş kararları yeniden dene",
    )
    parser.add_argument(
        "--num-predict",
        type=int,
        default=None,
        help="Yerel Ollama için maksimum çıktı token sınırı (varsayılan: 2000)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    load_env_file()
    args = parse_args(argv)

    if not args.raw_dir.is_dir():
        print(f"Ham karar klasörü bulunamadı: {args.raw_dir}", file=sys.stderr)
        return 2

    cache_dir = args.cache_dir or default_cache_dir(args.backend, args.model)
    llm, model_name = build_llm(args.backend, args.model, num_predict=args.num_predict)

    print(
        f"Toplu çıkarım başlıyor: backend={args.backend}, model={model_name}, "
        f"raw_dir={args.raw_dir}, cache_dir={cache_dir}",
        flush=True,
    )
    counts = run_batch(
        raw_dir=args.raw_dir,
        cache_dir=cache_dir,
        llm=llm,
        backend=args.backend,
        model_name=model_name,
        limit=args.limit,
        retry_errors=args.retry_errors,
    )
    print(json.dumps(counts, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
