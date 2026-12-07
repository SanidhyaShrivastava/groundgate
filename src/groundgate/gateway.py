"""The grounding gateway: normalise -> exact cache -> semantic cache -> provider fallback chain -> normalise -> write
both caches (scoped per provider, with TTL) -> telemetry.

Design choices (and why):
- A hard per-provider deadline runs the call in a worker thread, so one slow provider can't stall the request.
  Timeouts and errors move on to the next provider.
- A per-provider circuit breaker (closed -> open after N consecutive failures -> half-open after a cooldown)
  stops the gateway paying a timeout on every request to a provider that is down.
- Empty results count as a soft failure by default (fallback_on_empty): the next provider is tried, and a short-TTL
  negative cache entry stops the same empty query being paid for again. They don't trip the circuit breaker.
- Caches are scoped per provider. A cache hit reports which provider originally produced it, and costs 0.
"""
from __future__ import annotations

import concurrent.futures as cf
import re
import threading
import time
import unicodedata
from dataclasses import dataclass, field, replace

from groundgate.cache import Cache
from groundgate.embeddings import Embedder
from groundgate.providers.base import Provider
from groundgate.telemetry import Telemetry
from groundgate.types import ProviderError, SearchResponse, SearchResult

_WS = re.compile(r"\s+")
_TRAIL = re.compile(r"[\s\?\.\!,;:]+$")


def normalize_query(q: str) -> str:
    """Canonical form for exact-cache keys: NFKC, lowercase, collapsed whitespace, trailing punctuation dropped."""
    q = unicodedata.normalize("NFKC", q).lower()
    q = _WS.sub(" ", q).strip()
    return _TRAIL.sub("", q)


@dataclass
class _Breaker:
    failures: int = 0
    open_until: float = 0.0
    half_open: bool = False


@dataclass
class CircuitBreakers:
    fail_threshold: int = 3
    cooldown_s: float = 30.0
    clock: callable = time.monotonic
    _state: dict[str, _Breaker] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def allow(self, name: str) -> bool:
        with self._lock:
            b = self._state.setdefault(name, _Breaker())
            if b.open_until and self.clock() < b.open_until:
                return False
            if b.open_until:              # cooldown over -> half-open: let one trial through
                b.open_until, b.half_open = 0.0, True
            return True

    def record(self, name: str, ok: bool) -> None:
        with self._lock:
            b = self._state.setdefault(name, _Breaker())
            if ok:
                b.failures, b.half_open = 0, False
                return
            b.failures += 1
            if b.half_open or b.failures >= self.fail_threshold:
                b.open_until, b.half_open = self.clock() + self.cooldown_s, False

    def is_open(self, name: str) -> bool:
        with self._lock:
            b = self._state.get(name)
            return bool(b and b.open_until and self.clock() < b.open_until)


