"""Arama zincirinin aşama aşama süresini ölçer (embedding, vektör, sözcük, reranker).

Amaç: hız iyileştirmesine geçmeden önce darboğazın nerede olduğunu görmek.

Kullanım:
    python scripts/profile_retrieval.py --dry-run
        Sahte embedder ve sentetik veri; model/DB gerekmez. Yalnızca script'in çalıştığını doğrular,
        gerçek süreleri göstermez.
    python scripts/profile_retrieval.py --memory --limit 100
        Gerçek embedder ve reranker (config'teki), bellek içi depo. Postgres gerekmez.
        Kararlar data/interim/decisions.jsonl dosyasından okunur.
    python scripts/profile_retrieval.py --config configs/experiments/d_rerank.yaml
        Config'teki gerçek bileşenlerle (pgvector, pg_fts). Önce indekslenmiş olmalı.

Konu filtresinin etkisi: --topics yaralanma olum hasar
    Her konu için sorguları filtreli ve filtresiz çalıştırır, süreleri karşılaştırır.
"""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

from trafikrag.bootstrap import ADAPTER_PACKAGES, build_component, load_config
from trafikrag.domain.decision import Chunk
from trafikrag.retrieval.retriever import Retriever

SAMPLE_QUERIES = [
    "yaya çarpması sonucu sürekli iş göremezlik tazminatı",
    "motosiklet sürücüsünün kask takmaması kusur indirimi",
    "ölüm nedeniyle destekten yoksun kalma tazminatı hesabı",
    "geçici iş göremezlik süresi ve bakıcı gideri",
    "zorunlu mali sorumluluk sigortası teminat limiti aşımı",
    "kusur oranının bilirkişi raporuyla belirlenmesi",
    "maluliyet oranı sağlık kurulu raporu ile uyuşmazlık",
    "manevi tazminat miktarının belirlenmesi ölçütleri",
]

STAGES = ("embed", "vektör_arama", "sözcük_arama", "rerank")


class Recorder:
    """Her aşamanın çağrı sürelerini ve (varsa) girdi boyutunu toplar."""

    def __init__(self) -> None:
        self.times: dict[str, list[float]] = {s: [] for s in STAGES}
        self.sizes: dict[str, list[int]] = {s: [] for s in STAGES}

    def reset(self) -> None:
        for stage in STAGES:
            self.times[stage].clear()
            self.sizes[stage].clear()

    def wrap(self, obj, method: str, stage: str, size_of=None) -> None:
        original = getattr(obj, method)

        def timed(*args, **kwargs):
            started = time.perf_counter()
            result = original(*args, **kwargs)
            self.times[stage].append((time.perf_counter() - started) * 1000)
            if size_of is not None:
                self.sizes[stage].append(size_of(args, kwargs))
            return result

        setattr(obj, method, timed)

    def total(self, stage: str) -> float:
        return sum(self.times[stage])


def load_questions(path: Path | None) -> list[dict]:
    if path is None:
        return [{"query": q} for q in SAMPLE_QUERIES]
    items = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [{"query": it["query"], "filters": it.get("filters")} for it in items]


def read_chunks(decisions_path: Path, chunker, limit: int | None) -> list[Chunk]:
    from trafikrag.domain.decision import Decision, Section

    decisions = []
    with decisions_path.open(encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            item = json.loads(line)
            decisions.append(Decision(
                id=item["id"], court=item["court"], esas_no=item["esas_no"], karar_no=item["karar_no"],
                date=item["date"], source_url=item.get("source_url", ""),
                sections=[Section(s["kind"], s["text"]) for s in item["sections"]],
            ))
    if limit:
        decisions = decisions[:limit]
    return [chunk for decision in decisions for chunk in chunker.chunk(decision)]


def synthetic_chunks(count: int = 2000) -> list[Chunk]:
    topics = ["yaralanma", "olum", "hasar", "diger"]
    words = "tazminat kusur maluliyet sigorta bilirkişi rapor araç sürücü yaya iş göremezlik bakıcı".split()
    chunks = []
    for i in range(count):
        text = " ".join(words[(i + j) % len(words)] for j in range(60))
        chunks.append(Chunk(f"c{i}", f"karar_{i // 5}", "olay", text,
                            {"topics": [topics[i % 4]], "court": "Yargıtay 17. Hukuk Dairesi", "date": "2023-01-01"}))
    return chunks


def build_components(args, config: dict) -> tuple[dict, dict[str, float]]:
    """Bileşenleri kurar; her birinin yükleme süresini saniye olarak döner."""
    if args.dry_run:
        config = {
            **config,
            "embedder": {"type": "fake", "dim": 16},
            "vector_store": {"type": "memory"},
            "lexical": {"type": "bm25"},
            "reranker": {"type": "none"},
        }
    elif args.memory:
        config = {**config, "vector_store": {"type": "memory"}, "lexical": {"type": "bm25"}}
    components: dict = {}
    load_seconds: dict[str, float] = {}
    for kind in ADAPTER_PACKAGES:
        if kind not in config or kind in ("chunker", "llm"):
            continue
        started = time.perf_counter()
        components[kind] = build_component(kind, config[kind])
        load_seconds[kind] = time.perf_counter() - started
    components["chunker"] = build_component("chunker", config["chunker"])
    return components, load_seconds


def fill_memory_indexes(args, components: dict) -> float:
    """Bellek içi depolara parçaları yazar; süreyi (sn) döner."""
    if args.dry_run:
        chunks = synthetic_chunks()
    else:
        path = Path(args.decisions)
        if not path.exists():
            sys.exit(f"{path} bulunamadı. Önce veri hattını çalıştırın ya da --decisions ile yol verin.")
        chunks = read_chunks(path, components["chunker"], args.limit)
    started = time.perf_counter()
    embedder = components["embedder"]
    for start in range(0, len(chunks), args.batch_size):
        batch = chunks[start:start + args.batch_size]
        vectors = embedder.embed([c.text for c in batch])
        components["vector_store"].add(batch, vectors)
    components["lexical"].add(chunks)
    elapsed = time.perf_counter() - started
    print(f"{len(chunks)} parça bellek içi indekse yazıldı ({elapsed:.1f} sn, tek seferlik)")
    return elapsed


def run_queries(retriever: Retriever, recorder: Recorder, questions, filters_override, repeat: int) -> dict:
    recorder.reset()
    totals = []
    for _ in range(repeat):
        for item in questions:
            filters = filters_override if filters_override is not None else item.get("filters")
            started = time.perf_counter()
            retriever.retrieve(item["query"], filters)
            totals.append((time.perf_counter() - started) * 1000)
    return {"totals": totals, "stages": {s: list(recorder.times[s]) for s in STAGES},
            "rerank_inputs": list(recorder.sizes["rerank"])}


def pct(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * q))] if ordered else 0.0


