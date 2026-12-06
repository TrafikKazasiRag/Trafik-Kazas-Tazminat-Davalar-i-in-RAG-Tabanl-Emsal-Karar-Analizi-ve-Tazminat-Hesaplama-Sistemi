"""Sonuç dağılımı, Wilson güven aralığı ve beklenen değer (risk/outcome_stats.py)."""
from __future__ import annotations

import math
from decimal import Decimal
from typing import Any

from trafikrag.calculation.parameters import round_currency, to_decimal
from trafikrag.domain.facts import ExtractedFacts
from trafikrag.extraction.validators import ALLOWED_OUTCOMES

OUTCOME_CATEGORIES = tuple(sorted(ALLOWED_OUTCOMES))
# Sonuç etiketleri mahkeme düzeyine göre farklı şeyleri ölçer: ilk derecede davanın esası
# (kabul / kısmen kabul / ret), istinafta ilk derece kararına yapılan başvurunun akıbeti
# (istinaf reddi / kaldırma). İkisi aynı dağılımda sayılırsa oranlar anlamsızlaşır.
LEVEL_CATEGORIES: dict[str, tuple[str, ...]] = {
    "ilk_derece": ("kabul", "kismen_kabul", "ret"),
    "istinaf": ("istinaf_reddi", "kaldirma"),
}
DEFAULT_LEVEL = "ilk_derece"
DEFAULT_MIN_SAMPLES = 10
Z_95 = 1.959963984540054

NOT_A_PREDICTION_WARNING = (
    "Bu oranlar benzer emsal kararlardaki sonuçların dağılımıdır; davanızın sonucu için tahmin veya "
    "kazanma olasılığı değildir. Değerlendirmede (leave-one-out) emsal sonuçları, her zaman en sık "
    "sonucu söyleyen basit kuraldan anlamlı ölçüde daha iyi bir tahmin vermedi."
)
SELECTION_BIAS_WARNING = (
    "Veri seti UYAP Emsal'de yayımlanmış kararlardan oluşur; yayımlanan kararlar tüm davaları temsil "
    "etmez ve sulh veya feragatle biten davalar hiç yer almaz."
)


def wilson_confidence_interval(
    successes: int, total: int, z: float = Z_95
) -> tuple[Decimal, Decimal]:
    """Wilson güven aralığı alt ve üst sınırlarını (Decimal, 4 ondalık) hesaplar."""
    if total <= 0:
        return Decimal("0.0000"), Decimal("0.0000")

    p_hat = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = p_hat + z2 / (2.0 * total)
    margin = z * math.sqrt((p_hat * (1.0 - p_hat) / total) + (z2 / (4.0 * total * total)))

    lower = max(0.0, (center - margin) / denom)
    upper = min(1.0, (center + margin) / denom)
    return (
        to_decimal(f"{lower:.4f}"),
        to_decimal(f"{upper:.4f}"),
    )


def compute_outcome_stats(
    facts_list: list[ExtractedFacts],
    min_samples: int = DEFAULT_MIN_SAMPLES,
    *,
    level: str = DEFAULT_LEVEL,
    court_levels: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Emsal kararlardaki sonuçların dağılımını ve Wilson güven aralıklarını hesaplar.

    Yalnızca `level` düzeyinin sonuç kategorileri sayılır; sonucu belirsiz (None) kararlar ve başka
    düzeyin etiketleri dışarıda kalır. `court_levels` (karar kimliği -> "ilk_derece" | "istinaf")
    verilirse, düzeyi farklı kararlar etiketlerinden bağımsız olarak çıkarılır.
    """
    if level not in LEVEL_CATEGORIES:
        raise ValueError(f"level {tuple(LEVEL_CATEGORIES)} değerlerinden biri olmalı: {level!r}")
    categories = LEVEL_CATEGORIES[level]
    pool = [
        f for f in facts_list
        if court_levels is None or court_levels.get(f.decision_id) == level
    ]
    valid_outcomes = [f.outcome for f in pool if f.outcome in categories]
    excluded = len(facts_list) - len(valid_outcomes)  # başka düzey, belirsiz ve diğer etiketler
    n = len(valid_outcomes)
    excluded_note = (
        [f"Sonucu belirsiz veya bu düzeye ait olmayan {excluded} karar sayılmadı."] if excluded else []
    )

    if n < min_samples:
        return {
            "status": "yetersiz_emsal",
            "level": level,
            "sample_size": n,
            "excluded": excluded,
            "min_samples_required": min_samples,
            "message": f"Yetersiz emsal ({n} < {min_samples}); sonuç dağılımı gösterilmez.",
            "probabilities": None,
            # oran gösterilmediği için oranlara dair uyarılar (tahmin değildir, seçim yanlılığı) eklenmez
            "warnings": [
                f"Emsal sayısı eşik değerin ({min_samples}) altında olduğundan dağılım hesaplanmadı",
                *excluded_note,
            ],
        }

    warnings = [NOT_A_PREDICTION_WARNING, SELECTION_BIAS_WARNING, *excluded_note]

    counts = {cat: 0 for cat in categories}
    for outcome in valid_outcomes:
        counts[outcome] += 1

    probabilities: dict[str, dict[str, Any]] = {}
    for cat in categories:
        k = counts[cat]
        ci_low, ci_high = wilson_confidence_interval(k, n)
        probabilities[cat] = {
            "count": k,
            "proportion": to_decimal(f"{k / n:.4f}"),
            "wilson_95_ci": (ci_low, ci_high),
        }

    return {
        "status": "ok",
        "level": level,
        "sample_size": n,
        "excluded": excluded,
        "min_samples_required": min_samples,
        "probabilities": probabilities,
        "warnings": warnings,
    }


def compute_expected_value(
    net_compensation: Decimal | int | str,
    total_costs: Decimal | int | str,
    counter_attorney_fee: Decimal | int | str,
    p_accept: Decimal | int | str,
    p_reject: Decimal | int | str,
) -> Decimal:
    """Basit beklenen değer: BD = P_kabul * T_net - M_toplam - P_ret * V_karsi."""
    t_net = to_decimal(net_compensation)
    m_top = to_decimal(total_costs)
    v_karsi = to_decimal(counter_attorney_fee)
    p_kab = to_decimal(p_accept)
    p_ret = to_decimal(p_reject)

    bd = (p_kab * t_net) - m_top - (p_ret * v_karsi)
    return round_currency(bd)
