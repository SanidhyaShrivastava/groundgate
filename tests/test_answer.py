"""Adaptive depth: escalate on refusal over slices of one search response (no extra search calls)."""
import pytest

from groundgate.answer import GroundedAnswerer, answer_prompt
from groundgate.cache import Cache
from groundgate.evals.llm import LLMResult
from groundgate.gateway import Gateway
from groundgate.types import SearchResult


class FakeProvider:
    name, cost_per_call_usd, ttl_seconds = "fake", 0.001, 3600

    def __init__(self, n=10):
        self.calls, self.n = 0, n

    def search(self, query, k, timeout_s):
        self.calls += 1
        return [SearchResult(f"t{i}", f"https://e.x/{i}", f"s{i}", self.name, i) for i in range(1, min(k, self.n) + 1)]


class ScriptedLLM:
    """Answers "I don't know" until it sees at least `needs` evidence lines."""
    model_id = "fake-llm"

    def __init__(self, needs):
        self.needs, self.prompts = needs, []

    def complete(self, user, system=None, max_tokens=96, temperature=0.0):
        self.prompts.append(user)
        shown = sum(line.startswith("[") for line in user.splitlines())
        text = "Paris" if shown >= self.needs else "I don't know"
        return LLMResult(text, 10 * shown + 5, 3, 100.0, self.model_id)


def make(n_results=10):
    p = FakeProvider(n_results)
    return Gateway([p], cache=Cache()), p


def test_confident_at_first_rung_makes_one_call():
    gw, p = make()
    llm = ScriptedLLM(needs=2)
    out = GroundedAnswerer(gw, llm, ladder=(2, 6, 10)).answer("capital of france")
    assert out.answer == "Paris" and len(out.steps) == 1 and out.escalations == 0
    assert p.calls == 1 and len(out.search.results) == 10        # one search at the deepest rung


def test_escalates_until_answered_and_never_searches_again():
    gw, p = make()
    llm = ScriptedLLM(needs=7)
    out = GroundedAnswerer(gw, llm, ladder=(2, 6, 10)).answer("capital of france")
    assert [s.depth for s in out.steps] == [2, 6, 10] and [s.refusal for s in out.steps] == [True, True, False]
    assert out.answer == "Paris" and out.escalations == 2 and p.calls == 1
    assert llm.prompts[0] == answer_prompt("capital of france", out.search.results[:2])


def test_stops_when_no_deeper_evidence_exists():
    gw, p = make(n_results=3)
    llm = ScriptedLLM(needs=99)
    out = GroundedAnswerer(gw, llm, ladder=(2, 6, 10)).answer("q")
    assert [s.depth for s in out.steps] == [2, 6]                # depth 10 would show the same 3 results
    assert out.answer == "I don't know"


def test_prefetched_search_is_reused():
    gw, p = make()
    s = gw.search("q", depth=10)
    GroundedAnswerer(gw, ScriptedLLM(needs=1), ladder=(6, 10)).answer("q", search=s)
    assert p.calls == 1


def test_ladder_must_increase():
    gw, _ = make()
    with pytest.raises(ValueError):
        GroundedAnswerer(gw, ScriptedLLM(1), ladder=(10, 6))


def test_optional_validator_checks_the_final_reply():
    from groundgate.contract import ContractValidator

    class Wordy(ScriptedLLM):
        def complete(self, user, system=None, max_tokens=96, temperature=0.0):
            r = super().complete(user, system, max_tokens, temperature)
            return LLMResult("Based on the evidence, " + r.text, r.input_tokens, r.output_tokens, r.latency_ms, r.model)

    gw, _ = make()
    out = GroundedAnswerer(gw, Wordy(needs=1), ladder=(6,), validator=ContractValidator()).answer("q")
    assert out.answer == "Paris" and out.validation.method == "rules" and out.validation.repaired
    plain = GroundedAnswerer(gw, Wordy(needs=1), ladder=(6,)).answer("q")
    assert plain.answer == "Based on the evidence, Paris" and plain.validation is None
