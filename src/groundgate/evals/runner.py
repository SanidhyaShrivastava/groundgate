"""Run one evaluation config: (dataset, model, mode, providers, depth, cache) -> per-item JSONL + summary.

Resumable: items already in items.jsonl are skipped, so an interrupted run can be restarted safely."""
from __future__ import annotations

import concurrent.futures as cf
import json
import os
import random
import threading
import time
from dataclasses import asdict, dataclass, field

from groundgate.answer import ANSWER_SYSTEM, GroundedAnswerer, answer_prompt
from groundgate.cache import Cache
from groundgate.contract import Contract
from groundgate.embeddings import TitanEmbedder
from groundgate.evals.datasets import LOADERS, Item
from groundgate.evals.grading import exact_match, f1, is_refusal, judge
from groundgate.evals.llm import BedrockLLM, LLMResult
from groundgate.gateway import Gateway
from groundgate.providers import ScrapeDoGoogleProvider, SearxNGProvider, SerperProvider, WikipediaProvider
from groundgate.telemetry import Telemetry

PROVIDERS = {"wikipedia": WikipediaProvider, "searxng": SearxNGProvider, "scrapedo_google": ScrapeDoGoogleProvider,
             "serper": SerperProvider}
MODELS = {
    "haiku45": "us.anthropic.claude-haiku-4-5-20251001-v1:0",
    "nova-micro": "us.amazon.nova-micro-v1:0",
    "nova-lite": "us.amazon.nova-lite-v1:0",
    "llama33-70b": "us.meta.llama3-3-70b-instruct-v1:0",
    "sonnet46": "us.anthropic.claude-sonnet-4-6",
}
def make_provider(spec: str):
    """'serper' -> SerperProvider(); 'serper@2026-04-21' -> Serper capped to pages dated before that day."""
    name, _, before = spec.partition("@")
    if before:
        if name != "serper":
            raise ValueError(f"date cap is only supported for serper, not {name}")
        return SerperProvider(before=before)
    return PROVIDERS[name]()


@dataclass
class RunConfig:
    name: str
    dataset: str
    model: str
    mode: str = "grounded"                 # "closed" | "grounded" | "adaptive"
    providers: list[str] = field(default_factory=lambda: ["wikipedia"])
    depth: int = 6
    n: int | None = 50
    seed: int = 7
    split: str = "TEST"                    # FreshQA only
    judge_model: str = "sonnet46"
    cache_path: str | None = None          # None -> in-memory (cold every run); a path persists across runs
    semantic: bool = True
    semantic_threshold: float = 0.92
    workers: int = 6
    search_timeout_s: float = 20.0        # retrieval runs sequentially first (polite to rate-limited providers)
    out_dir: str = "results/runs"
    ladder: list[int] = field(default_factory=lambda: [6, 10])   # adaptive mode: escalate on refusal
    exclude_seed: int | None = None        # exclude the questions a previous sample (seed, n) used
    exclude_n: int | None = None
    as_of: str | None = None               # "YYYY-MM-DD": tell the model today's date (time-anchored evaluation)
    premise_form: bool = False             # contract also allows "False premise: <correction>"


