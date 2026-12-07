"""Offline simulation of adaptive-depth routing, replayed from the per-item records of the fixed-depth runs.

Every question was answered at depth 2, 6 and 10 by the same model with the same evidence ordering (depth-k evidence is
the top-k of the same cached depth-10 result list), so a policy like "answer at depth 2; if the model declines, retry at
depth 6, then 10" can be replayed exactly: the answer it would get at each step is the recorded one, and its cost is the
sum of the tokens of every call it would make.

Run: .venv/bin/python -I eval/simulate_routing.py          ->  writes docs/results/adaptive_depth.md
     .venv/bin/python -I eval/simulate_routing.py --live   ->  writes docs/results/adaptive_live.md (seed-11 live runs)
"""
import json
import os

from groundgate.contract import violates
from groundgate.evals.grading import is_refusal
from groundgate.evals.llm import est_cost, load_prices
from groundgate.evals.runner import MODELS

PRICES = load_prices()
DATASETS = {"simpleqa": "sqa", "hotpotqa": "hqa", "freshqa": "fqa"}
MODEL_TAGS = {"haiku45": "haiku", "nova-lite": "novalite"}
DS_LABEL = {"simpleqa": "SimpleQA", "hotpotqa": "HotpotQA", "freshqa": "FreshQA"}
MODEL_LABEL = {"haiku45": "Claude Haiku 4.5", "nova-lite": "Nova Lite"}
DEPTHS = (2, 6, 10)


def load(run):
    last = {}
    for line in open(f"results/runs/{run}/items.jsonl"):
        r = json.loads(line)
        last[r["id"]] = r
    return {k: v for k, v in last.items() if "verdict" in v}


def policy_fixed(by_depth, d):
    return lambda qid: [by_depth[d][qid]]


def policy_escalate(by_depth, ladder):
    """Answer at ladder[0]; on refusal move up the ladder. Returns the list of calls actually made."""
    def run(qid):
        calls = []
        for d in ladder:
            rec = by_depth[d][qid]
            calls.append(rec)
            if not is_refusal(rec["prediction"]):       # re-scored with the current refusal definition
                break
        return calls
    return run


def policy_oracle(by_depth):
    def run(qid):
        calls = []
        for d in DEPTHS:
            calls.append(by_depth[d][qid])
            if by_depth[d][qid]["verdict"] == "CORRECT":
                return [by_depth[d][qid]]          # oracle knows which single call to make
        return [by_depth[DEPTHS[-1]][qid]]
    return run


