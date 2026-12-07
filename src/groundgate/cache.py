"""Two cache layers in one SQLite file, both scoped per provider with that provider's TTL.

Exact layer:    key = (provider, normalised query). Serves any request with depth <= the stored depth.
Semantic layer: (provider, query embedding). Serves the nearest stored query if cosine >= threshold.

A stored entry keeps the depth it was fetched at, so a depth-6 entry can answer a depth-2 request (sliced), but a
depth-2 entry cannot answer a depth-6 request (that is a miss: we would be silently returning fewer results)."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import dataclass

import numpy as np

from groundgate.types import SearchResult

SCHEMA = """
CREATE TABLE IF NOT EXISTS exact (
  provider TEXT NOT NULL, nquery TEXT NOT NULL, depth INTEGER NOT NULL,
  results TEXT NOT NULL, created REAL NOT NULL, ttl REAL NOT NULL,
  PRIMARY KEY (provider, nquery));
CREATE TABLE IF NOT EXISTS semantic (
  id INTEGER PRIMARY KEY AUTOINCREMENT, provider TEXT NOT NULL, nquery TEXT NOT NULL,
  embedder TEXT NOT NULL, vec BLOB NOT NULL, depth INTEGER NOT NULL,
  results TEXT NOT NULL, created REAL NOT NULL, ttl REAL NOT NULL);
CREATE INDEX IF NOT EXISTS semantic_scope ON semantic (provider, embedder);
"""


@dataclass
class CacheHit:
    results: list[SearchResult]
    provider: str
    layer: str                  # "exact_cache" | "semantic_cache"
    similarity: float | None    # cosine for semantic hits
    matched_query: str          # the stored query that served this hit
    age_s: float


def _dump(results: list[SearchResult]) -> str:
    return json.dumps([r.to_dict() for r in results])


def _load(s: str, k: int) -> list[SearchResult]:
    return [SearchResult.from_dict(d) for d in json.loads(s)[:k]]


class Cache:
    def __init__(self, path: str = ":memory:", clock=time.time):
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.executescript(SCHEMA)
        self._lock = threading.Lock()
        self._clock = clock

    # ---- exact ----
    def get_exact(self, provider: str, nquery: str, depth: int, max_age_s: float | None = None) -> CacheHit | None:
        now = self._clock()
        with self._lock:
            row = self._db.execute("SELECT depth, results, created, ttl FROM exact WHERE provider=? AND nquery=?",
                                   (provider, nquery)).fetchone()
        if not row:
            return None
        sdepth, results, created, ttl = row
        age = now - created
        negative = results == "[]"          # a remembered "this provider had nothing" (negative cache entry)
        if age > ttl or (max_age_s is not None and age > max_age_s) or (sdepth < depth and not negative):
            return None
        return CacheHit(_load(results, depth), provider, "exact_cache", None, nquery, age)

    def put_exact(self, provider: str, nquery: str, depth: int, results: list[SearchResult], ttl: float) -> None:
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO exact VALUES (?,?,?,?,?,?)",
                             (provider, nquery, depth, _dump(results), self._clock(), ttl))
            self._db.commit()

    # ---- semantic ----
    def get_semantic(self, provider: str, embedder: str, vec: np.ndarray, depth: int, threshold: float,
                     max_age_s: float | None = None) -> CacheHit | None:
        now = self._clock()
        with self._lock:
            rows = self._db.execute(
                "SELECT nquery, vec, depth, results, created, ttl FROM semantic WHERE provider=? AND embedder=?",
                (provider, embedder)).fetchall()
        best, best_sim = None, -1.0
        for nquery, blob, sdepth, results, created, ttl in rows:
            age = now - created
            if age > ttl or (max_age_s is not None and age > max_age_s) or sdepth < depth:
                continue
            sim = float(np.dot(vec, np.frombuffer(blob, dtype=np.float32)))
            if sim > best_sim:
                best, best_sim = (nquery, results, age), sim
        if best is None or best_sim < threshold:
            return None
        nquery, results, age = best
        return CacheHit(_load(results, depth), provider, "semantic_cache", best_sim, nquery, age)

    def put_semantic(self, provider: str, embedder: str, nquery: str, vec: np.ndarray, depth: int,
                     results: list[SearchResult], ttl: float) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO semantic (provider, nquery, embedder, vec, depth, results, created, ttl) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (provider, nquery, embedder, np.asarray(vec, dtype=np.float32).tobytes(), depth,
                 _dump(results), self._clock(), ttl))
            self._db.commit()

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {"exact": self._db.execute("SELECT COUNT(*) FROM exact").fetchone()[0],
                    "semantic": self._db.execute("SELECT COUNT(*) FROM semantic").fetchone()[0]}