def print_report(title: str, result: dict) -> None:
    totals = result["totals"]
    mean_total = statistics.mean(totals) if totals else 0.0
    print(f"\n== {title}  (sorgu sayısı: {len(totals)})")
    print(f"{'aşama':<14}{'ort ms':>10}{'p50':>10}{'p95':>10}{'pay':>8}")
    for stage in STAGES:
        values = result["stages"][stage]
        if not values:
            continue
        mean = statistics.mean(values)
        share = (sum(values) / sum(totals) * 100) if sum(totals) else 0.0
        print(f"{stage:<14}{mean:>10.1f}{pct(values, 0.5):>10.1f}{pct(values, 0.95):>10.1f}{share:>7.0f}%")
    print(f"{'TOPLAM':<14}{mean_total:>10.1f}{pct(totals, 0.5):>10.1f}{pct(totals, 0.95):>10.1f}")
    if result["rerank_inputs"]:
        print(f"reranker'a giren ortalama aday sayısı: {statistics.mean(result['rerank_inputs']):.1f}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, default=Path("configs/experiments/d_rerank.yaml"))
    parser.add_argument("--questions", type=Path, default=None, help="JSONL: {query, filters?}; yoksa örnek sorgular")
    parser.add_argument("--repeat", type=int, default=3, help="her sorgu kaç kez çalıştırılsın")
    parser.add_argument("--warmup", type=int, default=2, help="ölçüme girmeyen ısınma sorgusu sayısı")
    parser.add_argument("--topics", nargs="*", default=[], help="her konu için filtreli çalıştır ve karşılaştır")
    parser.add_argument("--dry-run", action="store_true", help="sahte bileşenler ve sentetik veri")
    parser.add_argument("--memory", action="store_true", help="gerçek model, bellek içi depo (Postgres yok)")
    parser.add_argument("--decisions", default="data/interim/decisions.jsonl")
    parser.add_argument("--limit", type=int, default=None, help="--memory için ilk N karar")
    parser.add_argument("--batch-size", type=int, default=32)
    args = parser.parse_args(argv)

    config = load_config(args.config)
    components, load_seconds = build_components(args, config)
    print("Bileşen yükleme süreleri (sunucu açılışında bir kez):")
    for kind, seconds in load_seconds.items():
        print(f"  {kind:<14}{seconds:>8.1f} sn")

    if args.dry_run or args.memory:
        fill_memory_indexes(args, components)

    retrieval = config.get("retrieval", {})
    retriever = Retriever(
        embedder=components["embedder"],
        vector_store=components["vector_store"],
        lexical=components.get("lexical"),
        reranker=components.get("reranker"),
        mode=retrieval.get("mode", "hybrid") if components.get("lexical") else "vector",
        top_k=retrieval.get("top_k", 30),
        top_n=config.get("reranker", {}).get("top_n"),
        rrf_k=retrieval.get("rrf_k", 60),
    )

    recorder = Recorder()
    recorder.wrap(components["embedder"], "embed", "embed")
    recorder.wrap(components["vector_store"], "search", "vektör_arama")
    if components.get("lexical") is not None:
        recorder.wrap(components["lexical"], "search", "sözcük_arama")
    if components.get("reranker") is not None:
        recorder.wrap(components["reranker"], "rerank", "rerank", size_of=lambda a, k: len(a[1]))

    questions = load_questions(args.questions)
    for item in questions[: args.warmup]:  # model/önbellek ısınması ölçüme girmesin
        retriever.retrieve(item["query"], item.get("filters"))

    print_report("filtresiz", run_queries(retriever, recorder, questions, None, args.repeat))
    for topic in args.topics:
        result = run_queries(retriever, recorder, questions, {"topics": [topic]}, args.repeat)
        print_report(f"filtre: topics={topic}", result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
