"""Emsal tarafının kurulumu ve API için sunumu.

- build_backend: config dosyasından retriever (+ opsiyonel LLM) ve analiz ayarlarını kurar.
- load_corpus: veritabanından analyze() girdilerini okur (karar bilgileri, mahkeme düzeyleri, künyeler).
- present_precedents: analyze() çıktısındaki emsal kısmını künyelerle zenginleştirir.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from trafikrag.bootstrap import build_component, load_config
from trafikrag.domain.analysis import Citation
from trafikrag.domain.facts import ExtractedFacts
from trafikrag.ports.llm import LLM
from trafikrag.retrieval.embed_cache import CachingEmbedder
from trafikrag.retrieval.retriever import Retriever

DEFAULT_CONFIG = Path(__file__).resolve().parents[3] / "configs" / "mvp.yaml"
# decisions.court_level (detect_court_level) -> outcome_stats düzeyleri
COURT_LEVELS = {"ilk_derece": "ilk_derece", "bam": "istinaf"}
COURT_LEVEL_LABELS = {"ilk_derece": "İlk derece", "bam": "İstinaf (BAM)", "yargitay": "Yargıtay"}


@dataclass
class PrecedentBackend:
    retriever: Retriever
    llm: LLM | None = None
    settings: dict[str, int] = field(default_factory=dict)


def config_path() -> Path:
    raw = os.environ.get("APP_CONFIG")
    if not raw:
        return DEFAULT_CONFIG
    path = Path(raw)
    return path if path.is_absolute() else Path(__file__).resolve().parents[3] / path


def build_backend(path: Path | None = None) -> PrecedentBackend:
    """Bağlantı kurmaz; veritabanı ve Ollama ilk aramada kullanılır."""
    cfg = load_config(path or config_path())
    retrieval = cfg.get("retrieval", {})
    retriever = Retriever(
        embedder=CachingEmbedder(build_component("embedder", cfg["embedder"])),
        vector_store=build_component("vector_store", cfg["vector_store"]),
        lexical=build_component("lexical", cfg["lexical"]) if "lexical" in cfg else None,
        reranker=build_component("reranker", cfg["reranker"]) if "reranker" in cfg else None,
        mode=retrieval.get("mode", "vector"),
        top_k=retrieval.get("top_k", 8),
        top_n=cfg.get("reranker", {}).get("top_n"),
        rrf_k=retrieval.get("rrf_k", 60),
        boost_weights=retrieval.get("boost"),
    )
    llm = build_component("llm", cfg["llm"]) if "llm" in cfg else None
    settings = {k: int(v) for k, v in (cfg.get("analysis") or {}).items()}
    return PrecedentBackend(retriever=retriever, llm=llm, settings=settings)


@dataclass
class Corpus:
    facts: dict[str, ExtractedFacts]
    court_levels: dict[str, str]
    headers: dict[str, dict]


def load_corpus(session: Any) -> Corpus:
    from trafikrag.db import DecisionRepository, FactsRepository

    headers = DecisionRepository(session).headers()
    court_levels = {
        decision_id: COURT_LEVELS[h["court_level"]]
        for decision_id, h in headers.items()
        if h.get("court_level") in COURT_LEVELS
    }
    return Corpus(facts=FactsRepository(session).all_domain(), court_levels=court_levels, headers=headers)


def case_no(header: dict) -> str:
    parts = []
    if header.get("esas_no"):
        parts.append(f"E. {header['esas_no']}")
    if header.get("karar_no"):
        parts.append(f"K. {header['karar_no']}")
    return ", ".join(parts)


_COURT_ABBREVIATIONS = (
    ("Asliye Ticaret Mahkemesi", "ATM"),
    ("Asliye Hukuk Mahkemesi", "AHM"),
    ("Bölge Adliye Mahkemesi", "BAM"),
    ("Hukuk Dairesi", "HD"),
)
_STATEMENT = re.compile(r"^(?P<text>.*?)\s*\[(?P<number>\d+)\]$")


def short_court(court: str) -> str:
    """"İstanbul Anadolu 7. Asliye Ticaret Mahkemesi" -> "İstanbul Anadolu 7. ATM"."""
    out = " ".join((court or "").split())
    for long, short in _COURT_ABBREVIATIONS:
        out = out.replace(long, short)
    return out


def _header_view(decision_id: str, headers: dict[str, dict]) -> dict:
    header = headers.get(decision_id, {})
    return {
        "decision_id": decision_id,
        "court": header.get("court", ""),
        "court_short": short_court(header.get("court", "")),
        "year": (header.get("date") or "")[:4],
        "court_level": COURT_LEVEL_LABELS.get(header.get("court_level", ""), "Diğer"),
        "case_no": case_no(header),
        "date": header.get("date", ""),
    }


def present_precedents(risk: dict, citations: list[Citation], headers: dict[str, dict]) -> dict:
    """API yanıtının emsal kısmı: künyeli emsal listesi, sonuç dağılımı ve kaynaklı özet."""
    numbered = [
        {"number": n, **_header_view(c.decision_id, headers), "chunk_id": c.chunk_id, "quote": c.quote}
        for n, c in enumerate(citations, start=1)
    ]
    precedents = [
        {**_header_view(row["decision_id"], headers), **{k: v for k, v in row.items() if k != "decision_id"}}
        for row in risk.get("precedent_facts", [])
    ]
    by_number = {c["number"]: c for c in numbered}
    statements = []
    for line in (risk.get("summary") or "").splitlines():
        match = _STATEMENT.match(line.strip())
        if match and int(match["number"]) in by_number:
            cited = by_number[int(match["number"])]
            statements.append({
                "number": cited["number"], "text": match["text"], "decision_id": cited["decision_id"],
                "court_short": cited["court_short"], "year": cited["year"], "case_no": cited["case_no"],
            })
    retrieval = risk.get("retrieval") or {}
    return {
        "status": risk.get("status"),
        "summary": risk.get("summary", ""),
        "statements": statements,
        "citations": numbered,
        "precedents": precedents,
        "retrieved_decisions": retrieval.get("decisions", 0),
        "relaxed": bool(retrieval.get("relaxed")),
        "outcome_distribution": risk.get("outcome_distribution"),
    }
