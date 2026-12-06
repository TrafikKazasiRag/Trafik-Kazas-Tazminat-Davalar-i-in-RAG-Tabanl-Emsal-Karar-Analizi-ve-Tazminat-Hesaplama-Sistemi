"""Risk modülü birim testleri (outcome_stats.py)."""
from __future__ import annotations

from decimal import Decimal

from trafikrag.domain.facts import ExtractedFacts
from trafikrag.extraction.validators import ALLOWED_OUTCOMES
from trafikrag.risk.outcome_stats import (
    LEVEL_CATEGORIES,
    OUTCOME_CATEGORIES,
    compute_expected_value,
    compute_outcome_stats,
    wilson_confidence_interval,
)


def test_outcome_categories_matches_allowed_outcomes():
    assert set(OUTCOME_CATEGORIES) == ALLOWED_OUTCOMES
    assert "istinaf_reddi" in OUTCOME_CATEGORIES
    assert "kaldirma" in OUTCOME_CATEGORIES
    level_labels = {label for labels in LEVEL_CATEGORIES.values() for label in labels}
    assert level_labels <= ALLOWED_OUTCOMES


def _facts(**counts):
    return [ExtractedFacts(decision_id=f"{o}{i}", outcome=o) for o, n in counts.items() for i in range(n)]


def test_insufficient_precedents_returns_yetersiz_emsal():
    stats = compute_outcome_stats(_facts(kabul=5), min_samples=10)
    assert stats["status"] == "yetersiz_emsal"
    assert stats["probabilities"] is None
    # oran gösterilmediği için "Bu oranlar ..." uyarıları eklenmez
    assert not any("oran" in w.lower() for w in stats["warnings"])


def test_ok_distribution_carries_not_a_prediction_warning():
    stats = compute_outcome_stats(_facts(kabul=5, ret=5), min_samples=10)
    assert stats["status"] == "ok"
    assert any("tahmin veya kazanma olasılığı değildir" in w for w in stats["warnings"])


def test_istinaf_outcomes_are_not_mixed_into_first_instance():
    facts = _facts(kabul=3, kismen_kabul=5, ret=2, istinaf_reddi=7, kaldirma=1) + [
        ExtractedFacts(decision_id="b1", outcome=None)
    ]
    stats = compute_outcome_stats(facts, min_samples=10)
    assert stats["level"] == "ilk_derece"
    assert stats["sample_size"] == 10
    assert stats["excluded"] == 9  # 8 istinaf etiketi + 1 belirsiz
    assert set(stats["probabilities"]) == {"kabul", "kismen_kabul", "ret"}
    assert stats["probabilities"]["kismen_kabul"]["proportion"] == Decimal("0.5000")


def test_istinaf_level_computes_wilson_ci():
    stats = compute_outcome_stats(_facts(istinaf_reddi=5, kaldirma=5, kabul=4), min_samples=10, level="istinaf")
    assert stats["status"] == "ok"
    assert stats["sample_size"] == 10
    ir_info = stats["probabilities"]["istinaf_reddi"]
    assert ir_info["count"] == 5
    assert ir_info["proportion"] == Decimal("0.5000")
    assert ir_info["wilson_95_ci"] == (Decimal("0.2366"), Decimal("0.7634"))


def test_court_levels_filter_by_decision_level():
    facts = _facts(kabul=12)
    levels = {f.decision_id: ("istinaf" if i < 4 else "ilk_derece") for i, f in enumerate(facts)}
    stats = compute_outcome_stats(facts, min_samples=5, court_levels=levels)
    assert stats["sample_size"] == 8
    assert stats["excluded"] == 4  # başka düzeydeki kararlar da sayılır
    assert any("4 karar sayılmadı" in w for w in stats["warnings"])


def test_unknown_level_is_rejected():
    import pytest
    with pytest.raises(ValueError):
        compute_outcome_stats([], level="yargitay")


def test_wilson_interval_bounds():
    low, high = wilson_confidence_interval(0, 10)
    assert low == Decimal("0.0000")
    assert Decimal("0.20") < high < Decimal("0.30")


def test_expected_value_hand_calculated():
    """BD = 0.70 * 100.000 - 10.000 - 0.20 * 30.000 = 70.000 - 10.000 - 6.000 = 54.000,00 TL."""
    bd = compute_expected_value(
        net_compensation=Decimal("100000.00"),
        total_costs=Decimal("10000.00"),
        counter_attorney_fee=Decimal("30000.00"),
        p_accept=Decimal("0.70"),
        p_reject=Decimal("0.20"),
    )
    assert isinstance(bd, Decimal)
    assert bd == Decimal("54000.00")
