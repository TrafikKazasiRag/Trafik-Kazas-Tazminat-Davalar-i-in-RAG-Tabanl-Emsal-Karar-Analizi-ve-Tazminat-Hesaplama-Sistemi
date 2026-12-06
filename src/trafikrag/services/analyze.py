"""Tüm akışı birleştiren tek giriş noktası (issue #36).

validate_case -> hesaplama -> konu filtreli (gerekirse gevşetilen) retrieval -> emsal bilgileri ve
sonuç dağılımı -> LLM özeti (check_statements + topic_guard) -> AnalysisResult

İlkeler:
- Tutarlar yalnızca hesap motorundan gelir; emsal ve LLM hesaba dokunmaz, hesap emsal olmadan da çalışır.
- Kazanma olasılığı, beklenen değer veya dava açma tavsiyesi üretilmez. Sonuç dağılımı yalnızca ilk derece
  emsallerinden, "tahmin değildir" uyarısıyla verilir; az emsal varsa hiç verilmez ve başka konu kümesinden
  doldurulmaz.
- Ölümlü kazalar bu sürümde kapsam dışıdır: hesap, arama ve LLM çağrılmaz.

Taslak: Ahmet Talha Akyol'un 97b5452 commit'indeki akış; güncel Retriever/RelaxingRetriever ve
düzeye ayrılmış outcome_stats ile yeniden kuruldu.
"""
from __future__ import annotations

import time
from dataclasses import asdict
from typing import Any, Callable

from trafikrag.calculation.engine import CalculationEngine, deduplicate_warnings
from trafikrag.domain.analysis import AnalysisResult, CaseInput, validate_case
from trafikrag.domain.decision import ScoredChunk
from trafikrag.domain.facts import ExtractedFacts
from trafikrag.generation.summarizer import summarize
from trafikrag.ports.llm import LLM
from trafikrag.retrieval.relax import RelaxingRetriever, case_type_levels
from trafikrag.risk.outcome_stats import DEFAULT_MIN_SAMPLES, compute_outcome_stats

DEFAULT_CASE_TYPE = "yaralanma"
DEFAULT_MIN_DECISIONS = 5
DEFAULT_SUMMARY_CHUNKS = 6
OZET_HATA_UYARI = "Kaynaklı özet üretilemedi (dil modeline ulaşılamadı)"
KAPSAM_DISI_UYARI = "Ölümlü kazalar (destekten yoksun kalma) bu sürümde kapsam dışıdır"
GEVSETME_UYARI = "Seçilen dava türünde yeterli emsal bulunamadı; konu filtresi kaldırılarak arandı"
GEVSETME_DAGILIM_UYARI = (
    "Konu filtresi gevşetildiği için emsaller farklı dava türlerinden gelebilir; sonuç dağılımı gösterilmez"
)
EMSAL_ALANLARI = ("plaintiff_fault", "defendant_fault", "disability_rate", "injury_type", "awarded_items", "outcome")


def build_query_text(case: CaseInput) -> str:
    """Arama ve özetleme sorgusu: anlatım varsa o, yoksa formdaki alanlardan kısa bir metin."""
    if case.narrative and case.narrative.strip():
        return case.narrative.strip()
    parts = ["trafik kazası", case.case_type or DEFAULT_CASE_TYPE]
    if case.accident_type:
        parts.append(case.accident_type.replace("_", " "))
    if case.injury_type:
        parts.append(case.injury_type)
    if case.disability_rate is not None:
        parts.append("sürekli iş göremezlik maluliyet")
    return " ".join(parts)


def _decision_ids(results: list[ScoredChunk]) -> list[str]:
    return list(dict.fromkeys(r.chunk.decision_id for r in results))


EXCERPT_MAX_CHARS = 400


def best_excerpts(results: list[ScoredChunk], max_chars: int = EXCERPT_MAX_CHARS) -> dict[str, dict[str, str]]:
    """Her karar için aramada en üstte gelen parçadan kısa bir kesit: {"section", "text"}.

    Metin kararın kendi parçasıdır; yalnızca uzunsa sözcük sınırında kısaltılır ("…" ile).
    """
    out: dict[str, dict[str, str]] = {}
    for scored in results:
        chunk = scored.chunk
        if chunk.decision_id in out:
            continue
        text = " ".join(chunk.text.split())
        if len(text) > max_chars:
            cut = text[:max_chars].rsplit(" ", 1)[0]
            text = cut.rstrip(",;:") + " …"
        out[chunk.decision_id] = {"section": chunk.section_kind, "text": text}
    return out


