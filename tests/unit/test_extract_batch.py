"""Toplu LLM bilgi çıkarımı (scripts/extract_batch.py) birim testleri."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from trafikrag.extraction.loading import collect_facts, read_batch_record

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = ROOT / "scripts" / "extract_batch.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("extract_batch_script", SCRIPT_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _FakeLLM:
    def __init__(self, responses: dict[str, str | Exception]):
        self.responses = responses
        self.calls: list[str] = []

    def complete(self, prompt: str, *, system=None, json_schema=None, think=False, on_event=None) -> str:
        for key, value in self.responses.items():
            if key in prompt:
                self.calls.append(key)
                if isinstance(value, Exception):
                    raise value
                return value
        raise AssertionError(f"Beklenmeyen prompt: {prompt[:80]}")


def _ok_payload(quote: str) -> str:
    return json.dumps(
        {
            "plaintiff_fault": 0.25,
            "defendant_fault": 0.75,
            "disability_rate": 0.1,
            "injury_type": "bacak kırığı",
            "awarded_items": {"surekli_isgoremezlik": 100000},
            "outcome": "kismen_kabul",
            "evidence": {
                "plaintiff_fault": quote,
                "defendant_fault": quote,
                "disability_rate": quote,
                "injury_type": quote,
                "awarded_items.surekli_isgoremezlik": quote,
            },
        },
        ensure_ascii=False,
    )


def test_default_cache_dir_matches_load_facts_default() -> None:
    mod = _load_module()
    assert mod.default_cache_dir("local", "qwen3:8b") == Path("data/interim/facts/local_qwen3_8b")
    assert mod.default_cache_dir("local", None) == Path("data/interim/facts/local_qwen3_8b")

    llm, model_name = mod.build_llm("local", "qwen3:8b", num_predict=4000)
    assert model_name == "qwen3:8b"
    assert llm.num_predict == 4000


def test_run_batch_writes_loading_compatible_records_and_resumes(tmp_path: Path) -> None:
    mod = _load_module()
    raw_dir = tmp_path / "raw"
    cache_dir = tmp_path / "cache"
    raw_dir.mkdir()

    quote = "davacının %25 kusurlu, davalının %75 kusurlu, %10 maluliyet, bacak kırığı, 100.000 TL"
    (raw_dir / "karar_1.txt").write_text(f"HÜKÜM: Davanın kısmen kabulü ile {quote}.", encoding="utf-8")
    (raw_dir / "karar_2.txt").write_text(f"HÜKÜM: Davanın reddine {quote}.", encoding="utf-8")

    llm = _FakeLLM(
        {
            "karar_1": _ok_payload(quote),
            "karar_2": RuntimeError("bağlantı zaman aşımı"),
        }
    )

    counts = mod.run_batch(raw_dir=raw_dir, cache_dir=cache_dir, llm=llm, quiet=True)
    assert counts == {"total": 2, "ok": 1, "error": 1, "skipped": 0, "processed": 2}

    # loading.py uyumluluğu
    assert read_batch_record(cache_dir, "karar_1") is not None
    assert read_batch_record(cache_dir, "karar_2") is None
    facts, with_llm = collect_facts(["karar_1", "karar_2"], raw_dir, cache_dir)
    assert len(facts) == 2
    assert with_llm == 1
    assert facts[0].plaintiff_fault == 0.25

    # İkinci çalıştırma: her ikisini de atlamalı (retry_errors=False)
    llm2 = _FakeLLM({})
    counts2 = mod.run_batch(raw_dir=raw_dir, cache_dir=cache_dir, llm=llm2, quiet=True)
    assert counts2 == {"total": 2, "ok": 0, "error": 0, "skipped": 2, "processed": 0}
    assert llm2.calls == []

    # retry_errors=True yalnızca hatalı karar_2'yi yeniden dener
    llm3 = _FakeLLM({"karar_2": _ok_payload(quote)})
    counts3 = mod.run_batch(raw_dir=raw_dir, cache_dir=cache_dir, llm=llm3, retry_errors=True, quiet=True)
    assert counts3 == {"total": 2, "ok": 1, "error": 0, "skipped": 1, "processed": 1}
    assert llm3.calls == ["karar_2"]


def test_run_batch_respects_limit(tmp_path: Path) -> None:
    mod = _load_module()
    raw_dir = tmp_path / "raw"
    cache_dir = tmp_path / "cache"
    raw_dir.mkdir()

    quote = "davacının %25 kusurlu"
    for i in range(1, 4):
        (raw_dir / f"karar_{i}.txt").write_text(f"HÜKÜM: {quote}.", encoding="utf-8")

    llm = _FakeLLM({f"karar_{i}": _ok_payload(quote) for i in range(1, 4)})
    counts = mod.run_batch(raw_dir=raw_dir, cache_dir=cache_dir, llm=llm, limit=2, quiet=True)
    assert counts["processed"] == 2
    assert counts["ok"] == 2
    assert len(llm.calls) == 2
