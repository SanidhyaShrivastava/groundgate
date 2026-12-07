"""Self-hosted SearxNG meta-search (Docker). Free general web search; needs `formats: [html, json]` in settings.yml."""
from __future__ import annotations

import os

import httpx

from groundgate.providers.base import clean_text
from groundgate.types import ProviderError, SearchResult


class SearxNGProvider:
    name = "searxng"
    cost_per_call_usd = 0.0
    ttl_seconds = 24 * 3600
    max_concurrency = 4

    def __init__(self, base_url: str | None = None, client: httpx.Client | None = None):
        self.base_url = (base_url or os.environ.get("SEARXNG_URL", "http://localhost:8888")).rstrip("/")
        self._client = client or httpx.Client()

    def search(self, query: str, k: int, timeout_s: float) -> list[SearchResult]:
        try:
            r = self._client.get(f"{self.base_url}/search", params={"q": query, "format": "json"}, timeout=timeout_s)
            r.raise_for_status()
            hits = r.json().get("results", [])
        except (httpx.HTTPError, ValueError) as e:
            raise ProviderError(f"searxng: {type(e).__name__}: {e}") from e
        return [SearchResult(title=clean_text(h.get("title"), 200), url=h.get("url", ""),
                             snippet=clean_text(h.get("content")), provider=self.name, rank=i)
                for i, h in enumerate(hits[:k], 1)]
