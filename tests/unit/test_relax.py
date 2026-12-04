from trafikrag.domain.decision import Chunk, ScoredChunk
from trafikrag.retrieval.embed_cache import CachingEmbedder
from trafikrag.retrieval.relax import RelaxingRetriever, case_type_levels


class _FakeRetriever:
    """Filtreye göre önceden belirlenmiş sonuç döner ve çağrıları kaydeder."""

    def __init__(self, by_topic: dict):
        self.by_topic = by_topic
        self.calls: list = []

    def retrieve(self, query, filters=None, **kwargs):
        self.calls.append((filters, kwargs))
        topics = (filters or {}).get("topics")
        key = topics[0] if topics else None
        return [ScoredChunk(Chunk(f"c{i}", f"d{i}", "olay", "x", {}), 1.0) for i in range(self.by_topic.get(key, 0))]


def test_case_type_levels_known_unknown_and_base_filters():
    assert case_type_levels("yaralanma") == [{"topics": ["yaralanma"]}, None]
    assert case_type_levels(None) == [None]
    assert case_type_levels("uydurma") == [None]
    base = {"exclude_decision_ids": ["x"]}
    assert case_type_levels("olum", base) == [{"exclude_decision_ids": ["x"], "topics": ["olum"]}, base]
    assert base == {"exclude_decision_ids": ["x"]}  # girdi değiştirilmez


def test_stops_at_narrow_level_when_enough_decisions():
    fake = _FakeRetriever({"yaralanma": 6, None: 30})
    result = RelaxingRetriever(fake, min_decisions=5).retrieve("q", case_type_levels("yaralanma"))
    assert (result.level, result.relaxed, result.decisions) == (0, False, 6)
    assert len(fake.calls) == 1  # gereksiz ikinci arama yapılmadı


def test_relaxes_when_narrow_level_too_small():
    fake = _FakeRetriever({"yaralanma": 2, None: 30})
    result = RelaxingRetriever(fake, min_decisions=5).retrieve("q", case_type_levels("yaralanma"))
    assert (result.level, result.relaxed, result.filters) == (1, True, None)
    assert len(fake.calls) == 2


def test_returns_widest_best_when_no_level_reaches_minimum():
    fake = _FakeRetriever({"yaralanma": 2, None: 3})
    result = RelaxingRetriever(fake, min_decisions=5).retrieve("q", case_type_levels("yaralanma"))
    assert result.decisions == 3 and result.level == 1


def test_passes_extra_kwargs_and_defaults_to_unfiltered():
    fake = _FakeRetriever({None: 7})
    result = RelaxingRetriever(fake, min_decisions=5).retrieve("q", case_type="yaralanma")
    assert result.filters is None and result.level == 0
    assert fake.calls == [(None, {"case_type": "yaralanma"})]


def test_caching_embedder_embeds_each_text_once_and_keeps_order():
    class Counting:
        def __init__(self):
            self.batches = []

        def embed(self, texts):
            self.batches.append(list(texts))
            return [[float(len(t))] for t in texts]

    inner = Counting()
    cache = CachingEmbedder(inner, maxsize=2)
    assert cache.embed(["aa", "b", "aa"]) == [[2.0], [1.0], [2.0]]
    assert inner.batches == [["aa", "b"]]  # tekrar eden metin bir kez, tek toplu çağrı
    assert cache.embed(["b"]) == [[1.0]]
    assert len(inner.batches) == 1 and cache.hits == 1
    cache.embed(["ccc"])  # maxsize=2: en eski silinir
    cache.embed(["aa"])
    assert inner.batches[-1] == ["aa"]


def test_caching_embedder_returns_copies():
    cache = CachingEmbedder(type("E", (), {"embed": lambda self, t: [[1.0] for _ in t]})())
    first = cache.embed(["a"])[0]
    first.append(99.0)
    assert cache.embed(["a"])[0] == [1.0]
