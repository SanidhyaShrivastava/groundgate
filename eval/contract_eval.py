"""Offline evaluation of the contract validator on the saved predictions of the main (seed-7, n=300) runs.

For every reply that breaks the output contract, run ContractValidator (rules, then a Nova Micro extraction call), and
re-judge the repaired reply with the same Sonnet 4.6 judge. Replies the validator leaves unchanged keep their verdict.
Resumable: per-run results are cached in results/contract/<run>.jsonl.

Run: .venv/bin/python -I eval/contract_eval.py  ->  writes docs/results/contract_validation.md
"""
import collections
import concurrent.futures as cf
import glob
import json
import os
import re
import threading

from groundgate.contract import Contract, ContractValidator
from groundgate.evals.grading import compliant_refusal, judge
from groundgate.evals.llm import BedrockLLM, est_cost, load_prices
from groundgate.evals.runner import MODELS

RUN_RE = re.compile(r"^(sqa|hqa|fqa)-(closed|serper-d\d+|premise-serper-d10)-(haiku|novalite)$")
EXTRACTOR, JUDGE = "nova-micro", "sonnet46"
OUT = "results/contract"
PRICES = load_prices()


def load(run_dir):
    last = {}
    for line in open(f"{run_dir}/items.jsonl"):
        r = json.loads(line)
        last[r["id"]] = r
    return {k: v for k, v in last.items() if "verdict" in v}


DS_LABEL = {"sqa": "SimpleQA", "hqa": "HotpotQA", "fqa": "FreshQA"}
MODEL_LABEL = {"haiku": "Haiku 4.5", "novalite": "Nova Lite"}


def label(run):
    """'fqa-premise-serper-d10-haiku' -> 'FreshQA · Haiku 4.5 · depth 10 · premise contract'."""
    ds, rest = run.split("-", 1)
    rest, tag = rest.rsplit("-", 1)
    parts = [DS_LABEL[ds], MODEL_LABEL[tag]]
    if rest == "closed":
        parts.append("no search")
    else:
        parts.append("depth " + rest.rsplit("-d", 1)[1])
    if rest.startswith("premise-"):
        parts.append("premise contract")
    return " · ".join(parts)


def paired_delta(a, b, iters=4000, seed=0):
    """Accuracy of verdict map a minus b over shared ids, with a paired bootstrap 95% interval."""
    import random
    qs = [q for q in a if q in b]
    diff = [(a[q] == "CORRECT") - (b[q] == "CORRECT") for q in qs]
    rng = random.Random(seed)
    bs = sorted(sum(rng.choice(diff) for _ in diff) / len(diff) for _ in range(iters))
    return sum(diff) / len(diff), bs[int(0.025 * iters)], bs[int(0.975 * iters) - 1]


def contract_of(run_dir):
    cfg = json.load(open(f"{run_dir}/config.json"))
    return Contract(premise_form=cfg.get("premise_form", False))


def process(run_dir, extractor, judge_llm, workers=6):
    name = os.path.basename(run_dir)
    recs = load(run_dir)
    contract = contract_of(run_dir)
    validator = ContractValidator(extractor, contract)
    violates = contract.violates
    path = f"{OUT}/{name}.jsonl"
    done = {}
    if os.path.exists(path):
        done = {r["id"]: r for r in (json.loads(l) for l in open(path) if l.strip())}
    todo = [r for r in recs.values() if violates(r["prediction"]) and r["id"] not in done]
    lock = threading.Lock()

    def work(r):
        v = validator.validate(r["question"], r["prediction"])
        out = {"id": r["id"], "before": r["prediction"], "after": v.text, "method": v.method,
               "extract_tokens": [v.input_tokens, v.output_tokens], "verdict_before": r["verdict"],
               "verdict_after": r["verdict"], "judge_tokens": [0, 0]}
        if v.text != r["prediction"]:
            verdict, j = judge(judge_llm, r["question"], r["gold"], v.text, r["meta"].get("false_premise", False))
            out["verdict_after"], out["judge_tokens"] = verdict, [j.input_tokens, j.output_tokens]
        with lock:
            with open(path, "a") as f:
                f.write(json.dumps(out) + "\n")
        return out

    with cf.ThreadPoolExecutor(workers) as ex:
        for o in ex.map(work, todo):
            done[o["id"]] = o
    return name, recs, done


