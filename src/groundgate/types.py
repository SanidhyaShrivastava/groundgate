"""Core data types shared by providers, caches and the gateway."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class SearchResult:
    """One normalised search hit: the shared schema every provider is mapped into."""
    title: str
    url: str
    snippet: str
    provider: str
    rank: int
    published: str | None = None      # the provider's date for the page, as given (e.g. "Oct 6, 2025", "4 hours ago")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "SearchResult":
        return SearchResult(title=d["title"], url=d["url"], snippet=d["snippet"],
                            provider=d["provider"], rank=int(d["rank"]), published=d.get("published"))


@dataclass
class SearchResponse:
    """What the gateway returns for one request, plus how it was served."""
    query: str
    normalized_query: str
    results: list[SearchResult]
    source: str                       # "exact_cache" | "semantic_cache" | "provider" | "none"
    provider: str | None              # provider that produced the results (also for cache hits)
    latency_ms: float
    cost_usd: float                   # search-provider cost incurred by THIS request (0 on cache hits)
    cache_similarity: float | None = None
    attempts: list[dict[str, Any]] = field(default_factory=list)  # per-provider outcome on the miss path

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["results"] = [r.to_dict() for r in self.results]
        return d


class ProviderError(Exception):
    """A provider failed in a way the gateway should treat as 'try the next provider'."""