class Runner:
    def __init__(self, cfg: RunConfig):
        self.cfg = cfg
        self.dir = os.path.join(cfg.out_dir, cfg.name)
        os.makedirs(self.dir, exist_ok=True)
        self.items_path = os.path.join(self.dir, "items.jsonl")
        self.llm = BedrockLLM(MODELS[cfg.model])
        self.judge_llm = BedrockLLM(MODELS[cfg.judge_model])
        self.telemetry = Telemetry(os.path.join(self.dir, "gateway_events.jsonl"))
        self.gateway = None
        if cfg.mode in ("grounded", "adaptive"):
            cache = Cache(cfg.cache_path) if cfg.cache_path else Cache()
            self.gateway = Gateway([make_provider(p) for p in cfg.providers], cache=cache,
                                   embedder=TitanEmbedder() if cfg.semantic else None, telemetry=self.telemetry,
                                   semantic_threshold=cfg.semantic_threshold, timeout_s=cfg.search_timeout_s)
        self.contract = Contract(premise_form=cfg.premise_form)
        self.system = self.contract.answer_system(
            (f"Today's date is {cfg.as_of}. " + ANSWER_SYSTEM) if cfg.as_of else ANSWER_SYSTEM)
        self._lock = threading.Lock()

    def items(self) -> list[Item]:
        loader = LOADERS[self.cfg.dataset]
        kw = {"split": self.cfg.split} if self.cfg.dataset == "freshqa" else {}
        pool = loader(n=None, **kw)
        if self.cfg.exclude_seed is not None:            # fresh questions: drop a previous sample's ids
            used = {it.id for it in loader(n=self.cfg.exclude_n, seed=self.cfg.exclude_seed, **kw)}
            pool = [it for it in pool if it.id not in used]
        if self.cfg.n is None or self.cfg.n >= len(pool):
            return pool
        return random.Random(self.cfg.seed).sample(pool, self.cfg.n)

    def _done_ids(self) -> set[str]:
        if not os.path.exists(self.items_path):
            return set()
        # completed items only: records that failed (have "error") are retried on resume
        return {r["id"] for r in (json.loads(l) for l in open(self.items_path) if l.strip()) if "error" not in r}

    def retrieve(self, it: Item):
        depth = max(self.cfg.ladder) if self.cfg.mode == "adaptive" else self.cfg.depth
        return self.gateway.search(it.question, depth=depth, providers=self.cfg.providers)

    def run_item(self, it: Item, s=None) -> dict:
        rec = {"id": it.id, "dataset": it.dataset, "question": it.question, "gold": it.answers, "meta": it.meta}
        search = None
        if self.gateway:
            s = s if s is not None else self.retrieve(it)
            search = {"source": s.source, "provider": s.provider, "latency_ms": round(s.latency_ms, 1),
                      "n_results": len(s.results), "cost_usd": s.cost_usd, "similarity": s.cache_similarity,
                      "attempts": s.attempts, "urls": [r.url for r in s.results],
                      "published": [r.published for r in s.results]}
        if self.cfg.mode == "adaptive":
            ga = GroundedAnswerer(self.gateway, self.llm, ladder=tuple(self.cfg.ladder), providers=self.cfg.providers,
                                  system=self.system).answer(it.question, search=s)
            a = LLMResult(ga.answer, sum(x.input_tokens for x in ga.steps), sum(x.output_tokens for x in ga.steps),
                          sum(x.latency_ms for x in ga.steps), self.llm.model_id)
            rec["steps"] = [{"depth": x.depth, "answer": x.answer, "refusal": x.refusal,
                             "tokens": [x.input_tokens, x.output_tokens], "latency_ms": round(x.latency_ms, 1)}
                            for x in ga.steps]
            rec["escalations"] = ga.escalations
        else:
            a = self.llm.complete(answer_prompt(it.question, s.results if s is not None else None),
                                  system=self.system, max_tokens=96)
        verdict, j = judge(self.judge_llm, it.question, it.answers, a.text, it.meta.get("false_premise", False))
        refusal = is_refusal(a.text)
        rec.update({"prediction": a.text, "verdict": verdict, "refusal": refusal,
                    "contract_violation": (not refusal) and self.contract.violates(a.text),
                    "answer_tokens": [a.input_tokens, a.output_tokens], "answer_latency_ms": round(a.latency_ms, 1),
                    "judge_tokens": [j.input_tokens, j.output_tokens], "search": search})
        if it.dataset == "hotpotqa":
            rec["em"], rec["f1"] = exact_match(a.text, it.answers[0]), f1(a.text, it.answers[0])
        return rec

    def run(self) -> str:
        json.dump(asdict(self.cfg), open(os.path.join(self.dir, "config.json"), "w"), indent=1)
        done = self._done_ids()
        todo = [it for it in self.items() if it.id not in done]
        t0 = time.time()
        fetched = {}
        if self.gateway:   # phase 1: retrieval through the gateway (measured), phase 2: parallel LLM work
            # Paced providers (e.g. Wikipedia's per-minute limit) are fetched one at a time so queueing can't eat the
            # deadline; unpaced providers use their declared concurrency (Serper: 4), which is ~4x faster.
            provs = list(self.gateway.providers.values())
            paced = any(getattr(p, "min_interval_s", None) for p in provs)
            width = 1 if paced else max(1, min(self.cfg.workers, *(getattr(p, "max_concurrency", None) or self.cfg.workers
                                                                    for p in provs)))
            with cf.ThreadPoolExecutor(width) as rex:
                for i, (it, s) in enumerate(zip(todo, rex.map(self.retrieve, todo)), 1):
                    fetched[it.id] = s
                    if i % 25 == 0 or i == len(todo):
                        print(f"[{self.cfg.name}] retrieved {i}/{len(todo)} ({time.time() - t0:.0f}s, width {width})",
                              flush=True)
        with cf.ThreadPoolExecutor(self.cfg.workers) as ex, open(self.items_path, "a") as out:
            futs = {ex.submit(self.run_item, it, fetched.get(it.id)): it for it in todo}
            for i, fut in enumerate(cf.as_completed(futs), 1):
                try:
                    rec = fut.result()
                except Exception as e:     # record the failure instead of losing the whole run
                    rec = {"id": futs[fut].id, "error": f"{type(e).__name__}: {e}"[:300]}
                with self._lock:
                    out.write(json.dumps(rec, default=str) + "\n")
                    out.flush()
                if i % 10 == 0 or i == len(todo):
                    print(f"[{self.cfg.name}] {i}/{len(todo)} done ({time.time() - t0:.0f}s)", flush=True)
        if self.gateway:
            self.gateway.close()
        return self.items_path