def evaluate(policy, qids, model_id):
    correct = attempted = calls_total = escalated = 0
    tin = tout = 0
    lat = []
    for q in qids:
        calls = policy(q)
        final = calls[-1]
        correct += final["verdict"] == "CORRECT"
        attempted += final["verdict"] != "NOT_ATTEMPTED"
        calls_total += len(calls)
        escalated += len(calls) > 1
        lat.append(sum(c["answer_latency_ms"] for c in calls))
        tin += sum(c["answer_tokens"][0] for c in calls)
        tout += sum(c["answer_tokens"][1] for c in calls)
    n = len(qids)
    cost = est_cost(model_id, tin, tout, PRICES)
    lat.sort()
    return {"accuracy": correct / n, "attempted": attempted / n, "calls_per_q": calls_total / n,
            "escalated": escalated / n, "lat_p50": lat[n // 2], "lat_p95": lat[min(n - 1, int(0.95 * n))],
            "in_tok_per_q": tin / n, "cost_per_1k": cost / n * 1000 if cost is not None else None}


def main():
    lines = ["# Adaptive depth: offline replay (2026-12-06)", "",
             "> **Superseded by the [live check on fresh questions](adaptive_live.md).** The accuracy gains below were measured",
             "> on the same questions the policies were designed on, and did not replicate on new questions. The token",
             "> savings did. Terms are defined in [METHOD.md](../METHOD.md).", "",
             "Replayed from the fixed-depth runs (n=300 per dataset). The policies:",
             "",
             "- **fixed d=k:** always retrieve k results.",
             "- **adaptive 2→6→10:** answer with 2 results. If the model declines (\"I don't know\"), retry with 6, then 10.",
             "  Every call is counted in the cost.",
             "- **adaptive 6→10:** the same idea, starting at 6.",
             "- **oracle:** the cheapest single depth that answers correctly. It is an upper bound, not a real policy.",
             "",
             "Search cost is the same for every policy: one Serper query per question returns up to 10 results, and",
             "escalation reads deeper results from the same cached response. The trade-off is LLM tokens (cost and",
             "latency) against accuracy.", "",
             "**Takeaways (seed-7 replay; refusals re-scored so that \"I don't know\" + explanation counts as a refusal).**",
             "",
             "- **On these questions, escalating on refusal looked like a free win.** On SimpleQA, adaptive 6→10 scored",
             "  77.7% (Haiku) / 78.0% (Nova Lite) against 77.3% / 77.0% at fixed d=10, with 15–16% fewer input tokens. On",
             "  HotpotQA, Haiku's adaptive 6→10 scored 55.7% against 51.7%.",
             "- **The cost is tail latency.** The median is unchanged, but the p95 roughly doubles.",
             "- **There is headroom.** The oracle reaches 82% on SimpleQA at half the tokens. A refusal can't catch",
             "  confidently wrong answers.",
             "- **The live check doesn't confirm the accuracy gains.** On 150 fresh questions per dataset",
             "  ([adaptive_live.md](adaptive_live.md)), the replay predicts the live decisions near-exactly, but every policy",
             "  lands within a few points of fixed d=10, and no difference is significant. The token savings hold up; the",
             "  accuracy gains above were partly specific to this sample.", ""]
    for ds, pre in DATASETS.items():
        for model, tag in MODEL_TAGS.items():
            try:
                by_depth = {d: load(f"{pre}-serper-d{d}-{tag}") for d in DEPTHS}
            except FileNotFoundError:
                continue
            qids = sorted(set.intersection(*(set(v) for v in by_depth.values())))
            mid = MODELS[model]
            pols = [("fixed d=2", policy_fixed(by_depth, 2)), ("fixed d=6", policy_fixed(by_depth, 6)),
                    ("fixed d=10", policy_fixed(by_depth, 10)), ("adaptive 2→6→10", policy_escalate(by_depth, (2, 6, 10))),
                    ("adaptive 6→10", policy_escalate(by_depth, (6, 10))), ("oracle (upper bound)", policy_oracle(by_depth))]
            res = {name: evaluate(p, qids, mid) for name, p in pols}
            base = res["fixed d=10"]
            lines += [f"## {DS_LABEL[ds]} · {MODEL_LABEL[model]} (n={len(qids)})", "",
                      "| Policy | Accuracy | Escalated | LLM calls / q | Input tokens / q | vs fixed d=10 tokens | LLM latency p50 / p95 ms | Answer $ / 1K (est.) |",
                      "|---|---|---|---|---|---|---|---|"]
            for name, r in res.items():
                rel = r["in_tok_per_q"] / base["in_tok_per_q"] - 1
                cost = "" if r["cost_per_1k"] is None else f"${r['cost_per_1k']:.3f}"
                lines.append(f"| {name} | {100*r['accuracy']:.1f}% | {100*r['escalated']:.0f}% | {r['calls_per_q']:.2f} | "
                             f"{r['in_tok_per_q']:.0f} | {100*rel:+.0f}% | {r['lat_p50']:.0f} / {r['lat_p95']:.0f} | {cost} |")
            lines.append("")
            print(f"{ds:8} {model:9} " + " | ".join(f"{k}: {100*v['accuracy']:.1f}% @{v['in_tok_per_q']:.0f}tok" for k, v in res.items()))
    os.makedirs("docs/results", exist_ok=True)
    open("docs/results/adaptive_depth.md", "w").write("\n".join(lines) + "\n")
    print("\nwrote docs/results/adaptive_depth.md")


def _pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def live_stats(recs, model_id):
    n = len(recs)
    tin = sum(r["answer_tokens"][0] for r in recs.values()); tout = sum(r["answer_tokens"][1] for r in recs.values())
    lat = [r["answer_latency_ms"] for r in recs.values()]
    cost = est_cost(model_id, tin, tout, PRICES)
    return {"accuracy": sum(r["verdict"] == "CORRECT" for r in recs.values()) / n,
            "escalated": sum(r.get("escalations", 0) > 0 for r in recs.values()) / n,
            "calls_per_q": sum(len(r.get("steps", [None])) for r in recs.values()) / n,
            "in_tok_per_q": tin / n, "lat_p50": _pct(lat, 0.5), "lat_p95": _pct(lat, 0.95),
            "violations": sum(violates(r["prediction"]) for r in recs.values()) / n,
            "cost_per_1k": cost / n * 1000 if cost is not None else None}


def paired_delta(a, b, qids, iters=4000, seed=0):
    """Accuracy difference a - b on the same questions, with a paired bootstrap 95% interval."""
    import random
    diff = [(a[q]["verdict"] == "CORRECT") - (b[q]["verdict"] == "CORRECT") for q in qids]
    rng = random.Random(seed)
    bs = sorted(sum(rng.choice(diff) for _ in diff) / len(diff) for _ in range(iters))
    return sum(diff) / len(diff), bs[int(0.025 * iters)], bs[int(0.975 * iters) - 1]


def live_report():
    """Live adaptive runs on fresh questions (seed 11) vs fixed depth, and vs what the offline replay predicts."""
    lines = ["# Adaptive depth: live check on fresh questions (2026-12-06)", "",
             "The [offline replay](adaptive_depth.md) picked its policies on the seed-7 questions, so its numbers could be",
             "flattering. This page runs the policies **live**, as a real feature (`groundgate.answer.GroundedAnswerer`),",
             "on **150 new questions per dataset**. They are sampled with seed 11 from the pool that excludes every",
             "seed-7 question. The model and judge are unchanged (Sonnet 4.6).", "",
             "Each question is searched once at depth 10 (one Serper credit). The adaptive policies answer from the top-k",
             "slice of that same response and move up the ladder only when the model declines.", "",
             "\"Replay\" applies the same policy offline to the fixed-depth runs on these fresh questions. \"Agree\" is the",
             "share of questions where the live run's final answer is word-for-word the one the replay predicts.", "",
             "Δ vs d=10 is the accuracy difference from fixed depth 10 on the same questions, with a paired bootstrap 95%",
             "interval (4,000 resamples). Contract violations are the share of all replies that break the output contract.",
             "Terms are defined in [METHOD.md](../METHOD.md).", ""]
    for ds, pre in (("simpleqa", "sqa11"), ("hotpotqa", "hqa11")):
        for model, tag in MODEL_TAGS.items():
            try:
                fixed = {d: load(f"{pre}-serper-d{d}-{tag}") for d in DEPTHS}
                live = {lad: load(f"{pre}-adapt-{'-'.join(map(str, lad))}-{tag}") for lad in ((6, 10), (2, 6, 10))}
            except FileNotFoundError:
                continue
            qids = sorted(set.intersection(*(set(v) for v in (*fixed.values(), *live.values()))))
            mid = MODELS[model]
            rows = {f"fixed d={d}": live_stats({q: fixed[d][q] for q in qids}, mid) for d in DEPTHS}
            base = rows["fixed d=10"]
            replay = {}
            for lad, recs in live.items():
                label = "adaptive " + "→".join(map(str, lad))
                rows[label] = live_stats({q: recs[q] for q in qids}, mid)
                pol = policy_escalate(fixed, lad)
                replay[label] = evaluate(pol, qids, mid)
                replay[label]["agree"] = sum(recs[q]["prediction"] == pol(q)[-1]["prediction"] for q in qids) / len(qids)
            lines += [f"## {DS_LABEL[ds]} · {MODEL_LABEL[model]} (n={len(qids)} fresh questions)", "",
                      "| Policy | Accuracy | Δ vs d=10 (95% CI) | Escalated | LLM calls / q | Input tokens / q (vs d=10) | "
                      "LLM latency p50 / p95 ms | Contract violations | Answer $ / 1K (est.) | Replay accuracy (agree) |",
                      "|---|---|---|---|---|---|---|---|---|---|"]
            recs_by = {f"fixed d={d}": fixed[d] for d in DEPTHS}
            recs_by.update({"adaptive " + "→".join(map(str, lad)): v for lad, v in live.items()})
            for name, r in rows.items():
                rel = r["in_tok_per_q"] / base["in_tok_per_q"] - 1
                cost = "" if r["cost_per_1k"] is None else f"${r['cost_per_1k']:.3f}"
                rp = replay.get(name)
                rp_s = f"{100*rp['accuracy']:.1f}% ({100*rp['agree']:.0f}%)" if rp else ""
                if name == "fixed d=10":
                    ci = "—"
                else:
                    dlt, lo, hi = paired_delta(recs_by[name], fixed[10], qids)
                    ci = f"{100*dlt:+.1f} [{100*lo:+.1f}, {100*hi:+.1f}]"
                lines.append(f"| {name} | {100*r['accuracy']:.1f}% | {ci} | {100*r['escalated']:.0f}% | {r['calls_per_q']:.2f} | "
                             f"{r['in_tok_per_q']:.0f} ({100*rel:+.0f}%) | {r['lat_p50']:.0f} / {r['lat_p95']:.0f} | "
                             f"{100*r['violations']:.1f}% | {cost} | {rp_s} |")
            lines.append("")
            print(f"{ds:8} {model:9} " + " | ".join(f"{k}: {100*v['accuracy']:.1f}% @{v['in_tok_per_q']:.0f}" for k, v in rows.items()))
    lines += ["## Takeaways", "",
              "- **The replay is near-exact.** The live runs make the decisions the offline replay predicts: identical final",
              "  answers on 100% of questions for Haiku 4.5 and 98–99% for Nova Lite, which is not fully deterministic even at",
              "  temperature 0. For policies whose every step is a logged fixed-depth answer, replay is a cheap, reliable",
              "  way to evaluate them.",
              "- **The seed-7 gains did not replicate on fresh questions.** On these 150 new questions per dataset, every",
              "  adaptive policy is within 5 points of fixed depth 10, and every paired 95% interval includes zero (two end",
              "  exactly at zero, so those losses are borderline). On seed 7,",
              "  adaptive 6→10 looked slightly *better* than depth 10. Here it is 1.3 points worse on SimpleQA, for both",
              "  models.",
              "- **What it reliably buys is tokens.** On SimpleQA, adaptive 6→10 cuts input tokens by 9–12% and 2→6→10 by",
              "  31–34%, for 1–5 points of accuracy. On HotpotQA the models decline more often (escalation in 29–43% of",
              "  questions), so the savings shrink or turn into extra cost.",
              "- **It costs tail latency.** Escalated questions make two or three LLM calls, so p95 LLM latency rises",
              "  1.4–2.4×, while the median barely moves.",
              "- **Verdict:** escalate-on-refusal is a cost dial, not a free accuracy win. Use adaptive 6→10 when tokens matter and",
              "  about 1 point of accuracy is acceptable. A refusal is a weak routing signal: it can't catch confidently wrong",
              "  answers, which is where the oracle's headroom is.", ""]
    open("docs/results/adaptive_live.md", "w").write("\n".join(lines) + "\n")
    print("\nwrote docs/results/adaptive_live.md")


if __name__ == "__main__":
    import sys
    live_report() if "--live" in sys.argv else main()