def precedent_facts(
    decision_ids: list[str],
    facts: dict[str, ExtractedFacts],
    excerpts: dict[str, dict[str, str]] | None = None,
) -> list[dict[str, Any]]:
    """Bulunan emsallerin çıkarılmış bilgileri (dolu alanlar ve karar metninden dayanakları), sıralı.

    excerpts verilirse her satıra o karardan aramayla eşleşen en iyi parçanın kesiti eklenir.
    """
    rows = []
    for decision_id in decision_ids:
        found = facts.get(decision_id)
        if found is None:
            continue
        data = asdict(found)
        values = {k: data[k] for k in EMSAL_ALANLARI if data.get(k) not in (None, {}, "")}
        row = {"decision_id": decision_id, **values, "evidence": data.get("evidence") or {}}
        if excerpts and decision_id in excerpts:
            row["excerpt"] = excerpts[decision_id]
        rows.append(row)
    return rows


def analyze(
    case: CaseInput,
    *,
    retriever: Any | None = None,
    llm: LLM | None = None,
    facts: dict[str, ExtractedFacts] | None = None,
    court_levels: dict[str, str] | None = None,
    engine: CalculationEngine | None = None,
    min_decisions: int = DEFAULT_MIN_DECISIONS,
    min_samples: int = DEFAULT_MIN_SAMPLES,
    summary_chunks: int = DEFAULT_SUMMARY_CHUNKS,
    think: bool = False,
    progress: Callable[[dict], None] | None = None,
) -> AnalysisResult:
    """Formdan sonuca tek giriş noktası.

    retriever: `retrieve(query, filters, case_type=...)` imzalı nesne (retrieval.Retriever). Verilmezse
        yalnızca hesap yapılır.
    facts: karar kimliği -> ExtractedFacts (extract_batch çıktısı). Emsal bilgileri ve sonuç dağılımı için.
    court_levels: karar kimliği -> "ilk_derece" | "istinaf". Sonuç dağılımı yalnızca ilk derece kararlarından.
        Verilmezse düzey yalnızca sonuç etiketinden ayrılır; API bağlanırken mutlaka geçilmeli.
    min_samples: dağılım için gereken en az ilk derece karar sayısı. Retriever parça (chunk) döndürür ve
        birden fazla parça aynı karardan gelebilir; dağılımın pratikte hesaplanabilmesi için retriever'ın
        top_k / top_n değeri min_samples'tan belirgin biçimde büyük kurulmalı (ör. 50). Varsayılan Retriever
        ayarı (top_k=8) ile dağılım hep "yetersiz_emsal" kalır.
    summary_chunks: LLM özetine giden en iyi parça sayısı (geniş aday kümesinin tamamı gönderilmez).

    LLM özeti risk["summary"] alanında ayrıca, AnalysisResult.summary içinde hesap özetinin ardından döner.
    think: LLM'in düşünme (CoT) metnini de üret (doğrulanmaz, yalnızca ilerleme olaylarında akar).
    progress: aşama olayları için geri çağırma; {"type": "stage", "key", "status": "start" | "done",
        "seconds", ...} ve özet sırasında LLM akış olayları ({"type": "prompt" | "thinking" | "content" | "done"}).
    """
    notify = progress or (lambda event: None)
    clock: dict[str, float] = {}

    def start(key: str, **extra: Any) -> None:
        clock[key] = time.perf_counter()
        notify({"type": "stage", "key": key, "status": "start", **extra})

    def done(key: str, **extra: Any) -> None:
        notify({"type": "stage", "key": key, "status": "done",
                "seconds": round(time.perf_counter() - clock.get(key, time.perf_counter()), 2), **extra})

    # Kapsam dışı: hesap, arama ve LLM yok; hesapla ilgili girdi uyarıları da anlamsız olduğundan eklenmez
    if case.case_type == "olum":
        return AnalysisResult(
            summary="Ölümlü trafik kazaları (destekten yoksun kalma tazminatı) bu sürümde kapsam dışıdır.",
            compensation={"status": "kapsam_disi"},
            risk={"status": "kapsam_disi"},
            warnings=[KAPSAM_DISI_UYARI],
        )

    errors, validation_warnings = validate_case(case)
    if errors:
        return AnalysisResult(
            summary="Girdi doğrulama hatası nedeniyle analiz yapılamadı.",
            compensation={"label": "tahmini hesap", "errors": errors},
            warnings=list(validation_warnings),
        )

    # 1. Hesap: emsalden bağımsız, tüm tutarlar Decimal
    start("hesap")
    calc = (engine or CalculationEngine()).calculate(case)
    warnings: list[str] = list(calc.warnings)
    done("hesap")

    if retriever is None:
        return AnalysisResult(
            summary=calc.summary,
            compensation=calc.compensation,
            costs=calc.costs,
            risk={"status": "emsal_aranmadi"},
            warnings=deduplicate_warnings(warnings),
        )

    # 2. Konu filtreli retrieval; dar kümede yeterli karar yoksa yalnız konu filtresi gevşetilir
    case_type = case.case_type or DEFAULT_CASE_TYPE
    query = build_query_text(case)
    start("arama")
    relaxed = RelaxingRetriever(retriever, min_decisions=min_decisions).retrieve(
        query, case_type_levels(case_type), case_type=case_type
    )
    done("arama", decisions=relaxed.decisions, relaxed=relaxed.relaxed)
    if relaxed.relaxed:
        warnings.append(GEVSETME_UYARI)
    decision_ids = _decision_ids(relaxed.results)

    # 3. Emsal bilgileri ve ilk derece sonuç dağılımı. Dağılım yalnızca seçilen dava türünün kümesinden
    #    hesaplanır: konu filtresi gevşetildiyse (başka dava türlerinden kararlar karışmış olabilir) ya da
    #    emsal yetersizse gösterilmez; başka kümeden doldurulmaz.
    facts = facts or {}
    start("dagilim")
    if relaxed.relaxed:
        distribution = {
            "status": "konu_gevsetildi",
            "level": "ilk_derece",
            "sample_size": 0,
            "excluded": 0,
            "min_samples_required": min_samples,
            "message": GEVSETME_DAGILIM_UYARI,
            "probabilities": None,
            "warnings": [GEVSETME_DAGILIM_UYARI],
        }
    else:
        matched = [facts[d] for d in decision_ids if d in facts]
        distribution = compute_outcome_stats(
            matched, min_samples=min_samples, level="ilk_derece", court_levels=court_levels
        )
    warnings.extend(distribution["warnings"])
    risk = {
        "status": distribution["status"],
        "retrieval": {
            "decisions": relaxed.decisions,
            "relaxed": relaxed.relaxed,
            "filters": relaxed.filters,
        },
        "outcome_distribution": distribution,
        "precedent_facts": precedent_facts(decision_ids, facts, best_excerpts(relaxed.results)),
    }
    done("dagilim", distribution_status=distribution["status"], sample_size=distribution["sample_size"])

    # 4. LLM özeti: yalnızca karar metninden doğrulanan ifadeler kalır. Model hatası analizi durdurmaz.
    citations = []
    summary = calc.summary
    risk["summary"] = ""
    if llm is not None and relaxed.results:
        start("ozet", chunks=min(summary_chunks, len(relaxed.results)), think=think)
        llm_events = {"on_event": notify} if progress is not None else {}
        try:
            text, citations, gen_warnings = summarize(
                query, relaxed.results[:summary_chunks], llm, case_type=case_type,
                **({"think": True} if think else {}), **llm_events,
            )
        except Exception:  # ağ, zaman aşımı, model yok
            text, citations, gen_warnings = "", [], [OZET_HATA_UYARI]
        warnings.extend(gen_warnings)
        done("ozet", statements=len(citations))
        if text:
            risk["summary"] = text
            summary = f"{calc.summary}\n\n{text}"

    return AnalysisResult(
        summary=summary,
        citations=citations,
        compensation=calc.compensation,
        costs=calc.costs,
        risk=risk,
        warnings=deduplicate_warnings(warnings),
    )
