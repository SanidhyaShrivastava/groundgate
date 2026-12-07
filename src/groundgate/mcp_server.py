"""MCP server exposing the gateway as one tool, so any MCP-capable agent can ground through it.

Config (env):
  GROUNDGATE_PROVIDERS   comma list in fallback order, e.g. "wikipedia,searxng,scrapedo_google" (default "wikipedia")
  GROUNDGATE_CACHE       SQLite path (default data/cache.sqlite)
  GROUNDGATE_EMBEDDER    "titan" (Bedrock Titan v2) | "hash" (offline) | "none" (default "titan")
  GROUNDGATE_TELEMETRY   JSONL path for request events (optional)
Run:  python -m groundgate.mcp_server            (stdio transport)
"""
from __future__ import annotations

import os

from mcp.server.mcpserver import MCPServer   # mcp 2.x (FastMCP was renamed)

from groundgate.cache import Cache
from groundgate.embeddings import HashEmbedder, TitanEmbedder
from groundgate.gateway import Gateway
from groundgate.providers import ScrapeDoGoogleProvider, SearxNGProvider, SerperProvider, WikipediaProvider
from groundgate.telemetry import Telemetry

PROVIDERS = {"wikipedia": WikipediaProvider, "searxng": SearxNGProvider, "scrapedo_google": ScrapeDoGoogleProvider,
             "serper": SerperProvider}


def build_gateway() -> Gateway:
    names = [n.strip() for n in os.environ.get("GROUNDGATE_PROVIDERS", "wikipedia").split(",") if n.strip()]
    emb = os.environ.get("GROUNDGATE_EMBEDDER", "titan")
    embedder = TitanEmbedder() if emb == "titan" else HashEmbedder() if emb == "hash" else None
    cache_path = os.environ.get("GROUNDGATE_CACHE", "data/cache.sqlite")
    if cache_path != ":memory:":
        os.makedirs(os.path.dirname(cache_path) or ".", exist_ok=True)
    return Gateway([PROVIDERS[n]() for n in names], cache=Cache(cache_path), embedder=embedder,
                   telemetry=Telemetry(os.environ.get("GROUNDGATE_TELEMETRY")))


mcp = MCPServer("groundgate", instructions="Search grounding gateway: call `search` for evidence before answering factual questions.")
_gateway: Gateway | None = None


def gateway() -> Gateway:
    global _gateway
    if _gateway is None:
        _gateway = build_gateway()
    return _gateway


@mcp.tool()
def search(query: str, depth: int = 6, providers: list[str] | None = None, max_age_s: float | None = None) -> dict:
    """Search the web or reference sources and return normalised evidence for grounding an answer.

    Args:
        query: what to look up, phrased as a search query.
        depth: number of results to return (2-10; more helps single-fact lookups, up to about 6).
        providers: optional provider order for this call; defaults to the server's fallback chain.
        max_age_s: optional freshness bound in seconds; cached evidence older than this is ignored.
    Returns: {"results": [{"title","url","snippet","provider","rank"}], "source", "provider", "latency_ms", "cost_usd"}
    """
    r = gateway().search(query, depth=max(1, min(int(depth), 10)), providers=providers, max_age_s=max_age_s)
    return {"results": [x.to_dict() for x in r.results], "source": r.source, "provider": r.provider,
            "latency_ms": round(r.latency_ms, 1), "cost_usd": r.cost_usd}


@mcp.tool()
def gateway_stats() -> dict:
    """Request counts, cache hit rate, cost and latency percentiles since the server started."""
    return {**gateway().telemetry.summary(), "cache_rows": gateway().cache.stats()}


if __name__ == "__main__":
    mcp.run("stdio")