def metrics(recs, fixes, violates):
    n = len(recs)
    viol = [q for q in recs if violates(recs[q]["prediction"])]
    after = {q: fixes[q]["after"] for q in viol}
    acc0 = sum(r["verdict"] == "CORRECT" for r in recs.values()) / n
    acc1 = sum((fixes[q]["verdict_after"] if q in fixes else recs[q]["verdict"]) == "CORRECT" for q in recs) / n
    methods = collections.Counter(fixes[q]["method"] for q in viol)
    flips = collections.Counter(f"{fixes[q]['verdict_before']}→{fixes[q]['verdict_after']}" for q in viol
                                if fixes[q]["verdict_before"] != fixes[q]["verdict_after"])
    tin = sum(fixes[q]["extract_tokens"][0] for q in viol); tout = sum(fixes[q]["extract_tokens"][1] for q in viol)
    cost = est_cost(MODELS[EXTRACTOR], tin, tout, PRICES)
    return {"n": n, "viol_before": len(viol) / n, "viol_after": sum(violates(t) for t in after.values()) / n,
            "acc_before": acc0, "acc_after": acc1, "methods": methods, "flips": flips,
            "extract_calls_per_q": methods["extract"] / n + methods["unrepaired"] / n,
            "cost_per_1k": cost / n * 1000 if cost is not None else None}


