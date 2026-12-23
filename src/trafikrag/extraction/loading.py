"""Çıkarım sonuçlarını `extracted_facts` tablosu için birleştirir.

Her karar için bir ExtractedFacts üretilir:
- Sonuç (outcome) her zaman kural tabanlı detect_outcome ile hüküm bölümünden okunur; LLM'e sorulmaz.
- extract_batch önbelleğinde o karar için başarılı (status "ok") bir kayıt varsa kusur, maluliyet, yaralanma,
  hükmedilen kalemler ve dayanak alıntıları oradan alınır ve güncel doğrulayıcıdan yeniden geçirilir;
  böylece doğrulama kuralları değişince LLM'i tekrar çalıştırmak gerekmez. Yoksa yalnızca sonuç dolu olur.
Böylece toplu çıkarım bitmeden de sonuç dağılımı bütün kararlar üzerinden hesaplanabilir; çıkarım
ilerledikçe yükleme yeniden çalıştırılır (upsert).
"""
from __future__ import annotations

import json
from dataclasses import fields
from pathlib import Path

from trafikrag.domain.facts import ExtractedFacts
from trafikrag.extraction.validators import validate_facts
from trafikrag.ingestion.steps.clean import clean_text
from trafikrag.ingestion.steps.topic_filter import detect_outcome

FACT_FIELDS = {f.name for f in fields(ExtractedFacts)}


def read_batch_record(cache_dir: Path, decision_id: str) -> dict | None:
    """extract_batch'in karar başına önbellek dosyasındaki facts sözlüğü (yalnızca status "ok")."""
    path = cache_dir / f"{decision_id}.json"
    if not path.exists():
        return None
    record = json.loads(path.read_text(encoding="utf-8"))
    if record.get("status") != "ok" or not record.get("facts"):
        return None
    return record["facts"]


def build_facts(decision_id: str, raw_text: str, batch_facts: dict | None = None) -> ExtractedFacts:
    outcome = detect_outcome(raw_text)
    data = {k: v for k, v in (batch_facts or {}).items() if k in FACT_FIELDS}
    data["decision_id"] = decision_id
    facts = ExtractedFacts(**data)
    facts.outcome = None
    facts.awarded_items = dict(facts.awarded_items or {})
    facts.evidence = {k: v for k, v in (facts.evidence or {}).items() if k != "outcome"}
    if batch_facts:
        facts, _ = validate_facts(facts, clean_text(raw_text))
    facts.outcome = None if outcome == "belirsiz" else outcome
    return facts


def collect_facts(decision_ids: list[str], raw_dir: Path, cache_dir: Path | None) -> tuple[list[ExtractedFacts], int]:
    """(facts listesi, LLM bilgisi bulunan karar sayısı) döner. Ham metni olmayan karar atlanır."""
    out: list[ExtractedFacts] = []
    with_llm = 0
    for decision_id in decision_ids:
        raw_path = raw_dir / f"{decision_id}.txt"
        if not raw_path.exists():
            continue
        batch = read_batch_record(cache_dir, decision_id) if cache_dir else None
        with_llm += batch is not None
        out.append(build_facts(decision_id, raw_path.read_text(encoding="utf-8"), batch))
    return out, with_llm
