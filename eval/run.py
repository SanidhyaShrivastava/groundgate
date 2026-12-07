"""Run a grid of eval configs from a JSON file, then print the comparison table.

  .venv/bin/python -I eval/run.py eval/configs/pilot.json          # run (resumable) + report
  .venv/bin/python -I eval/run.py --report-only                     # just re-aggregate results/runs/*
"""
import json
import sys

from groundgate.evals.report import report
from groundgate.evals.runner import RunConfig, Runner


def main(argv):
    if argv and argv[0] != "--report-only":
        spec = json.load(open(argv[0]))
        base = spec.get("defaults", {})
        for run in spec["runs"]:
            cfg = RunConfig(**{**base, **run})
            print(f"=== {cfg.name}: {cfg.dataset} {cfg.model} {cfg.mode} {cfg.providers if cfg.mode != 'closed' else ''} d={cfg.ladder if cfg.mode == 'adaptive' else cfg.depth} n={cfg.n}")
            Runner(cfg).run()
    rows = report()
    keys = ["run", "n", "accuracy", "attempted_acc", "not_attempted", "refusal_rate", "contract_violation", "answer_in_tok_mean", "search_p50_ms",
            "cache_hit_rate", "empty_evidence_rate", "errors"]
    print("\n" + " | ".join(keys))
    for r in rows:
        print(" | ".join(str(r.get(k, "")) for k in keys))


if __name__ == "__main__":
    main(sys.argv[1:])
