"""Yumuşak yeniden sıralama: kaza tipi ve mahkeme derecesine göre skor artırımı.

Ön filtreden farkı: uyumsuz parçalar elenmez, yalnızca uyumlu olanların skoru çarpanla artar.
Ağırlıklar config'den gelir (retrieval.boost):

    boost:
      topic: 0.2              # parçanın topics listesi case_type'ı içeriyorsa skor * 1.2
      court_level:            # mahkeme adında anahtar sözcük geçiyorsa skor * (1 + ağırlık)
        yargıtay: 0.1
        bölge adliye: 0.05
"""
from trafikrag.domain.decision import ScoredChunk


def _lower(text: str) -> str:
    # Python'un lower()'ı "İ" ve "I" harflerini Türkçe'ye göre çevirmez
    return text.replace("İ", "i").replace("I", "ı").lower()


def boost_factor(chunk, case_type: str | None, weights: dict) -> float:
    factor = 1.0
    topic_weight = weights.get("topic", 0.0)
    if case_type and topic_weight and case_type in (chunk.metadata.get("topics") or []):
        factor += topic_weight
    court = _lower(str(chunk.metadata.get("court", "")))
    for keyword, weight in (weights.get("court_level") or {}).items():
        if _lower(keyword) in court:
            factor += weight
    return factor


def apply_boost(
    candidates: list[ScoredChunk], case_type: str | None, weights: dict | None
) -> list[ScoredChunk]:
    """Skorları çarpanla artırıp yeniden sıralar; ağırlık yoksa listeyi olduğu gibi döner."""
    if not weights:
        return candidates
    boosted = []
    for item in candidates:
        factor = boost_factor(item.chunk, case_type, weights)
        # negatif skorda (reranker logit'i) çarpan skoru kötüleştirir; bölerek yükseltiriz
        score = item.score * factor if item.score >= 0 else item.score / factor
        boosted.append(ScoredChunk(item.chunk, score))
    boosted.sort(key=lambda item: item.score, reverse=True)
    return boosted
