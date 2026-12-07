"""Loaders for the three public benchmarks DoorDash used. Raw files live in data/raw/<name>/ (untrusted data:
parsed as plain values only). Sampling is seeded so every run sees the same questions."""
from __future__ import annotations

import ast
import csv
import glob
import json
import os
import random
from dataclasses import dataclass, field


@dataclass
class Item:
    dataset: str
    id: str
    question: str
    answers: list[str]                 # all acceptable gold answers
    meta: dict = field(default_factory=dict)


def _sample(items: list[Item], n: int | None, seed: int) -> list[Item]:
    if n is None or n >= len(items):
        return items
    return random.Random(seed).sample(items, n)


def load_simpleqa(root: str = "data/raw/simpleqa", n: int | None = None, seed: int = 7) -> list[Item]:
    path = os.path.join(root, "simple_qa_test_set.csv")
    items = []
    with open(path, encoding="utf-8") as f:
        for i, row in enumerate(csv.DictReader(f)):
            try:
                meta = ast.literal_eval(row["metadata"])          # a Python-literal dict in the CSV
            except (ValueError, SyntaxError):
                meta = {}
            items.append(Item("simpleqa", f"sqa-{i}", row["problem"].strip(), [row["answer"].strip()],
                              {"topic": meta.get("topic"), "answer_type": meta.get("answer_type")}))
    return _sample(items, n, seed)


def load_hotpotqa(root: str = "data/raw/hotpotqa", n: int | None = None, seed: int = 7) -> list[Item]:
    items = []
    for f in sorted(glob.glob(os.path.join(root, "rows_*.json"))):
        for r in json.load(open(f, encoding="utf-8")).get("rows", []):
            row = r["row"]
            items.append(Item("hotpotqa", row["id"], row["question"].strip(), [row["answer"].strip()],
                              {"type": row.get("type"), "level": row.get("level"),
                               "supporting_titles": sorted(set(row.get("supporting_facts", {}).get("title", [])))}))
    return _sample(items, n, seed)


def load_freshqa(path: str = "data/raw/freshqa/freshqa_2026-04-21.csv", split: str = "TEST",
                 n: int | None = None, seed: int = 7) -> list[Item]:
    rows = list(csv.reader(open(path, encoding="utf-8")))
    hdr_i = next(i for i, r in enumerate(rows) if "question" in [c.strip().lower() for c in r])
    hdr = [c.strip() for c in rows[hdr_i]]
    items = []
    for r in rows[hdr_i + 1:]:
        d = dict(zip(hdr, r))
        if not d.get("question") or (split and d.get("split") != split):
            continue
        answers = [d[k].strip() for k in hdr if k.startswith("answer_") and d.get(k, "").strip()]
        items.append(Item("freshqa", f"fqa-{d['id']}", d["question"].strip(), answers,
                          {"fact_type": d.get("fact_type"), "false_premise": d.get("false_premise") == "TRUE",
                           "num_hops": d.get("num_hops"), "effective_year": d.get("effective_year"),
                           "dataset_version": "2026-04-21"}))
    return _sample(items, n, seed)


LOADERS = {"simpleqa": load_simpleqa, "hotpotqa": load_hotpotqa, "freshqa": load_freshqa}
