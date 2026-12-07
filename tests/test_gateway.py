"""Offline tests for the gateway: no network, fake providers, fake clocks."""
import time

import pytest

from groundgate import Cache, CircuitBreakers, Gateway, ProviderError, SearchResult, normalize_query
from groundgate.embeddings import HashEmbedder


class FakeProvider:
    def __init__(self, name, n=10, fail=None, delay=0.0, empty=False, cost=0.001, ttl=3600):
        self.name, self.cost_per_call_usd, self.ttl_seconds = name, cost, ttl
        self.n, self.fail, self.delay, self.empty = n, fail, delay, empty
        self.calls = 0

    def search(self, query, k, timeout_s):
        self.calls += 1
        if self.delay:
            time.sleep(self.delay)
        if self.fail:
            raise ProviderError(self.fail)
        if self.empty:
            return []
        return [SearchResult(f"{query} #{i}", f"https://ex/{i}", f"snippet {i}", self.name, i)
                for i in range(1, min(k, self.n) + 1)]


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def gw(*providers, **kw):
    kw.setdefault("cache", Cache())
    return Gateway(list(providers), **kw)


def test_normalize_query():
    assert normalize_query("  Who FOUNDED   DoorDash?? ") == "who founded doordash"
    assert normalize_query("café latte!") == "café latte"


def test_provider_then_exact_hit_is_free():
    p = FakeProvider("a")
    g = gw(p)
    r1 = g.search("Who founded DoorDash?", depth=3)
    r2 = g.search("who founded doordash", depth=3)
    assert (r1.source, r1.cost_usd, len(r1.results)) == ("provider", 0.001, 3)
    assert (r2.source, r2.provider, r2.cost_usd) == ("exact_cache", "a", 0.0)
    assert p.calls == 1


def test_semantic_hit_and_miss():
    p = FakeProvider("a")
    g = gw(p, embedder=HashEmbedder(), semantic_threshold=0.9)
    g.search("who founded doordash", depth=2)
    same_words = g.search("doordash who founded", depth=2)          # different string, same bag of words
    different = g.search("capital of france", depth=2)
    assert same_words.source == "semantic_cache" and same_words.cache_similarity >= 0.9
    assert different.source == "provider"
    assert p.calls == 2


def test_depth_rules():
    p = FakeProvider("a")
    g = gw(p)
    g.search("q", depth=2)
    deeper = g.search("q", depth=6)          # stored depth 2 cannot serve depth 6
    shallower = g.search("q", depth=3)       # now stored depth 6 can serve depth 3
    assert deeper.source == "provider" and len(deeper.results) == 6
    assert shallower.source == "exact_cache" and len(shallower.results) == 3
    assert p.calls == 2


def test_fallback_on_error_records_attempts():
    bad, good = FakeProvider("bad", fail="boom"), FakeProvider("good")
    r = gw(bad, good).search("q")
    assert r.provider == "good" and r.source == "provider"
    assert [a["provider"] for a in r.attempts] == ["bad", "good"]
    assert r.attempts[0]["outcome"].startswith("error")
    assert r.cost_usd == pytest.approx(0.001)  # failed call not billed


def test_timeout_moves_on_quickly():
    slow, fast = FakeProvider("slow", delay=1.0), FakeProvider("fast")
    t0 = time.perf_counter()
    r = gw(slow, fast, timeout_s=0.1).search("q")
    assert r.provider == "fast" and r.attempts[0]["outcome"] == "timeout"
    assert time.perf_counter() - t0 < 0.8


def test_empty_results_fall_back_and_are_negative_cached():
    empty, good = FakeProvider("empty", empty=True), FakeProvider("good")
    g = gw(empty, good)
    r = g.search("q")
    assert r.provider == "good" and r.attempts[0]["outcome"] == "empty"
    neg = g.cache.get_exact("empty", "q", 1)
    assert neg is not None and neg.results == []          # remembered as 'nothing here'


def test_negative_cache_skips_provider_and_expires():
    clock = Clock()
    empty = FakeProvider("empty", empty=True)
    g = gw(empty, cache=Cache(clock=clock), negative_ttl_s=60)
    assert g.search("q").source == "none" and empty.calls == 1
    r = g.search("q")                                     # within TTL: not called again, no cost
    assert empty.calls == 1 and r.attempts[0]["outcome"] == "negative_cached" and r.cost_usd == 0
    clock.t += 61
    g.search("q")
    assert empty.calls == 2                               # expired: tried again


def test_all_fail_returns_none_source():
    r = gw(FakeProvider("x", fail="down"), FakeProvider("y", fail="down")).search("q")
    assert r.source == "none" and r.results == [] and r.provider is None


def test_circuit_breaker_opens_then_half_opens():
    clock = Clock()
    bad, good = FakeProvider("bad", fail="down"), FakeProvider("good")
    g = gw(bad, good, cache=None, breakers=CircuitBreakers(fail_threshold=3, cooldown_s=30, clock=clock))
    for _ in range(3):
        g.search("q")
    assert bad.calls == 3 and g.breakers.is_open("bad")
    r = g.search("q")
    assert bad.calls == 3 and r.attempts[0]["outcome"] == "breaker_open"
    clock.t += 31                          # cooldown over: one half-open trial goes through
    g.search("q")
    assert bad.calls == 4 and g.breakers.is_open("bad")   # trial failed -> open again