def main():
    os.makedirs(OUT, exist_ok=True)
    extractor = BedrockLLM(MODELS[EXTRACTOR])
    judge_llm = BedrockLLM(MODELS[JUDGE])
    runs = sorted(d for d in glob.glob("results/runs/*") if RUN_RE.match(os.path.basename(d)))
    lines = ["# Contract-aware output validation (2026-12-06)", "",
             "> Terms (depth, seed, run labels, judge) are defined in [METHOD.md](../METHOD.md).", "",
             "**What this tests.** The paper's conclusion asks for \"contract-aware validators at the boundary\". This page is",
             "our reading of that: a validator on the agent side, after the model replies, that checks the reply against the",
             "output format the caller asked for (the *contract*) and repairs it. DoorDash's motivation was that Claude Sonnet 4",
             "with native search broke an explicit \"answer only\" instruction 78.1% of the time on HotpotQA.", "",
             "**The default contract:** *only the answer, a few words, no preamble; or exactly \"I don't know\"*.",
             "A reply violates it if it is an answer with a preamble, several lines, or more than 15 words, or a refusal",
             "that isn't exactly \"I don't know\" (for example \"I don't know\" followed by an explanation).", "",
             "The validator (`groundgate.contract`) checks every reply against the caller's contract and repairs violations,",
             "cheapest step first:", "",
             "1. **Rules** (free): strip markdown, quotes and known preambles (\"Based on the evidence, ...\"); turn a short",
             "   one-line refusal into \"I don't know\".",
             "2. **Extraction**: one Nova Micro call rewrites the reply into the contract, copying only from the reply. Its",
             "   few-shot examples are invented, so no benchmark question appears in the prompt.", "",
             "Repaired replies are re-graded by the same Sonnet 4.6 judge, and unchanged replies keep their grade. Everything",
             "is replayed on saved predictions (n=300 per run, seed 7).", "",
             "*Rules / extract / unrepaired* counts the violating replies fixed by each step, or left as they were. *Verdict",
             "changes* lists judge verdicts (correct / incorrect / not attempted) that changed after repair.", ""]
    table_head = ["| Run | Violations before → after | Accuracy before → after | Rules / extract / unrepaired | "
                  "Verdict changes | Validator $ / 1K q (est.) |", "|---|---|---|---|---|---|"]
    results = {}
    for d in runs:
        name, recs, fixes = process(d, extractor, judge_llm)
        results[name] = (recs, fixes, metrics(recs, fixes, contract_of(d).violates))
        m = results[name][2]
        print(f"{name:30} viol {100*m['viol_before']:5.1f}% → {100*m['viol_after']:4.1f}%  acc {100*m['acc_before']:.1f} → "
              f"{100*m['acc_after']:.1f}  {dict(m['methods'])} {dict(m['flips'])}")

    def rows(names):
        out, tot = [], collections.Counter()
        for name in names:
            recs, fixes, m = results[name]
            tot.update({"n": m["n"], "viol0": round(m["viol_before"] * m["n"]), "viol1": round(m["viol_after"] * m["n"]),
                        "c0": round(m["acc_before"] * m["n"]), "c1": round(m["acc_after"] * m["n"])})
            if m["viol_before"] == 0:
                continue
            meth = f"{m['methods']['rules']} / {m['methods']['extract']} / {m['methods']['unrepaired']}"
            flips = ", ".join(f"{k} ×{v}" for k, v in sorted(m["flips"].items())) or "none"
            cost = "" if m["cost_per_1k"] is None else f"${m['cost_per_1k']:.4f}"
            out.append(f"| {label(name)} | {100*m['viol_before']:.1f}% → {100*m['viol_after']:.1f}% | {100*m['acc_before']:.1f}% → "
                       f"{100*m['acc_after']:.1f}% | {meth} | {flips} | {cost} |")
        return out, tot

    max_cost = max((m["cost_per_1k"] or 0) for _, _, m in results.values())
    default = [n for n in results if "-premise-" not in n]
    premise = [n for n in results if "-premise-" in n]
    out, t = rows(default)
    zero = sorted(n for n in default if results[n][2]["viol_before"] == 0)
    lines += ["## 1. Default contract (all main runs)", "", *table_head, *out, "",
              f"Runs with no violations, and so nothing to repair: {len(zero)} of {len(default)}. All of them are Nova Lite.", "",
              f"**Total:** {t['viol0']} of {t['n']} replies violated the contract ({100*t['viol0']/t['n']:.1f}%), and "
              f"{t['viol1']} still do after validation. Correct answers went from {t['c0']} to {t['c1']}.", "",
              "**Where it fails: false premises.** On SimpleQA and HotpotQA the validator is accuracy-neutral (±1 answer",
              "per run). On FreshQA it costs 1–2 points. Almost every lost answer is a **correct premise correction**, for",
              "example \"I don't know. Argentina has won three times, not five\" or \"The 2022 Winter Olympics were not held",
              "in a Russian city. They were held in Beijing\". The default contract has no form for \"your question is",
              "wrong\", so a correct reply must break it. Neither the rules nor the extractor can then recover the",
              "correction reliably.", "",
              "The first extraction prompt (v1) did worse: 18 replies still violated the contract and 20 correct answers",
              "were lost. The current prompt (v2) adds explicit rules for corrections and partial answers.", ""]
    if premise:
        lines += ["## 2. A premise-aware contract", "",
                  "Since the failure is in the contract, the fix belongs in the contract. `Contract(premise_form=True)` adds a",
                  "third form, `False premise: <correction>`. The answer prompt, the validator and the metrics all read the",
                  "same contract object. These runs re-answer the main depth-10 runs' questions over the same cached evidence,",
                  "and the only change is the contract.", "",
                  "| Dataset · model | Accuracy: default → premise-aware | False-premise questions | Other questions | "
                  "Violations before validation | Accuracy after validation | Δ after validation (95% CI) |",
                  "|---|---|---|---|---|---|---|"]
        for name in premise:
            base = name.replace("-premise-", "-")
            if base not in results:
                continue
            (r0, f0, m0), (r1, f1, m1) = results[base], results[name]
            def sub(recs, pred):
                sel = [r for r in recs.values() if pred(r)]
                return 100 * sum(r["verdict"] == "CORRECT" for r in sel) / len(sel) if sel else None
            fp = lambda r: r["meta"].get("false_premise")
            fps = (f"{sub(r0, fp):.1f}% → {sub(r1, fp):.1f}%" if sub(r1, fp) is not None else "n/a")
            other = f"{sub(r0, lambda r: not fp(r)):.1f}% → {sub(r1, lambda r: not fp(r)):.1f}%"
            after = lambda recs, fixes: {q: (fixes[q]["verdict_after"] if q in fixes else recs[q]["verdict"]) for q in recs}
            dlt, lo, hi = paired_delta(after(r1, f1), after(r0, f0))
            lines.append(f"| {label(base).rsplit(' · depth', 1)[0]} | {100*m0['acc_before']:.1f}% → "
                         f"{100*m1['acc_before']:.1f}% | {fps} | {other} | {100*m0['viol_before']:.1f}% → "
                         f"{100*m1['viol_before']:.1f}% | {100*m0['acc_after']:.1f}% → {100*m1['acc_after']:.1f}% | "
                         f"{100*dlt:+.1f} [{100*lo:+.1f}, {100*hi:+.1f}] |")
        out, t = rows(premise)

        def refusal_commentary(names):     # multi-line replies whose first line is a bare "I don't know"
            sel = [r for n in names for r in results[n][0].values()
                   if "\n" in r["prediction"].strip() and compliant_refusal(r["prediction"].strip().splitlines()[0])]
            return len(sel), sum(r["verdict"] == "CORRECT" for r in sel)
        pn, pc = refusal_commentary(premise)
        dn, dc = refusal_commentary(default)
        lines += ["", "Columns show the default contract → the premise-aware contract, at Serper depth 10. The interval is a",
                  "paired bootstrap over the same questions (4,000 resamples).", "",
                  "**Judge caveat.** Following FreshQA's protocol, the judge is told when a question has a false premise. The",
                  "same judge prompt is used for both contracts, but an explicit \"False premise:\" reply may be easier for it",
                  "to credit than a correction buried in prose.", "",
                  "Under the premise-aware contract, the rules may also cut \"I don't know\" plus commentary down to \"I don't",
                  f"know\", because corrections now have their own form. {pc} of the {pn} such replies in these runs were graded",
                  f"correct, against {dc} of {dn} under the default contract. What is safe to repair depends on the contract.", "",
                  "Validator on the premise-aware runs:", "", *table_head, *out, "",
                  f"**Total:** {t['viol0']} of {t['n']} replies violated the contract, and {t['viol1']} still do after validation. "
                  f"Correct answers went from {t['c0']} to {t['c1']}.", "",
                  "## Takeaways", "",
                  "- **Validation is cheap and accuracy-neutral where the contract fits the task.** On SimpleQA and HotpotQA",
                  f"  it brings violations to about 0% for at most ${max_cost:.4f} per 1,000 questions (Nova Micro), give or",
                  "  take one answer per run.",
                  "- **When the contract doesn't fit, repair can't fix it.** Under the default contract, FreshQA loses 1–2",
                  "  points, because a correct premise correction has no valid form.",
                  "- **Fix the contract, then validate.** With a premise form, Haiku on FreshQA goes from 55.7% (raw) or",
                  "  54.0% (default contract, validated) to **61.0% with zero violations after validation** (+7.0 points, 95% CI",
                  "  [+3.7, +10.3]). On false-premise",
                  "  questions it goes from 28.6% to 54.5%. Other FreshQA questions dip 1.8 points (65.0% → 63.2%).",
                  "- **It depends on the model.** Nova Lite almost never uses the premise form (2.6% on false-premise",
                  "  questions). Under the longer prompt, Haiku explains its refusals more often (HotpotQA violations 8.0% →",
                  "  24.7%), but the free rules step repairs most of those, and the premise contract is what makes that rule",
                  "  safe.", ""]
    os.makedirs("docs/results", exist_ok=True)
    open("docs/results/contract_validation.md", "w").write("\n".join(lines) + "\n")
    print("\nwrote docs/results/contract_validation.md")


if __name__ == "__main__":
    main()
