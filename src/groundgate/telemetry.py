"""One structured event per gateway request. Kept in memory (for eval runs) and optionally appended to a JSONL file."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any


class Telemetry:
    def __init__(self, path: str | None = None, keep: bool = True):
        self.path = Path(path) if path else None
        self.keep = keep
        self.events: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, resp, **extra: Any) -> dict[str, Any]:
        ev = {"ts": time.time(), "query": resp.query, "nquery": resp.normalized_query, "source": resp.source,
              "provider": resp.provider, "n_results": len(resp.results), "latency_ms": round(resp.latency_ms, 1),
              "cost_usd": resp.cost_usd, "similarity": resp.cache_similarity, "attempts": resp.attempts, **extra}
        with self._lock:
            if self.keep:
                self.events.append(ev)
            if self.path:
                with self.path.open("a") as f:
                    f.write(json.dumps(ev, default=str) + "\n")
        return ev

    def summary(self) -> dict[str, Any]:
        with self._lock:
            evs = list(self.events)
        n = len(evs)
        if not n:
            return {"requests": 0}
        by = {s: sum(e["source"] == s for e in evs) for s in ("exact_cache", "semantic_cache", "provider", "none")}
        lat = sorted(e["latency_ms"] for e in evs)
        return {"requests": n, **{f"{k}_rate": round(v / n, 4) for k, v in by.items()},
                "cache_hit_rate": round((by["exact_cache"] + by["semantic_cache"]) / n, 4),
                "cost_usd": round(sum(e["cost_usd"] for e in evs), 6),
                "p50_ms": lat[n // 2], "p95_ms": lat[min(n - 1, int(n * 0.95))]}
