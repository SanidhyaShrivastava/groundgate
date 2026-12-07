from groundgate.contract import ContractValidator, repair_by_rules, violates
from groundgate.evals.llm import LLMResult


class FakeLLM:
    model_id = "fake"

    def __init__(self, reply):
        self.reply, self.calls = reply, 0

    def complete(self, user, system=None, max_tokens=48, temperature=0.0):
        self.calls += 1
        return LLMResult(self.reply, 50, 4, 80.0, self.model_id)


def test_violates_covers_answers_and_refusal_format():
    assert not violates("Canberra") and not violates("I don't know")
    assert violates("Based on the evidence, Canberra") and violates("I don't know\n\nThe evidence lacks it.")
    assert violates("I cannot determine this from the evidence provided.")


def test_rules_fix_the_cheap_cases():
    assert repair_by_rules("Based on the evidence, Canberra") == "Canberra"
    assert repair_by_rules("**Canberra**") == "Canberra"
    assert repair_by_rules("The answer is: 1963") == "1963"
    assert repair_by_rules("I cannot determine this from the evidence provided.") == "I don't know"


def test_rules_defer_when_an_answer_might_be_lost():
    assert repair_by_rules("I don't know\n\nArgentina has won three times, not five.") is None   # multi-line
    assert repair_by_rules("The evidence doesn't say, but it is likely 1963") is None           # hedged refusal
    assert repair_by_rules("According to the 2011 census, the town had 85,360 inhabitants.") is None


def test_validator_skips_compliant_replies_and_extracts_the_rest():
    llm = FakeLLM("Three times, not five")
    v = ContractValidator(llm)
    assert v.validate("q", "Canberra").method == "ok" and llm.calls == 0
    assert v.validate("q", "Based on the evidence, Canberra").method == "rules" and llm.calls == 0
    out = v.validate("How many times has Argentina won the World Cup five times?",
                     "I don't know\n\nArgentina has won three times, not five.")
    assert out.method == "extract" and out.text == "Three times, not five" and out.repaired and llm.calls == 1


def test_extraction_that_still_violates_keeps_the_original():
    v = ContractValidator(FakeLLM("Based on the reply, the answer is that it was three times in total overall ok"))
    out = v.validate("q", "Line one\nline two")
    assert out.method == "unrepaired" and out.text == "Line one\nline two" and not out.repaired


def test_premise_form_is_part_of_the_contract_only_when_enabled():
    from groundgate.contract import Contract
    p = Contract(premise_form=True)
    reply = "False premise: Argentina has won three times, not five"
    assert not p.violates(reply) and p.is_premise_correction(reply) and not Contract().is_premise_correction(reply)
    assert p.violates("False premise: it was\nsomething else")
    assert "False premise:" in p.answer_system("Base") and Contract().answer_system("Base") == "Base"
    assert "False premise: the bridge never closed" in p.extract_system()
    assert "False premise" not in Contract().extract_system()


def test_refusal_commentary_is_collapsed_only_under_the_premise_contract():
    from groundgate.contract import Contract
    reply = "I don't know.\n\nThe evidence shows two different winners."
    assert repair_by_rules(reply, Contract(premise_form=True)) == "I don't know"
    assert repair_by_rules(reply) is None                       # default contract: may hide a correction
