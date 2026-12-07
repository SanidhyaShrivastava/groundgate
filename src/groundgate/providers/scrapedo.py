"""Google results via the scrape.do Google Search plugin (paid credits). Budget-capped: refuses calls past
GROUNDGATE_SCRAPEDO_MAX_CALLS so an eval run can't silently burn the account's quota.

The token is read from a file (default ~/.config/scrapedo/token) and is never logged or included in errors."""
from __future__ import annotations

import os
from pathlib import Path

import httpx

from groundgate.providers.base import clean_text
from groundgate.types import ProviderError, SearchResult

ENDPOINT = "https://api.scrape.do/plugin/google/search"


class ScrapeDoGoogleProvider:
    name = "scrapedo_google"
    ttl_seconds = 24 * 3600

    def __init__(self, token_file: str | None = None, max_calls: int | None = None,
                 cost_per_call_usd: float | None = None, client: httpx.Client | None = None):
        self._token_file = Path(token_file or os.environ.get("SCRAPEDO_TOKEN_FILE", "~/.config/scrapedo/token")).expanduser()
        self.max_calls = int(max_calls if max_calls is not None else os.environ.get("GROUNDGATE_SCRAPEDO_MAX_CALLS", "50"))
        # 10 credits per search; set the dollar value of a call for your plan (0 = free-tier credits).
        self.cost_per_call_usd = float(cost_per_call_usd if cost_per_call_usd is not None
                                       else os.environ.get("GROUNDGATE_SCRAPEDO_COST_USD", "0"))
        self.calls_made = 0
        self._client = client or httpx.Client()

    def search(self, query: str, k: int, timeout_s: float) -> list[SearchResult]:
        if self.calls_made >= self.max_calls:
            raise ProviderError(f"scrapedo_google: budget cap reached ({self.max_calls} calls)")
        try:
            token = self._token_file.read_text().strip()
        except OSError as e:
            raise ProviderError("scrapedo_google: token file not readable") from e
        self.calls_made += 1
        try:
            r = self._client.get(ENDPOINT, params={"token": token, "q": query, "gl": "us", "hl": "en"}, timeout=timeout_s)
            r.raise_for_status()
            hits = r.json().get("organic_results", [])
        except httpx.HTTPStatusError as e:
            raise ProviderError(f"scrapedo_google: HTTP {e.response.status_code}") from None  # no URL (has token)
        except (httpx.HTTPError, ValueError) as e:
            raise ProviderError(f"scrapedo_google: {type(e).__name__}") from None
        return [SearchResult(title=clean_text(h.get("title"), 200), url=h.get("link", ""),
                             snippet=clean_text(h.get("snippet")), provider=self.name, rank=i)
                for i, h in enumerate(hits[:k], 1)]
