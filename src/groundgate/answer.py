"""Grounded answering on top of the gateway: adaptive depth ("escalate on refusal") and an optional output-contract
validator on the final reply (see groundgate.contract).

One search at the deepest rung of the ladder; each step shows the model the top-k slice of that same result list.
For providers that charge per query (Serper: up to 10 results per credit), escalation therefore costs extra LLM tokens
but never an extra search call."""
from __future__ import annotations

from dataclasses import dataclass, field

from groundgate.contract import ContractValidator, Validation
from groundgate.evals.grading import is_refusal
from groundgate.gateway import Gateway
from groundgate.types import SearchResponse, SearchResult

ANSWER_SYSTEM = ("You answer factual questions. Use the evidence if it is relevant; you may also use your own "
                 "knowledge. Reply with only the answer: a few words, no explanation, no preamble. If you cannot "
                 "answer, reply exactly: I don't know")


def format_evidence(results: list[SearchResult]) -> str:
    return "\n".join(f"[{r.rank}] {r.title}: {r.snippet} ({r.url})" for r in results) or "(no results)"


def answer_prompt(question: str, results: list[SearchResult] | None) -> str:
    if results is None:
        return f"Question: {question}\nAnswer:"
    return f"Evidence:\n{format_evidence(results)}\n\nQuestion: {question}\nAnswer:"


@dataclass
class Step:
    depth: int
    answer: str
    refusal: bool
    input_tokens: int
    output_tokens: int
    latency_ms: float


@dataclass
class GroundedAnswer:
    answer: str                                   # what the caller gets (validated, if a validator is set)
    steps: list[Step] = field(default_factory=list)
    search: SearchResponse | None = None
    validation: Validation | None = None          # set when a ContractValidator checked the final reply

    @property
    def escalations(self) -> int:
        return max(0, len(self.steps) - 1)


class GroundedAnswerer:
    def __init__(self, gateway: Gateway, llm, ladder: tuple[int, ...] = (6, 10), providers: list[str] | None = None,
                 system: str = ANSWER_SYSTEM, refusal_fn=is_refusal, max_tokens: int = 96,
                 validator: ContractValidator | None = None):
        if not ladder or list(ladder) != sorted(ladder):
            raise ValueError("ladder must be a non-empty increasing sequence of depths")
        self.gateway, self.llm, self.ladder, self.providers = gateway, llm, tuple(ladder), providers
        self.system, self.refusal_fn, self.max_tokens = system, refusal_fn, max_tokens
        self.validator = validator            # optional output-contract check on the final reply

    def answer(self, question: str, search: SearchResponse | None = None) -> GroundedAnswer:
        """`search` may be passed in (pre-fetched at depth >= max(ladder)); otherwise it is fetched here."""
        top = search if search is not None else self.gateway.search(question, depth=self.ladder[-1],
                                                                    providers=self.providers)
        out = GroundedAnswer(answer="", search=top)
        for d in self.ladder:
            r = self.llm.complete(answer_prompt(question, top.results[:d]), system=self.system,
                                  max_tokens=self.max_tokens)
            refused = self.refusal_fn(r.text)
            out.steps.append(Step(d, r.text, refused, r.input_tokens, r.output_tokens, r.latency_ms))
            out.answer = r.text
            if not refused or len(top.results) <= d:   # confident, or no deeper evidence to show
                break
        if self.validator is not None:
            out.validation = self.validator.validate(question, out.answer)
            out.answer = out.validation.text
        return out
