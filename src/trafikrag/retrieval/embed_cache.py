"""Sorgu embedding önbelleği: aynı metin tekrar gömülmez (ör. filtre gevşetmede aynı sorgu birkaç kez aranır)."""
from __future__ import annotations

from collections import OrderedDict
from threading import Lock

from trafikrag.ports.embedder import Embedder


class CachingEmbedder:
    """Embedder'ı sarar. Önbellekte olmayan metinler tek toplu çağrıda gömülür; sıra korunur."""

    def __init__(self, embedder: Embedder, maxsize: int = 256) -> None:
        if maxsize < 1:
            raise ValueError("maxsize en az 1 olmalı")
        self._embedder = embedder
        self._maxsize = maxsize
        self._cache: OrderedDict[str, list[float]] = OrderedDict()
        self._lock = Lock()
        self.hits = 0
        self.misses = 0

    def embed(self, texts: list[str]) -> list[list[float]]:
        with self._lock:
            missing = list(dict.fromkeys(t for t in texts if t not in self._cache))
            self.hits += len(texts) - sum(1 for t in texts if t in missing)
        if missing:
            vectors = self._embedder.embed(missing)
            with self._lock:
                self.misses += len(missing)
                for text, vector in zip(missing, vectors):
                    self._cache[text] = vector
                while len(self._cache) > self._maxsize:
                    self._cache.popitem(last=False)
        with self._lock:
            out = []
            for text in texts:
                if text in self._cache:
                    self._cache.move_to_end(text)
                    out.append(list(self._cache[text]))
                else:  # nadiren: aynı çağrıda maxsize'tan fazla farklı metin
                    out.append(list(self._embedder.embed([text])[0]))
            return out
