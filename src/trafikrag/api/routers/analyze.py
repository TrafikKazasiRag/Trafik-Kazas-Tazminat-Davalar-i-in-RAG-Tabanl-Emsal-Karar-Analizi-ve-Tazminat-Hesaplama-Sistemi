"""POST /api/analyze: hesap + emsal analizi (services.analyze.analyze tek giriş noktası).

Tutarlar yalnızca hesap motorundan gelir. Emsal tarafı (arama, karar bilgileri, sonuç dağılımı, kaynaklı
özet) veritabanı ve Ollama gerektirir; kullanılamıyorsa yanıt yalnızca hesapla ve bir uyarıyla döner.
"""

from __future__ import annotations

from datetime import date, datetime
from functools import lru_cache
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from trafikrag.calculation.engine import CalculationEngine, deduplicate_warnings
from trafikrag.calculation.parameters import to_decimal
from trafikrag.domain.analysis import AnalysisResult, CaseInput
from trafikrag.services.analyze import analyze
from trafikrag.services.precedents import PrecedentBackend, build_backend, load_corpus, present_precedents

router = APIRouter(prefix="/analyze", tags=["Analyze"])
engine = CalculationEngine()  # parametre dosyaları bir kez okunur

EMSAL_KAPALI_UYARI = "Emsal araması şu an kullanılamıyor (veritabanı veya model bağlantısı yok); yalnızca hesap gösteriliyor."

AccidentType = Literal[
    "carpisma",
    "yaya_carpmasi",
    "tek_tarafli",
    "park_halindeki_arac",
    "diger",
]
CaseType = Literal["yaralanma", "olum", "hasar"]


class AnalyzeRequest(BaseModel):
    case_type: Optional[CaseType] = Field(default=None)
    narrative: Optional[str] = Field(default=None, max_length=5000)
    accident_type: Optional[AccidentType] = Field(default=None)
    victim_role: Optional[str] = Field(default=None)  # surucu, yolcu, yaya
    seatbelt_or_helmet: Optional[bool] = Field(default=None)
    non_pecuniary_claim: Optional[float] = Field(default=None, ge=0.0)
    age: Optional[int] = Field(default=None, ge=0, le=120)
    gender: Optional[str] = Field(default=None)
    injury_type: Optional[str] = Field(default=None, max_length=200)
    disability_rate: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    monthly_income: Optional[float] = Field(default=None, ge=0.0)
    income_basis: Optional[str] = Field(default=None)
    plaintiff_fault: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    temporary_incapacity_months: Optional[float] = Field(default=None, ge=0.0)
    accident_date: Optional[str] = Field(default=None)
    include_summary: bool = Field(default=True, description="Emsallerden kaynaklı LLM özeti üretilsin mi")


@lru_cache(maxsize=1)
def _backend() -> PrecedentBackend | None:
    try:
        return build_backend()
    except Exception:  # config, ortam değişkeni veya adaptör eksik
        return None


def get_precedent_backend() -> PrecedentBackend | None:
    return _backend()


def get_session_factory():
    from trafikrag.db.session import get_default_session_factory

    return get_default_session_factory()


def _optional_decimal(value: float | None):
    return to_decimal(value) if value is not None else None


def _case_input(request: AnalyzeRequest) -> CaseInput:
    parsed_accident_date: Optional[date] = None
    if request.accident_date:
        try:
            parsed_accident_date = datetime.strptime(request.accident_date, "%Y-%m-%d").date()
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail="Geçersiz kaza tarihi formatı. YYYY-AA-GG formatı bekleniyor.",
            ) from exc
    return CaseInput(
        narrative=(request.narrative or "").strip(),
        case_type=request.case_type,
        accident_type=request.accident_type,
        age=request.age,
        gender=request.gender,
        monthly_income=_optional_decimal(request.monthly_income),
        income_basis=request.income_basis,
        injury_type=request.injury_type,
        disability_rate=_optional_decimal(request.disability_rate),
        temporary_incapacity_months=_optional_decimal(request.temporary_incapacity_months),
        plaintiff_fault=_optional_decimal(request.plaintiff_fault),
        accident_date=parsed_accident_date,
    )


def _run(case: CaseInput, backend: PrecedentBackend | None, include_summary: bool, session_factory) -> tuple[AnalysisResult, dict, list[str]]:
    """(sonuç, künyeler, ek uyarılar). Emsal tarafı hata verirse yalnızca hesap yapılır."""
    if backend is None or case.case_type == "olum":
        return analyze(case, engine=engine), {}, ([EMSAL_KAPALI_UYARI] if backend is None and case.case_type != "olum" else [])
    try:
        with session_factory() as session:
            corpus = load_corpus(session)
        result = analyze(
            case,
            engine=engine,
            retriever=backend.retriever,
            llm=backend.llm if include_summary else None,
            facts=corpus.facts,
            court_levels=corpus.court_levels,
            **backend.settings,
        )
        return result, corpus.headers, []
    except Exception:
        return analyze(case, engine=engine), {}, [EMSAL_KAPALI_UYARI]


@router.post("")
def analyze_case(
    request: AnalyzeRequest,
    backend: PrecedentBackend | None = Depends(get_precedent_backend),
    session_factory=Depends(get_session_factory),
) -> dict[str, Any]:
    case_input = _case_input(request)
    result, headers, extra_warnings = _run(case_input, backend, request.include_summary, session_factory)

    comp = dict(result.compensation or {})
    costs = dict(result.costs or {})
    warnings = deduplicate_warnings(list(result.warnings or []) + extra_warnings)
    errors = list(comp.get("errors") or [])
    if request.age is None and case_input.case_type != "olum" and "Kaza anındaki yaş girilmedi." not in warnings:
        warnings.append("Kaza anındaki yaş girilmedi.")

    has_errors = len(errors) > 0
    precedents = present_precedents(result.risk, result.citations, headers) if result.risk.get("retrieval") else None
    calc_summary = result.summary
    if precedents and precedents["summary"] and calc_summary.endswith(precedents["summary"]):
        calc_summary = calc_summary[: -len(precedents["summary"])].rstrip()

    status = "error" if has_errors else ("kapsam_disi" if result.risk.get("status") == "kapsam_disi" else "success")
    return {
        "status": status,
        "message": result.summary if status != "success" else "Hesaplama tamamlandı.",
        "case_summary": {
            "case_type": case_input.case_type,
            "accident_type": request.accident_type,
            "victim_role": request.victim_role,
            "seatbelt_or_helmet": request.seatbelt_or_helmet,
            "non_pecuniary_claim": request.non_pecuniary_claim,
            "age": case_input.age,
            "gender": case_input.gender,
            "injury_type": case_input.injury_type,
            "monthly_income": _str_or_none(case_input.monthly_income),
            "income_basis": case_input.income_basis,
            "disability_rate": _str_or_none(case_input.disability_rate),
            "temporary_incapacity_months": _str_or_none(case_input.temporary_incapacity_months),
            "plaintiff_fault": _str_or_none(case_input.plaintiff_fault),
            "accident_date": str(case_input.accident_date) if case_input.accident_date else None,
            "narrative_given": bool(case_input.narrative),
        },
        "calculation_results": {
            "summary": calc_summary,
            "compensation": comp,
            "costs": costs,
            "risk": result.risk.get("status", "emsal_aranmadi"),
            "warnings": warnings,
            "errors": errors,
        },
        "precedent_analysis": precedents,
        "precedent_citations": precedents["citations"] if precedents else [],
    }


def _str_or_none(value: Any) -> str | None:
    return str(value) if value is not None else None
