"""Ollama üzerinden embedder (torch/FlagEmbedding gerekmez). build(cfg) -> Embedder

Varsayılan model bge-m3: bge_m3.py ile aynı model ve aynı boyut (1024), yalnızca yerel Ollama sunucusunda
çalışır. Model önce `ollama pull bge-m3` ile indirilmelidir. Vektörler L2 normuna getirilir.
"""
from __future__ import annotations

import math
from typing import Any, Callable

import requests

DEFAULT_MODEL = "bge-m3"
DEFAULT_URL = "http://localhost:11434"


def _post(url: str, payload: dict, timeout: int) -> dict:
    response = requests.post(f"{url}/api/embed", json=payload, timeout=timeout)
    response.raise_for_status()
    return response.json()


class OllamaEmbedder:
    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        url: str = DEFAULT_URL,
        batch_size: int = 32,
        dim: int | None = 1024,
        timeout: int = 300,
        post: Callable[[str, dict, int], dict[str, Any]] = _post,
    ) -> None:
        if batch_size < 1:
            raise ValueError("embedder.batch_size en az 1 olmalı")
        self._model = model
        self._url = url.rstrip("/")
        self._batch_size = batch_size
        self._dim = dim
        self._timeout = timeout
        self._post = post

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self._batch_size):
            batch = texts[start : start + self._batch_size]
            data = self._post(self._url, {"model": self._model, "input": batch, "truncate": True}, self._timeout)
            embeddings = data.get("embeddings") or []
            if len(embeddings) != len(batch):
                raise RuntimeError(f"Ollama {len(batch)} metin için {len(embeddings)} vektör döndürdü")
            for vector in embeddings:
                values = [float(v) for v in vector]
                if self._dim is not None and len(values) != self._dim:
                    raise RuntimeError(
                        f"{self._model} {len(values)} boyutlu vektör döndürdü; beklenen {self._dim}"
                    )
                norm = math.sqrt(sum(v * v for v in values))
                vectors.append([v / norm for v in values] if norm else values)
        return vectors


def build(cfg: dict) -> OllamaEmbedder:
    return OllamaEmbedder(
        model=cfg.get("model", DEFAULT_MODEL),
        url=cfg.get("url", DEFAULT_URL),
        batch_size=cfg.get("batch_size", 32),
        dim=cfg.get("dim", 1024),
        timeout=cfg.get("timeout", 300),
    )