def test_ttl_and_max_age():
    clock = Clock()
    p = FakeProvider("a", ttl=100)
    g = gw(p, cache=Cache(clock=clock))
    g.search("q")
    clock.t += 50
    assert g.search("q").source == "exact_cache"
    assert g.search("q", max_age_s=10).source == "provider"      # freshness override ignores 50s-old entry
    clock.t += 200
    assert g.search("q").source == "provider"                    # TTL expired
    assert p.calls == 3


def test_cache_scoped_per_provider_and_chain_override():
    a, b = FakeProvider("a"), FakeProvider("b")
    g = gw(a, b)
    g.search("q")                                      # served by a, cached under a
    r = g.search("q", providers=["b"])                 # b-only chain must not see a's cache
    assert r.source == "provider" and r.provider == "b"
    with pytest.raises(ValueError):
        g.search("q", providers=["nope"])


def test_per_provider_concurrency_cap():
    import concurrent.futures as cf
    import threading

    class Capped(FakeProvider):
        max_concurrency = 2

        def __init__(self):
            super().__init__("capped", delay=0.05)
            self.active = self.peak = 0
            self._lk = threading.Lock()

        def search(self, query, k, timeout_s):
            with self._lk:
                self.active += 1
                self.peak = max(self.peak, self.active)
            try:
                return super().search(query, k, timeout_s)
            finally:
                with self._lk:
                    self.active -= 1

    p = Capped()
    g = gw(p, cache=None, timeout_s=5)
    with cf.ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda i: g.search(f"q{i}"), range(12)))
    assert p.calls == 12 and p.peak <= 2


def test_empty_results_do_not_trip_breaker():
    empty, good = FakeProvider("empty", empty=True), FakeProvider("good")
    g = gw(empty, good, cache=None, breakers=CircuitBreakers(fail_threshold=2))
    for _ in range(5):
        g.search("q")
    assert empty.calls == 5 and not g.breakers.is_open("empty")


def test_pacing_spaces_calls():
    class Paced(FakeProvider):
        min_interval_s = 0.05
    p = Paced("paced")
    g = gw(p, cache=None)
    t0 = time.perf_counter()
    for i in range(4):
        g.search(f"q{i}")
    assert time.perf_counter() - t0 >= 0.14


def test_serper_budget_cap_and_missing_key(tmp_path, monkeypatch):
    from groundgate.providers import SerperProvider
    monkeypatch.setattr(SerperProvider, "LEDGER", tmp_path / "ledger.json")   # never touch the real ledger
    p = SerperProvider(key_file=str(tmp_path / "missing"), max_calls=1)
    with pytest.raises(ProviderError, match="key file not readable"):
        p.search("q", 3, 1)
    with pytest.raises(ProviderError, match="budget cap"):
        p.search("q", 3, 1)            # the failed call still counted toward the cap


def test_serper_ledger_total_cap(tmp_path, monkeypatch):
    from groundgate.providers import SerperProvider
    monkeypatch.setattr(SerperProvider, "LEDGER", tmp_path / "ledger.json")
    monkeypatch.setattr(SerperProvider, "TOTAL_CAP", 2)
    SerperProvider._ledger_add(); SerperProvider._ledger_add()
    with pytest.raises(ProviderError, match="total credit cap"):
        SerperProvider._ledger_add()
    assert SerperProvider.ledger_count() == 2


def test_serper_date_cap_sends_tbs_and_uses_its_own_cache_name(tmp_path, monkeypatch):
    import httpx
    from groundgate.providers.serper import SerperProvider
    monkeypatch.setattr(SerperProvider, "LEDGER", tmp_path / "ledger.json")
    key = tmp_path / "key"; key.write_text("test-key")
    seen = {}

    def handler(request):
        import json as _j
        seen.update(_j.loads(request.content))
        return httpx.Response(200, json={"organic": [{"title": "t", "link": "https://e.x", "snippet": "s"}]})

    p = SerperProvider(key_file=str(key), client=httpx.Client(transport=httpx.MockTransport(handler)), before="2026-04-21")
    assert p.name == "serper@2026-04-21" and SerperProvider(key_file=str(key)).name == "serper"
    assert p.search("q", 5, 5.0)[0].url == "https://e.x" and seen["tbs"] == "cdr:1,cd_max:4/21/2026"


def test_gateway_and_cache_keep_page_dates():
    from groundgate.cache import Cache
    from groundgate.gateway import Gateway
    from groundgate.types import SearchResult

    class Dated:
        name, cost_per_call_usd, ttl_seconds = "dated", 0.0, 3600

        def search(self, query, k, timeout_s):
            return [SearchResult("t", "https://e.x", "s", "dated", 1, "Oct 6, 2025")]

    gw = Gateway([Dated()], cache=Cache())
    assert gw.search("q", depth=3).results[0].published == "Oct 6, 2025"
    hit = gw.search("q", depth=3)
    assert hit.source == "exact_cache" and hit.results[0].published == "Oct 6, 2025"
