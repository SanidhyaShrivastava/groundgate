"""End-to-end MCP check: spawn the server over stdio, list tools, call `search` twice (miss then cache hit).
Run: .venv/bin/python -I eval/mcp_check.py"""
import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    env = {**os.environ, "GROUNDGATE_PROVIDERS": "wikipedia", "GROUNDGATE_EMBEDDER": "hash",
           "GROUNDGATE_CACHE": ":memory:"}
    params = StdioServerParameters(command=sys.executable, args=["-I", "-m", "groundgate.mcp_server"], env=env)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as s:
            await s.initialize()
            tools = await s.list_tools()
            print("tools:", [t.name for t in tools.tools])
            for q in ["Who founded DoorDash?", "who founded doordash"]:
                res = await s.call_tool("search", {"query": q, "depth": 2})
                payload = json.loads(res.content[0].text)
                print(f"{q!r:28} -> {payload['source']:12} {payload['latency_ms']:>8} ms | "
                      f"{[r['title'] for r in payload['results']]}")
            stats = await s.call_tool("gateway_stats", {})
            print("stats:", stats.content[0].text)


asyncio.run(main())
