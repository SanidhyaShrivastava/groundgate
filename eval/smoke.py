"""Live smoke test: Wikipedia + Titan embeddings + cache, through the gateway. Run: .venv/bin/python -I eval/smoke.py"""
from groundgate import Cache, Gateway, Telemetry
from groundgate.embeddings import TitanEmbedder
from groundgate.providers import WikipediaProvider

g = Gateway([WikipediaProvider()], cache=Cache(), embedder=TitanEmbedder(), telemetry=Telemetry(),
            semantic_threshold=0.90)
for q in ["Who founded DoorDash?", "who founded doordash", "Who were the founders of DoorDash?",
          "What is the capital of Australia?"]:
    r = g.search(q, depth=3)
    sim = f" sim={r.cache_similarity:.3f}" if r.cache_similarity else ""
    print(f"{q!r:45} -> {r.source:15} {r.provider:10} {r.latency_ms:7.1f} ms{sim} | top: {r.results[0].title if r.results else '-'}")
print(g.telemetry.summary())
print("embedding calls:", g.embedder.calls, "tokens:", g.embedder.input_tokens)
