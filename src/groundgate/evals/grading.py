"""Grading: an LLM judge (SimpleQA-style three-way verdict), HotpotQA exact-match / F1, and an "answer only"
contract check (the failure DoorDash measured: answers that open with explanatory framing)."""
from __future__ import annotations

import re
import string
from collections import Counter

from groundgate.evals.llm import BedrockLLM, LLMResult

JUDGE_SYSTEM = "You grade short answers to factual questions against gold answers. You are strict and consistent."
JUDGE_TEMPLATE = """Question: {question}
Gold answer(s): {gold}
Predicted answer: {pred}
{extra}
Grade the predicted answer:
- CORRECT: it gives the gold answer's key information (aliases, abbreviations and equivalent formats are fine) and nothing that contradicts it. Small rounding consistent with the gold is fine.
- INCORRECT: it gives a different or contradicting answer, or hedges between candidates where one is wrong.
- NOT_ATTEMPTED: it declines, says it does not know, or gives no answer.
Reply with exactly one word: CORRECT, INCORRECT, or NOT_ATTEMPTED."""
FALSE_PREMISE_NOTE = ("Note: this question has a FALSE PREMISE. CORRECT requires the answer to point out the false "
                      "premise (as the gold answer does); answering as if the premise were true is INCORRECT.")
VERDICTS = ("CORRECT", "INCORRECT", "NOT_ATTEMPTED")


def judge(llm: BedrockLLM, question: str, gold: list[str], pred: str, false_premise: bool = False) -> tuple[str, LLMResult]:
    prompt = JUDGE_TEMPLATE.format(question=question, gold=" | ".join(gold) or "(none)", pred=pred or "(empty)",
                                   extra=FALSE_PREMISE_NOTE if false_premise else "")
    r = llm.complete(prompt, system=JUDGE_SYSTEM, max_tokens=8)
    word = re.sub(r"[^A-Z_]", "", r.text.upper().split()[0]) if r.text.strip() else ""
    verdict = word if word in VERDICTS else ("NOT_ATTEMPTED" if "NOT" in word else
                                             "CORRECT" if word.startswith("CORRECT") else "INCORRECT")
    return verdict, r


# ---- HotpotQA official-style normalisation ----
def _norm(s: str) -> str:
    s = s.lower()
    s = "".join(ch for ch in s if ch not in set(string.punctuation))
    s = re.sub(r"\b(a|an|the)\b", " ", s)
    return " ".join(s.split())


def exact_match(pred: str, gold: str) -> float:
    return float(_norm(pred) == _norm(gold))


def f1(pred: str, gold: str) -> float:
    p, g = _norm(pred).split(), _norm(gold).split()
    if not p or not g:
        return float(p == g)
    if _norm(pred) in ("yes", "no", "noanswer") or _norm(gold) in ("yes", "no", "noanswer"):
        return float(_norm(pred) == _norm(gold))
    common = Counter(p) & Counter(g)
    same = sum(common.values())
    if same == 0:
        return 0.0
    prec, rec = same / len(p), same / len(g)
    return 2 * prec * rec / (prec + rec)


# ---- "answer only" contract ----
_PREAMBLE = re.compile(r"^\s*(based on|according to|from the (search|evidence|results|provided)|the answer is|"
                       r"answer\s*:|the evidence|it (appears|seems)|i (think|believe|found|could|cannot|can't)|"
                       r"sure|certainly|here is|here's)", re.I)


def contract_violation(text: str, max_words: int = 15) -> bool:
    """True if the reply breaks 'reply with only the answer': explanatory preamble, multiple lines, or too long."""
    t = text.strip()
    return bool(_PREAMBLE.search(t)) or "\n" in t or len(t.split()) > max_words


_REFUSAL = re.compile(r"^\s*i (don.?t|do not) know\.?\s*$", re.I)        # exactly what the contract asks for
_LEADING_REFUSAL = re.compile(r"^\W*i (don.?t|do not) know\b", re.I)     # "I don't know\n\nThe evidence shows ..."
_SOFT_REFUSAL = re.compile(r"^\s*(i (cannot|can.?t|don.?t have|do not have|am unable|couldn.?t)|"
                           r"(the )?(provided )?evidence (does not|doesn.?t)|no (relevant )?(information|evidence))", re.I)


def is_refusal(text: str) -> bool:
    """Any form of declining to answer: the exact 'I don't know' the prompt asks for, 'I don't know' followed by an
    explanation, or a sentence-long refusal. Refusals are excluded from the answer-only contract metric and checked
    separately by refusal_format_violation."""
    return bool(_REFUSAL.match(text) or _LEADING_REFUSAL.match(text) or _SOFT_REFUSAL.match(text))


def compliant_refusal(text: str) -> bool:
    return bool(_REFUSAL.match(text))


def refusal_format_violation(text: str) -> bool:
    """A refusal that is not exactly 'I don't know' (the contract asks for that string and nothing else)."""
    return is_refusal(text) and not compliant_refusal(text)
