"""Provider interface. Adding a search backend means writing one small adapter that maps into SearchResult."""
from __future__ import annotations

import html
import re
from typing import Protocol, runtime_checkable

from groundgate.types import SearchResult


@runtime_checkable
class Provider(Protocol):
    name: str
    cost_per_call_usd: float   # estimated cost of one call (0 for free/self-hosted)
    ttl_seconds: int           # how long this provider's results stay valid in the caches

    def search(self, query: str, k: int, timeout_s: float) -> list[SearchResult]:
        """Return up to k normalised results. Raise ProviderError on failure or timeout."""
        ...


_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")


def clean_text(s: str | None, limit: int = 600) -> str:
    """Strip HTML tags/entities and collapse whitespace. Provider text is untrusted data: we only ever treat it
    as content to show the model, never as instructions to the gateway."""
    s = html.unescape(_TAG.sub(" ", s or ""))
    s = _WS.sub(" ", s).strip()
    return s[:limit]
