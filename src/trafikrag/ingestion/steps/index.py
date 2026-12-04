"""index.py: Kararları ve chunk'ları indeksleme, metadata ve konu etiketleme adımı."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from trafikrag.domain.decision import Chunk, Decision, Section
from trafikrag.ports.embedder import Embedder
from trafikrag.ports.lexical_index import LexicalIndex
from trafikrag.ports.vector_store import VectorStore
from trafikrag.retrieval.topics import classify_topic

# Künye satırları: mahkeme, esas/karar no, dava ve tarih bilgileri. Uzun satırlar (dava metni) künye sayılmaz.
_HEADER_LINE = re.compile(
    # [İIiı]: re.IGNORECASE Türkçe İ/ı eşlemesini yapmaz ("Dava Tarihi" gibi karma harfli künyeler için)
    r"^(ESAS\s*NO|KARAR\s*NO|DAVA\s*TAR[İIiı]H[İIiı]|KARAR\s*TAR[İIiı]H[İIiı]|DAVA|NUMARASI|MAHKEMES[İIiı])\s*:",
    re.IGNORECASE,
)
_HEADER_SCAN_LINES = 40
_HEADER_LINE_MAX_CHARS = 150
MIN_CHUNK_CHARS = 200  # künye atıldıktan sonra bundan kısa kalan ilk olay parçası ("Yukarıda yazılı..." gibi kalıp) atılır


def strip_header(text: str) -> str:
    """Kararın başındaki künye bloğunu (T.C., mahkeme, esas/karar no, dava, tarih) atar.

    Yalnızca ilk blok taranır: uzun bir satıra (anlatım metni) gelince tarama durur.
    """
    lines = text.split("\n")
    last = -1
    for index, line in enumerate(lines[:_HEADER_SCAN_LINES]):
        stripped = line.strip()
        if len(stripped) > _HEADER_LINE_MAX_CHARS:
            break
        if _HEADER_LINE.match(stripped):
            last = index
    return "\n".join(lines[last + 1 :]).strip() if last >= 0 else text


def drop_header_chunks(chunks: list[Chunk]) -> tuple[list[Chunk], int, int]:
    """Bölümün ilk parçasındaki künyeyi temizler; geriye anlamlı metin kalmazsa parçayı atar.

    Dönüş: (temizlenmiş parçalar, metni kırpılan parça sayısı, tamamen atılan parça sayısı).
    """
    result: list[Chunk] = []
    trimmed = 0
    dropped = 0
    for chunk in chunks:
        if chunk.section_kind != "olay" or chunk.metadata.get("part") != 0:
            result.append(chunk)
            continue
        text = strip_header(chunk.text)
        if len(text) < MIN_CHUNK_CHARS:
            dropped += 1
            continue
        if text != chunk.text:
            trimmed += 1
        result.append(Chunk(chunk.id, chunk.decision_id, chunk.section_kind, text, chunk.metadata))
    return result, trimmed, dropped


def read_decisions_jsonl(path: Path) -> list[Decision]:
    """write_decisions_jsonl çıktısını Decision nesnelerine geri çevirir."""
    decisions: list[Decision] = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            item = json.loads(line)
            decisions.append(
                Decision(
                    id=item["id"],
                    court=item["court"],
                    esas_no=item["esas_no"],
                    karar_no=item["karar_no"],
                    date=item["date"],
                    source_url=item.get("source_url", ""),
                    sections=[Section(s["kind"], s["text"]) for s in item["sections"]],
                )
            )
    return decisions


def extract_decision_topics(decision: Decision) -> list[str]:
    """Karar düzeyindeki konuyu tespit eder ve liste (topics) olarak döndürür.

    Not: şimdilik tek etiket, classify_topic sonucu listeye sarılıyor.
    """
    topic = classify_topic(decision)
    return [topic] if topic else ["diger"]


def build_chunk_metadata(decision: Decision, section_kind: str) -> dict[str, Any]:
    """Her chunk için karar düzeyindeki 'topics' etiketini barındıran metadata sözlüğü üretir."""
    topics = extract_decision_topics(decision)
    return {
        "decision_id": decision.id,
        "court": decision.court,
        "date": decision.date,
        "section_kind": section_kind,
        "topics": topics,
    }


def index_decision(decision: Decision) -> list[dict[str, Any]]:
    """Kararın bölümlerini chunk verisi ve zenginleştirilmiş metadata ile hazırlar."""
    indexed_chunks = []
    for section in decision.sections:
        indexed_chunks.append({
            "text": section.text,
            "metadata": build_chunk_metadata(decision, section.kind),
        })
    return indexed_chunks


def index_chunks(
    chunks: list[Chunk],
    embedder: Embedder,
    vector_store: VectorStore,
    lexical: LexicalIndex | None = None,
    batch_size: int = 64,
) -> int:
    """Chunk'ları gömüp vektör deposuna (ve varsa sözcük indeksine) yazar; yazılan chunk sayısını döner.

    Aynı id tekrar yazılırsa depolar günceller, yani adım tekrar çalıştırılabilir (idempotent).
    """
    if batch_size <= 0:
        raise ValueError("batch_size pozitif olmalı")
    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        end = start + len(batch)
        try:
            vector_store.add(batch, embedder.embed([chunk.text for chunk in batch]))
        except Exception as exc:
            raise RuntimeError(f"vektör deposu yazımı {start}-{end} aralığında başarısız") from exc
        if lexical is not None:
            try:
                lexical.add(batch)
            except Exception as exc:
                raise RuntimeError(
                    f"sözcük indeksi yazımı {start}-{end} aralığında başarısız; "
                    f"vektör deposuna {end} chunk'a kadar yazıldı, adım yeniden çalıştırılabilir"
                ) from exc
    return len(chunks)


def write_decisions_jsonl(decisions: list[Decision], output_path: Path) -> Path:
    """Kararları ve konu etiketlerini JSONL formatında diske yazar (idempotent)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="\n") as f:
        for dec in decisions:
            topics = extract_decision_topics(dec)
            dec_dict = {
                "id": dec.id,
                "court": dec.court,
                "esas_no": dec.esas_no,
                "karar_no": dec.karar_no,
                "date": dec.date,
                "source_url": dec.source_url,
                "topics": topics,
                "sections": [{"kind": s.kind, "text": s.text} for s in dec.sections],
            }
            f.write(json.dumps(dec_dict, ensure_ascii=False) + "\n")
    return output_path