"""Kademeli filtre gevşetme: dar kümede yeterli emsal çıkmazsa filtreyi adım adım kaldırır.

Amaç: kullanıcının formdaki dava türüyle (case_type) arama kümesini daraltmak, ama yanlış ya da eksik konu
etiketi yüzünden doğru emsalin kaybolmasını önlemek. Kademeler en dardan en genişe doğru denenir; ilk kademe
en az `min_decisions` farklı karar döndürürse orada durulur.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from trafikrag.domain.decision import ScoredChunk
from trafikrag.retrieval.topics import TOPICS


@dataclass
class RelaxedResult:
    results: list[ScoredChunk]
    filters: dict | None  # sonuçların alındığı filtre (None: filtresiz)
    level: int  # 0 = en dar kademe
    relaxed: bool  # en dar kademe yetmeyip gevşetildi mi
    decisions: int  # sonuçtaki farklı karar sayısı


def case_type_levels(case_type: str | None, base_filters: dict | None = None) -> list[dict | None]:
    """case_type için kademeleri döner: [konu + temel filtre, yalnız temel filtre].

    Bilinmeyen ya da boş case_type konu filtresi eklemez. Temel filtre (ör. exclude_decision_ids, tarih)
    her kademede korunur; yalnızca konu kısıtı gevşetilir.
    """
    base = dict(base_filters) if base_filters else None
    if case_type not in TOPICS:
        return [base]
    narrow = {**(base or {}), "topics": [case_type]}
    return [narrow, base]


def _decision_count(results: list[ScoredChunk]) -> int:
    return len({r.chunk.decision_id for r in results})


class RelaxingRetriever:
    """Retriever'ı sarar; `retrieve(query, filters, ...)` imzasına sahip her nesneyle çalışır."""

    def __init__(self, retriever: Any, min_decisions: int = 5) -> None:
        if min_decisions < 1:
            raise ValueError("min_decisions en az 1 olmalı")
        self._retriever = retriever
        self._min_decisions = min_decisions

    def retrieve(self, query: str, levels: list[dict | None] | None = None, **kwargs: Any) -> RelaxedResult:
        levels = levels or [None]
        best: RelaxedResult | None = None
        for index, filters in enumerate(levels):
            results = self._retriever.retrieve(query, filters, **kwargs)
            current = RelaxedResult(
                results=results,
                filters=filters,
                level=index,
                relaxed=index > 0,
                decisions=_decision_count(results),
            )
            if current.decisions >= self._min_decisions:
                return current
            if best is None or current.decisions >= best.decisions:  # eşitlikte daha geniş kademe
                best = current
        assert best is not None
        return best
