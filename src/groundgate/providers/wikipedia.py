"""Wikipedia / MediaWiki full-text search. Free, no API key. Good fit for SimpleQA and HotpotQA (Wikipedia-based)."""
from __future__ import annotations

import os
import re
import time
from urllib.parse import quote

import httpx

from groundgate.providers.base import clean_text
from groundgate.types import ProviderError, SearchResult

API = "https://en.wikipedia.org/w/api.php"
# Wikimedia API rate limits (https://www.mediawiki.org/wiki/Wikimedia_APIs/Rate_limits, read 2026-12-06):
#   clients identified only by IP: 10 req/min;  clients with a policy-compliant User-Agent (tool name/version plus
#   contact info: an email or full URL): 200 req/min. The default UA has no contact details (privacy), so we pace
#   at 10/min. Set GROUNDGATE_USER_AGENT to a compliant UA, e.g. "groundgate/0.1 (https://github.com/you/groundgate)",
#   to be allowed (and paced at) the higher limit.
DEFAULT_UA = "groundgate/0.1 (open-source search-grounding research tool)"


class WikipediaProvider:
    name = "wikipedia"
    cost_per_call_usd = 0.0
    ttl_seconds = 7 * 24 * 3600   # encyclopedic content changes slowly
    max_concurrency = 1

    def __init__(self, client: httpx.Client | None = None, user_agent: str | None = None):
        ua = user_agent or os.environ.get("GROUNDGATE_USER_AGENT") or DEFAULT_UA
        self.compliant_ua = bool(re.search(r"https?://|@", ua))
        # stay safely under the applicable per-minute limit (10/min anonymous, 200/min compliant)
        self.min_interval_s = 0.35 if self.compliant_ua else 6.5
        self._client = client or httpx.Client(headers={"User-Agent": ua})

    def search(self, query: str, k: int, timeout_s: float) -> list[SearchResult]:
        params = {"action": "query", "list": "search", "srsearch": query, "srlimit": max(1, min(k, 50)),
                  "srprop": "snippet", "format": "json", "formatversion": "2"}
        deadline = time.monotonic() + timeout_s
        for attempt in range(3):
            try:
                r = self._client.get(API, params=params, timeout=max(0.5, deadline - time.monotonic()))
                if r.status_code == 429 and attempt < 2:           # back off as asked, within our deadline
                    wait = min(float(r.headers.get("Retry-After", "1") or 1), 2.0) * (attempt + 1)
                    if time.monotonic() + wait < deadline:
                        time.sleep(wait)
                        continue
                r.raise_for_status()
                hits = r.json().get("query", {}).get("search", [])
                break
            except (httpx.HTTPError, ValueError) as e:
                raise ProviderError(f"wikipedia: {type(e).__name__}: {e}") from e
        out = []
        for i, h in enumerate(hits[:k], 1):
            title = h.get("title", "")
            out.append(SearchResult(
                title=title,
                url="https://en.wikipedia.org/wiki/" + quote(title.replace(" ", "_")),
                snippet=clean_text(h.get("snippet")),
                provider=self.name,
                rank=i,
            ))
        return out