class Gateway:
    def __init__(self, providers: list[Provider], cache: Cache | None = None, embedder: Embedder | None = None,
                 telemetry: Telemetry | None = None, semantic_threshold: float = 0.92, timeout_s: float = 6.0,
                 breakers: CircuitBreakers | None = None, fallback_on_empty: bool = True,
                 negative_ttl_s: float = 600.0):
        if not providers:
            raise ValueError("at least one provider is required")
        self.providers = {p.name: p for p in providers}
        self.default_chain = [p.name for p in providers]
        self.cache, self.embedder = cache, embedder
        self.telemetry = telemetry or Telemetry()
        self.semantic_threshold, self.timeout_s = semantic_threshold, timeout_s
        self.breakers = breakers or CircuitBreakers()
        self.fallback_on_empty = fallback_on_empty
        self.negative_ttl_s = negative_ttl_s   # how long to remember 'provider X found nothing for this query'
        self._pool = cf.ThreadPoolExecutor(max_workers=16, thread_name_prefix="gg-provider")
        # optional per-provider concurrency caps (provider attribute `max_concurrency`), so a burst of
        # agent requests can't trip a provider's rate limit
        self._slots = {p.name: threading.BoundedSemaphore(p.max_concurrency)
                       for p in providers if getattr(p, "max_concurrency", None)}
        # optional pacing (provider attribute `min_interval_s`): minimum gap between call starts
        self._pace = {p.name: [threading.Lock(), 0.0, float(p.min_interval_s)]
                      for p in providers if getattr(p, "min_interval_s", None)}

    def search(self, query: str, depth: int = 6, providers: list[str] | None = None, use_cache: bool = True,
               use_semantic: bool = True, max_age_s: float | None = None) -> SearchResponse:
        """Ground one query. `providers` overrides the fallback chain for this request (unknown names are errors).
        `max_age_s` rejects cached entries older than that (used by freshness-aware routing)."""
        t0 = time.perf_counter()
        chain = providers or self.default_chain
        unknown = [n for n in chain if n not in self.providers]
        if unknown:
            raise ValueError(f"unknown providers: {unknown}")
        depth = max(1, int(depth))
        nq = normalize_query(query)

        hit, negative = self._cache_lookup(chain, nq, depth, use_cache, use_semantic, max_age_s)
        if hit:
            resp = SearchResponse(query, nq, hit.results, hit.layer, hit.provider,
                                  (time.perf_counter() - t0) * 1000, 0.0, hit.similarity)
            self.telemetry.emit(resp, depth=depth, chain=chain, matched_query=hit.matched_query, cache_age_s=hit.age_s)
            return resp

        attempts, cost = [], 0.0
        for name in chain:
            prov = self.providers[name]
            if name in negative:              # it recently returned nothing for this query: don't pay again
                attempts.append({"provider": name, "outcome": "negative_cached", "ms": 0.0})
                continue
            if not self.breakers.allow(name):
                attempts.append({"provider": name, "outcome": "breaker_open", "ms": 0.0})
                continue
            ts = time.perf_counter()
            try:
                results = self._pool.submit(self._call, prov, query, depth).result(timeout=self.timeout_s)
                outcome = "ok" if results else "empty"
            except cf.TimeoutError:
                results, outcome = [], "timeout"
            except ProviderError as e:
                results, outcome = [], f"error: {e}"
            except Exception as e:  # a buggy adapter must not take the gateway down
                results, outcome = [], f"error: {type(e).__name__}"
            ms = (time.perf_counter() - ts) * 1000
            if outcome in ("ok", "empty"):
                cost += prov.cost_per_call_usd
            # only errors/timeouts count against a provider's health; "no results" means it answered fine
            self.breakers.record(name, outcome in ("ok", "empty"))
            attempts.append({"provider": name, "outcome": outcome, "ms": round(ms, 1)})
            if outcome == "empty" and use_cache and self.cache is not None and self.negative_ttl_s > 0:
                self.cache.put_exact(name, nq, depth, [], min(self.negative_ttl_s, prov.ttl_seconds))
            if results or (outcome == "empty" and not self.fallback_on_empty):
                results = [replace(r, provider=name, rank=i) for i, r in enumerate(results[:depth], 1)]   # keeps all fields
                if results and use_cache and self.cache is not None:
                    self._cache_write(prov, nq, depth, results)
                resp = SearchResponse(query, nq, results, "provider", name, (time.perf_counter() - t0) * 1000,
                                      cost, None, attempts)
                self.telemetry.emit(resp, depth=depth, chain=chain)
                return resp

        resp = SearchResponse(query, nq, [], "none", None, (time.perf_counter() - t0) * 1000, cost, None, attempts)
        self.telemetry.emit(resp, depth=depth, chain=chain)
        return resp

    # ---- internals ----
    def _call(self, prov, query, depth):
        slot = self._slots.get(prov.name)
        if slot is not None and not slot.acquire(timeout=self.timeout_s):
            raise ProviderError(f"{prov.name}: concurrency limit wait exceeded")
        try:
            pace = self._pace.get(prov.name)
            if pace is not None:
                with pace[0]:
                    wait = pace[1] + pace[2] - time.monotonic()
                    if wait > 0:
                        time.sleep(wait)
                    pace[1] = time.monotonic()
            return prov.search(query, depth, self.timeout_s)
        finally:
            if slot is not None:
                slot.release()

    def _cache_lookup(self, chain, nq, depth, use_cache, use_semantic, max_age_s):
        """Returns (positive hit or None, set of providers with a live negative entry for this query)."""
        negative: set[str] = set()
        if not (use_cache and self.cache):
            return None, negative
        for name in chain:
            hit = self.cache.get_exact(name, nq, depth, max_age_s)
            if hit and hit.results:
                return hit, negative
            if hit:
                negative.add(name)
        if use_semantic and self.embedder:
            vec = self.embedder.embed(nq)
            for name in chain:
                if name in negative:
                    continue
                hit = self.cache.get_semantic(name, self.embedder.name, vec, depth, self.semantic_threshold, max_age_s)
                if hit:
                    return hit, negative
        return None, negative

    def _cache_write(self, prov: Provider, nq: str, depth: int, results: list[SearchResult]) -> None:
        self.cache.put_exact(prov.name, nq, depth, results, prov.ttl_seconds)
        if self.embedder:
            self.cache.put_semantic(prov.name, self.embedder.name, nq, self.embedder.embed(nq), depth, results,
                                    prov.ttl_seconds)

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
