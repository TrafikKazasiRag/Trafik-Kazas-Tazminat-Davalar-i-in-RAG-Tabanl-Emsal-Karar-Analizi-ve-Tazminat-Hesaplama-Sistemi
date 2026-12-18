"""POST /api/analyze: hesap + emsal analizi (services.analyze.analyze tek giriş noktası).

Tutarlar yalnızca hesap motorundan gelir. Emsal tarafı (arama, karar bilgileri, sonuç dağılımı, kaynaklı
özet) veritabanı ve Ollama gerektirir; kullanılamıyorsa yanıt yalnızca hesapla ve bir uyarıyla döner.
"""

from __future__ import annotations

from datetime import date, datetime
from functools import lru_cache
import json
import queue
import threading
from typing import Any, Callable, Literal, Optional

from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic_core import to_jsonable_python

from trafikrag.api.checks import input_checks
from trafikrag.api.presentation import group_warnings
from trafikrag.calculation.engine import CalculationEngine, deduplicate_warnings
from trafikrag.calculation.parameters import to_decimal
from trafikrag.domain.analysis import ALLOWED_PLAINTIFF_FAULTS, AnalysisResult, CaseInput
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
    case_type: CaseType
    narrative: Optional[str] = Field(default=None, max_length=5000)
    accident_type: Optional[AccidentType] = Field(default=None)
    victim_role: Optional[Literal["surucu", "yolcu", "yaya"]] = Field(default=None)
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
    show_thinking: bool = Field(
        default=False, description="Geliştirici: modelin düşünme (CoT) metnini akışta gönder; doğrulanmaz, süreyi uzatır"
    )

    @field_validator("plaintiff_fault")
    @classmethod
    def _validate_plaintiff_fault_steps(cls, value: Optional[float]) -> Optional[float]:
        if value is not None and Decimal(str(value)) not in ALLOWED_PLAINTIFF_FAULTS:
            raise ValueError(
                "Davacı kusur oranı yalnızca %0, %25, %50, %75 veya %100 (0, 0.25, 0.5, 0.75, 1) olabilir."
            )
        return value

    @model_validator(mode="after")
    def _validate_required_fields(self) -> "AnalyzeRequest":
        # Ölümlü kazalar kapsam dışı olduğundan diğer alanlar zorunlu tutulmaz
        if self.case_type == "olum":
            return self

        required_fields = (
            ("accident_date", "Kaza tarihi"),
            ("accident_type", "Kaza oluş türü"),
            ("narrative", "Olay anlatımı"),
            ("age", "Yaş"),
            ("gender", "Cinsiyet"),
            ("monthly_income", "Aylık gelir"),
            ("income_basis", "Gelir esası"),
            ("disability_rate", "Maluliyet oranı"),
            ("temporary_incapacity_months", "Geçici iş göremezlik süresi"),
            ("non_pecuniary_claim", "Manevi tazminat talebi"),
            ("victim_role", "Kazadaki konum"),
            ("plaintiff_fault", "Davacı kusur oranı"),
        )
        missing: list[str] = []
        for attr, label in required_fields:
            val = getattr(self, attr)
            if val is None or (isinstance(val, str) and not val.strip()):
                missing.append(label)
        if self.victim_role != "yaya" and self.seatbelt_or_helmet is None:
            missing.append("Emniyet kemeri / kask")
        if missing:
            raise ValueError(f"Hesaplama için zorunlu alanlar boş bırakılamaz: {', '.join(missing)}.")
        return self


@lru_cache(maxsize=1)
def _backend() -> PrecedentBackend | None:
    try:
        return build_backend()
    except Exception:  # config, ortam değişkeni veya adaptör eksik
        return None


def get_precedent_backend() -> PrecedentBackend | None:
    return _backend()


def get_session_factory():
    """Veritabanı oturum fabrikası; DATABASE_URL tanımlı değilse None (analiz yalnızca hesapla döner)."""
    from trafikrag.db.session import get_default_session_factory

    try:
        return get_default_session_factory()
    except RuntimeError:  # DATABASE_URL yok (ör. .env oluşturulmamış)
        return None


def _usable_backend(backend: PrecedentBackend | None, session_factory) -> PrecedentBackend | None:
    """Emsal araması hem arama bileşenlerini hem karar veritabanını ister; biri yoksa kapalı sayılır."""
    return backend if session_factory is not None else None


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


