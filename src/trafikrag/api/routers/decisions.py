"""Router: decisions

Emsal kararların künyeli listesi ve tek bir kararın tam metni. Sonuç ekranındaki emsal kartları,
alıntının kararın içinde gerçekten geçtiğini kullanıcının görebilmesi için tam metne buradan ulaşır.

- GET /api/decisions               künye listesi (bölüm metinleri olmadan), sayfalı
- GET /api/decisions/{decision_id} künye, bölümler ve karardan çıkarılan bilgiler
"""
from __future__ import annotations

from dataclasses import asdict
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import SQLAlchemyError

from trafikrag.api.deps import get_decision_repo, get_facts_repo
from trafikrag.db import DecisionRepository, FactsRepository
from trafikrag.services.precedents import header_view

router = APIRouter(prefix="/decisions", tags=["Decisions"])

VERITABANI_YOK = "Karar veritabanına şu an ulaşılamıyor."
CourtLevel = Literal["ilk_derece", "bam", "yargitay", "diger"]


def _header(record: Any) -> dict:
    header = {
        "court": record.court, "court_level": record.court_level, "esas_no": record.esas_no,
        "karar_no": record.karar_no, "date": record.date,
    }
    return {**header_view(record.id, {record.id: header}), "source_url": record.source_url}


@router.get("")
def list_decisions(
    court_level: Optional[CourtLevel] = Query(default=None, description="ilk_derece, bam, yargitay veya diger"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    repo: DecisionRepository = Depends(get_decision_repo),
) -> dict[str, Any]:
    try:
        records = repo.list(court_level=court_level, limit=limit, offset=offset)
        total = repo.count(court_level=court_level)
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail=VERITABANI_YOK) from exc
    return {"total": total, "limit": limit, "offset": offset, "items": [_header(r) for r in records]}


@router.get("/{decision_id}")
def get_decision(
    decision_id: str,
    decisions: DecisionRepository = Depends(get_decision_repo),
    facts: FactsRepository = Depends(get_facts_repo),
) -> dict[str, Any]:
    try:
        record = decisions.get(decision_id)
        facts_record = facts.get(decision_id) if record is not None else None
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail=VERITABANI_YOK) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Karar bulunamadı.")
    extracted = None
    if facts_record is not None:
        extracted = {k: v for k, v in asdict(FactsRepository.to_domain(facts_record)).items() if k != "decision_id"}
    return {
        **_header(record),
        "topics": list(record.topics or []),
        "sections": [{"kind": s.get("kind", ""), "text": s.get("text", "")} for s in (record.sections or [])],
        "facts": extracted,
    }
