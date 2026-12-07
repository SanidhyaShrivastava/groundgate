"""Contract-aware output validation: check a reply against the caller's output contract and repair it cheaply.

The default contract is the one the eval (and most agent callers) ask for: only the answer, a few words on one line, no
preamble; or exactly "I don't know". `Contract(premise_form=True)` adds "False premise: <correction>" (see Contract).

Repair ladder, cheapest first:
  1. rules (free): strip markdown emphasis and wrapping quotes, strip a known preamble ("Based on the evidence, ..."),
     and normalise a short one-line refusal ("I cannot determine this from the evidence.") to "I don't know".
  2. extraction (one small-model call): rewrite the reply into the contract, copying from the reply only.

Multi-line replies go to step 2. Under the default contract, "I don't know" followed by an explanation is not cut down by
rule: on false-premise questions the explanation is often the correct answer ("I don't know\\n\\nArgentina has won the
World Cup three times, not five"). Under a premise-aware contract it is, because corrections have their own form.
What is safe to repair depends on the contract; that is what "contract-aware" means here."""
from __future__ import annotations

import re
from dataclasses import dataclass

from groundgate.evals.grading import compliant_refusal, contract_violation, is_refusal

REFUSAL = "I don't know"
_EMPHASIS = re.compile(r"\*\*|__|`")
_PREAMBLE = re.compile(r"^\s*(based on (the )?(provided |given )?(evidence|search results|results|information|sources)"
                       r"( provided)?|according to (the )?(provided )?(evidence|search results|results|sources))\s*[,:]\s*",
                       re.I)
_ANSWER_IS = re.compile(r"^\s*(the answer is\s*:?|answer\s*:)\s*", re.I)
_HEDGE = re.compile(r"\b(but|however|although|though)\b", re.I)

# The few-shot examples are invented (no benchmark questions), so the prompt cannot leak test answers.
EXTRACT_SYSTEM = """You rewrite a reply into a strict format: the answer only, a few words on one line, no explanation.
Rules:
1. Copy facts from the reply. Never add a fact that is not in the reply.
2. If the reply says the question's assumption is false, output the correction and keep the negation ("not", "never",
   "no one"), in at most 15 words.
3. If the reply says the answer, or any part of it, is unknown, unclear or missing, output exactly: I don't know
4. Otherwise output only the answer.

Examples:
Question: In which year did the Lake Norvel bridge reopen?
Reply: The Lake Norvel bridge never closed, so it has not reopened. It has carried traffic since 1961.
Strict answer: It never closed, so it never reopened

Question: What are the heights of Tower A and Tower B?
Reply: Tower A is 120 m tall. The evidence does not give the height of Tower B.
Strict answer: I don't know

Question: When was the Harlow Museum founded?
Reply: Based on the evidence, the Harlow Museum was founded in 1887.
It later moved to a larger building.
Strict answer: 1887

Question: Which composer wrote the Brenner Suite?
Reply: I don't know

The evidence mentions the Brenner Suite but not who wrote it.
Strict answer: I don't know"""


PREMISE_RULE = (". If the question rests on a false assumption, reply instead: False premise: <the correction, "
                "in at most 15 words>")
_PREMISE = re.compile(r"^\s*false premise\s*:\s*\S", re.I)
EXTRACT_SYSTEM_PREMISE = (EXTRACT_SYSTEM
                          .replace('2. If the reply says the question\'s assumption is false, output the correction and keep the '
                                   'negation ("not", "never",\n   "no one"), in at most 15 words.',
                                   '2. If the reply says the question\'s assumption is false, output "False premise: " and '
                                   'then the correction, in at most\n   15 words.')
                          .replace("Strict answer: It never closed, so it never reopened",
                                   "Strict answer: False premise: the bridge never closed"))
assert EXTRACT_SYSTEM_PREMISE != EXTRACT_SYSTEM


@dataclass(frozen=True)
class Contract:
    """The output contract a caller accepts. Default: only the answer (one line, at most `max_words` words, no
    preamble) or exactly "I don't know". premise_form=True adds a third form for questions built on a false
    assumption: "False premise: <correction>". The answer prompt, the validator and the metrics all read this."""
    premise_form: bool = False
    max_words: int = 15

    def is_premise_correction(self, text: str) -> bool:
        return self.premise_form and bool(_PREMISE.match(text))

    def violates(self, text: str) -> bool:
        t = text.strip()
        if self.is_premise_correction(t):
            return "\n" in t or len(t.split()) > self.max_words + 2          # + the "False premise:" prefix
        return (not compliant_refusal(t)) if is_refusal(t) else contract_violation(t, self.max_words)

    def answer_system(self, base: str) -> str:
        return base + PREMISE_RULE if self.premise_form else base

    def extract_system(self) -> str:
        return EXTRACT_SYSTEM_PREMISE if self.premise_form else EXTRACT_SYSTEM


DEFAULT = Contract()


def violates(text: str, contract: Contract = DEFAULT) -> bool:
    """True if `text` breaks the contract (default: answer-only, or exactly "I don't know")."""
    return contract.violates(text)


@dataclass
class Validation:
    text: str                 # the reply to hand to the caller
    original: str
    violated: bool            # did the original break the contract?
    method: str               # "ok" | "rules" | "extract" | "unrepaired"
    repaired: bool = False    # violated, and the returned text now satisfies the contract
    input_tokens: int = 0     # extraction call, if any
    output_tokens: int = 0
    latency_ms: float = 0.0


def repair_by_rules(text: str, contract: Contract = DEFAULT) -> str | None:
    """A contract-valid rewrite using rules only, or None if the reply needs the extraction step."""
    t = _EMPHASIS.sub("", text).strip()
    if "\n" in t:
        # With a premise form in the contract, corrections have their own channel, so commentary after a bare
        # "I don't know" carries no answer (see docs/results/contract_validation.md). Without it the commentary is
        # sometimes the right answer (FreshQA false-premise corrections), so it goes to extraction instead.
        if contract.premise_form and compliant_refusal(t.splitlines()[0]):
            return REFUSAL
        return None
    t = t.strip('"“”').strip()
    t = _ANSWER_IS.sub("", _PREAMBLE.sub("", t)).strip()
    if is_refusal(t):
        # a short refusal with no hedge carries no answer; anything else might ("..., but it is likely 1963")
        return REFUSAL if len(t.split()) <= contract.max_words and not _HEDGE.search(t) else None
    return t if t and not contract.violates(t) else None


class ContractValidator:
    def __init__(self, llm=None, contract: Contract = DEFAULT, system: str | None = None, max_tokens: int = 48):
        self.llm, self.contract, self.max_tokens = llm, contract, max_tokens          # llm=None: rules only
        self.system = system or contract.extract_system()

    def validate(self, question: str, text: str) -> Validation:
        c = self.contract
        if not c.violates(text):
            return Validation(text, text, False, "ok")
        fixed = repair_by_rules(text, c)
        if fixed is not None:
            return Validation(fixed, text, True, "rules", repaired=True)
        if self.llm is None:
            return Validation(text, text, True, "unrepaired")
        r = self.llm.complete(f"Question: {question}\nReply: {text}\nStrict answer:", system=self.system,
                              max_tokens=self.max_tokens)
        out = r.text.strip()
        ok = bool(out) and not c.violates(out)
        return Validation(out if ok else text, text, True, "extract" if ok else "unrepaired", ok,
                          r.input_tokens, r.output_tokens, r.latency_ms)