def _run(
    case: CaseInput,
    backend: PrecedentBackend | None,
    request: AnalyzeRequest,
    session_factory,
    progress: Callable[[dict], None] | None = None,
) -> tuple[AnalysisResult, dict, list[str]]:
    """(sonuç, künyeler, ek uyarılar). Emsal tarafı hata verirse yalnızca hesap yapılır."""
    if backend is None or case.case_type == "olum":
        warnings = [EMSAL_KAPALI_UYARI] if backend is None and case.case_type != "olum" else []
        return analyze(case, engine=engine, progress=progress), {}, warnings
    try:
        with session_factory() as session:
            corpus = load_corpus(session)
        result = analyze(
            case,
            engine=engine,
            retriever=backend.retriever,
            llm=backend.llm if request.include_summary else None,
            facts=corpus.facts,
            court_levels=corpus.court_levels,
            think=request.include_summary and request.show_thinking,
            progress=progress,
            **backend.settings,
        )
        return result, corpus.headers, []
    except Exception:
        if progress is not None:
            progress({"type": "stage", "key": "arama", "status": "error", "message": EMSAL_KAPALI_UYARI})
        return analyze(case, engine=engine, progress=progress), {}, [EMSAL_KAPALI_UYARI]


@router.post("")
def analyze_case(
    request: AnalyzeRequest,
    backend: PrecedentBackend | None = Depends(get_precedent_backend),
    session_factory=Depends(get_session_factory),
) -> dict[str, Any]:
    case_input = _case_input(request)
    backend = _usable_backend(backend, session_factory)
    return _response(request, case_input, *_run(case_input, backend, request, session_factory))


@router.post("/stream")
def analyze_case_stream(
    request: AnalyzeRequest,
    backend: PrecedentBackend | None = Depends(get_precedent_backend),
    session_factory=Depends(get_session_factory),
) -> StreamingResponse:
    """Aynı analiz, ilerleme olaylarıyla: her satır bir JSON (NDJSON). Son satır {"type": "result", "data": ...}.

    Olaylar: {"type": "plan", "stages": [...]} ; {"type": "stage", "key", "status", "seconds", ...} ;
    özet sırasında {"type": "prompt", "tokens_estimate"}, {"type": "thinking" | "content", "text"}, {"type": "done", ...}.
    """
    case_input = _case_input(request)
    backend = _usable_backend(backend, session_factory)
    events: queue.Queue = queue.Queue()

    def worker() -> None:
        try:
            result = _response(request, case_input, *_run(case_input, backend, request, session_factory, events.put))
            events.put({"type": "result", "data": result})
        except Exception as exc:  # beklenmeyen hata: akış yarıda kalmasın
            events.put({"type": "error", "message": f"Analiz tamamlanamadı: {type(exc).__name__}"})
        finally:
            events.put(None)

    def lines():
        yield _line({"type": "plan", "stages": _plan(case_input, backend, request)})
        threading.Thread(target=worker, daemon=True).start()
        while (event := events.get()) is not None:
            yield _line(event)

    return StreamingResponse(lines(), media_type="application/x-ndjson")


STAGE_LABELS = {
    "hesap": "Tazminat hesabı",
    "arama": "Benzer kararların aranması",
    "dagilim": "Karar bilgileri ve sonuç dağılımı",
    "ozet": "Kaynaklı özetin yazılması (dil modeli)",
}


def _plan(case: CaseInput, backend: PrecedentBackend | None, request: AnalyzeRequest) -> list[dict]:
    keys = ["hesap"]
    if backend is not None and case.case_type != "olum":
        keys += ["arama", "dagilim"]
        if request.include_summary and backend.llm is not None:
            keys.append("ozet")
    return [{"key": k, "label": STAGE_LABELS[k]} for k in keys]


def _line(event: dict) -> bytes:
    # to_jsonable_python: Decimal -> str, normal yanıtla aynı serileştirme
    return (json.dumps(to_jsonable_python(event), ensure_ascii=False) + "\n").encode("utf-8")


def _response(
    request: AnalyzeRequest, case_input: CaseInput, result: AnalysisResult, headers: dict, extra_warnings: list[str]
) -> dict[str, Any]:

    comp = dict(result.compensation or {})
    costs = dict(result.costs or {})
    warnings = deduplicate_warnings(list(result.warnings or []) + extra_warnings)
    errors = list(comp.get("errors") or [])
    if case_input.case_type != "olum":
        # girdi kontrolleri listenin başına: kullanıcının önce bunları görmesi gerekir
        warnings[:0] = input_checks(
            victim_role=request.victim_role, age=case_input.age, monthly_income=case_input.monthly_income,
            income_basis=case_input.income_basis, narrative=case_input.narrative,
            plaintiff_fault=case_input.plaintiff_fault,
        )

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
        "warning_groups": group_warnings(warnings),
        "precedent_analysis": precedents,
        "precedent_citations": precedents["citations"] if precedents else [],
    }


def _str_or_none(value: Any) -> str | None:
    return str(value) if value is not None else None
