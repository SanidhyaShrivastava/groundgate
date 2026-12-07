"""Aggregate run directories into one comparison table (markdown + CSV). Costs are estimates (see llm.py)."""
from __future__ import annotations

import csv
import glob
import json
import os
import statistics

from groundgate.contract import Contract
from groundgate.evals.grading import compliant_refusal, is_refusal
from groundgate.evals.llm import est_cost, load_prices
from groundgate.evals.runner import MODELS


def _pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * q))] if xs else None


def summarize(run_dir: str, prices: dict | None = None) -> dict:
    cfg = json.load(open(os.path.join(run_dir, "config.json")))
    recs = [json.loads(l) for l in open(os.path.join(run_dir, "items.jsonl")) if l.strip()]
    # a retried item appears twice (error, then success): keep the last record per id
    last = {}
    for r in recs:
        last[r["id"]] = r
    recs = list(last.values())
    ok = [r for r in recs if "verdict" in r]
    n = len(ok)
    if not n:
        return {"run": cfg["name"], "n": 0, "errors": len(recs)}
    c = sum(r["verdict"] == "CORRECT" for r in ok)
    inc = sum(r["verdict"] == "INCORRECT" for r in ok)
    na = n - c - inc
    prices = prices if prices is not None else load_prices()
    a_in = sum(r["answer_tokens"][0] for r in ok); a_out = sum(r["answer_tokens"][1] for r in ok)
    j_in = sum(r["judge_tokens"][0] for r in ok); j_out = sum(r["judge_tokens"][1] for r in ok)
    ans_cost = est_cost(MODELS[cfg["model"]], a_in, a_out, prices)
    # re-scored from the saved predictions with the current definitions (not the flags stored at run time)
    contract = Contract(premise_form=cfg.get("premise_form", False))
    refusals = [r["prediction"] for r in ok if is_refusal(r["prediction"])]
    answers = [r["prediction"] for r in ok if not is_refusal(r["prediction"])]
    searches = [r["search"] for r in ok if r.get("search")]
    s_lat = [s["latency_ms"] for s in searches]
    hits = sum(s["source"] in ("exact_cache", "semantic_cache") for s in searches)
    out = {
        "run": cfg["name"], "dataset": cfg["dataset"], "model": cfg["model"], "mode": cfg["mode"],
        "providers": "+".join(cfg["providers"]) if cfg["mode"] in ("grounded", "adaptive") else "-",
        "depth": (cfg["depth"] if cfg["mode"] == "grounded" else
                  "→".join(map(str, cfg.get("ladder", []))) if cfg["mode"] == "adaptive" else 0),
        "n": n, "errors": len(recs) - n,
        "escalation_rate": (round(sum(r.get("escalations", 0) > 0 for r in ok) / n, 4)
                            if cfg["mode"] == "adaptive" else None),
        "accuracy": round(c / n, 4), "attempted_acc": round(c / (c + inc), 4) if c + inc else None,
        "not_attempted": round(na / n, 4),
        "refusal_rate": round(len(refusals) / n, 4),
        # answer-only contract, measured on attempted (non-refusal) answers, like DoorDash's HotpotQA metric
        "contract_violation": round(sum(contract.violates(p) for p in answers) / max(1, len(answers)), 4),
        # refusals that are not exactly "I don't know" (e.g. "I don't know" + an explanation)
        "refusal_format_violation": round(sum(not compliant_refusal(p) for p in refusals) / max(1, len(refusals)), 4),
        # share of ALL replies that break the output contract in either way
        "any_contract_violation": round((sum(contract.violates(p) for p in answers) +
                                         sum(not compliant_refusal(p) for p in refusals)) / n, 4),
        "answer_in_tok_mean": round(a_in / n, 1), "answer_out_tok_mean": round(a_out / n, 1),
        "answer_cost_per_1k_usd": round(ans_cost / n * 1000, 4) if ans_cost is not None else None,
        "search_cost_per_1k_usd": round(sum(s["cost_usd"] for s in searches) / n * 1000, 4) if searches else 0.0,
        "search_p50_ms": _pct(s_lat, 0.5), "search_p95_ms": _pct(s_lat, 0.95),
        "cache_hit_rate": round(hits / len(searches), 4) if searches else None,
        "empty_evidence_rate": round(sum(s["n_results"] == 0 for s in searches) / len(searches), 4) if searches else None,
        "answer_latency_p50_ms": statistics.median(r["answer_latency_ms"] for r in ok),
        "judge_tokens_total": [j_in, j_out],
    }
    if cfg["dataset"] == "hotpotqa":
        out["em"] = round(sum(r.get("em", 0) for r in ok) / n, 4)
        out["f1"] = round(sum(r.get("f1", 0) for r in ok) / n, 4)
    return out


def report(run_glob: str = "results/runs/*", out_md: str = "results/summary.md", out_csv: str = "results/summary.csv"):
    rows = [summarize(d) for d in sorted(glob.glob(run_glob)) if os.path.exists(os.path.join(d, "items.jsonl"))]
    rows = [r for r in rows if r.get("n")]
    if not rows:
        print("no runs")
        return []
    cols = ["run", "dataset", "model", "providers", "depth", "n", "accuracy", "attempted_acc", "not_attempted",
            "refusal_rate", "contract_violation", "refusal_format_violation", "any_contract_violation", "answer_in_tok_mean", "answer_cost_per_1k_usd", "search_cost_per_1k_usd",
            "search_p50_ms", "search_p95_ms", "cache_hit_rate", "empty_evidence_rate", "em", "f1", "errors"]
    os.makedirs(os.path.dirname(out_md), exist_ok=True)
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader(); w.writerows(rows)
    with open(out_md, "w") as f:
        f.write("| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n")
        for r in rows:
            f.write("| " + " | ".join("" if r.get(c) is None else str(r.get(c)) for c in cols) + " |\n")
    return rows
