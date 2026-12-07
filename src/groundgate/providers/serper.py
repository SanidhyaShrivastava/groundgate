"""Google results via Serper (serper.dev): the provider behind DoorDash's cheapest well-performing DSG config.

The API key is read from a file (default ~/.config/serper/key, mode 600). It is sent only in the X-API-KEY header
to google.serper.dev and is never logged or included in error messages.

Budget-capped: refuses calls beyond GROUNDGATE_SERPER_MAX_CALLS (default 300) so an eval run cannot silently
exhaust free-tier credits. Raise the cap deliberately once you know your credit balance."""
from __future__ import annotations

import json
import os
import threading
from dataclasses import replace
from pathlib import Path

import httpx

from groundgate.providers.base import clean_text
from groundgate.types import ProviderError, SearchResult

ENDPOINT = "https://google.serper.dev/search"


class SerperProvider:
    name = "serper"
    ttl_seconds = 24 * 3600
    max_concurrency = 4

    def __init__(self, key_file: str | None = None, max_calls: int | None = None, cost_per_call_usd: float | None = None,
                 include_answer_box: bool = False, client: httpx.Client | None = None, before: str | None = None):
        self._key_file = Path(key_file or os.environ.get("SERPER_KEY_FILE", "~/.config/serper/key")).expanduser()
        self.max_calls = int(max_calls if max_calls is not None else os.environ.get("GROUNDGATE_SERPER_MAX_CALLS", "300"))
        # Dollar cost per call depends on your plan (free-tier credits = 0). Set it to report $ per 1K queries.
        self.cost_per_call_usd = float(cost_per_call_usd if cost_per_call_usd is not None
                                       else os.environ.get("GROUNDGATE_SERPER_COST_USD", "0"))
        # Off by default: DSG normalises organic results only. Turn on to test answer-box evidence separately.
        self.include_answer_box = include_answer_box
        # before="YYYY-MM-DD": only pages Google dates before that day (custom date range, tbs=cdr). A separate
        # provider name keeps date-capped results apart from normal ones in the cache.
        self.tbs = None
        if before:
            y, m, d = (int(x) for x in before.split("-"))
            self.tbs = f"cdr:1,cd_max:{m}/{d}/{y}"
            self.name = f"serper@{before}"
        self.calls_made = 0
        self._lock = threading.Lock()
        self._client = client or httpx.Client()

    def _key(self) -> str:
        try:
            k = self._key_file.read_text().strip()
        except OSError:
            raise ProviderError("serper: key file not readable") from None
        if not k:
            raise ProviderError("serper: key file is empty")
        return k

    # Persistent ledger across runs/processes, so restarts can't overspend the account's credits.
    LEDGER = Path(os.environ.get("GROUNDGATE_SERPER_LEDGER", "data/serper_ledger.json"))
    TOTAL_CAP = int(os.environ.get("GROUNDGATE_SERPER_TOTAL_CAP", "2000"))
    _ledger_lock = threading.Lock()

    @classmethod
    def ledger_count(cls) -> int:
        try:
            return int(json.loads(cls.LEDGER.read_text())["calls"])
        except (OSError, ValueError, KeyError):
            return 0

    @classmethod
    def _ledger_add(cls) -> int:
        with cls._ledger_lock:
            n = cls.ledger_count() + 1
            if n > cls.TOTAL_CAP:
                raise ProviderError(f"serper: total credit cap reached ({cls.TOTAL_CAP} calls in ledger)")
            cls.LEDGER.parent.mkdir(parents=True, exist_ok=True)
            tmp = cls.LEDGER.with_suffix(".tmp")
            tmp.write_text(json.dumps({"calls": n}))
            tmp.replace(cls.LEDGER)
            return n

    def search(self, query: str, k: int, timeout_s: float) -> list[SearchResult]:
        with self._lock:
            if self.calls_made >= self.max_calls:
                raise ProviderError(f"serper: budget cap reached ({self.max_calls} calls)")
            self.calls_made += 1
        key = self._key()            # fail on a missing key BEFORE spending a ledger slot
        self._ledger_add()
        try:
            body = {"q": query, "num": max(1, min(k, 10))}
            if self.tbs:
                body["tbs"] = self.tbs
            r = self._client.post(ENDPOINT, json=body,
                                  headers={"X-API-KEY": key, "Content-Type": "application/json"},
                                  timeout=timeout_s)
            r.raise_for_status()
            data = r.json()
        except httpx.HTTPStatusError as e:
            raise ProviderError(f"serper: HTTP {e.response.status_code}") from None   # never echo headers/key
        except (httpx.HTTPError, ValueError) as e:
            raise ProviderError(f"serper: {type(e).__name__}") from None
        out = []
        if self.include_answer_box and isinstance(data.get("answerBox"), dict):
            ab = data["answerBox"]
            out.append(SearchResult(clean_text(ab.get("title") or "Answer box", 200), ab.get("link", ""),
                                    clean_text(ab.get("answer") or ab.get("snippet")), self.name, 0))
        for h in data.get("organic", []):
            out.append(SearchResult(clean_text(h.get("title"), 200), h.get("link", ""), clean_text(h.get("snippet")),
                                    self.name, int(h.get("position") or len(out) + 1), h.get("date") or None))
        return [replace(r, rank=i) for i, r in enumerate(out[:k], 1)]
