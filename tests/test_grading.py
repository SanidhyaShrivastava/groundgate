from groundgate.evals.grading import contract_violation, exact_match, f1


def test_contract_violation_flags_framing_and_length():
    assert not contract_violation("Canberra")
    assert not contract_violation("Tony Xu, Andy Fang, Stanley Tang and Evan Moore")
    assert contract_violation("Based on the search results, the answer is Canberra.")
    assert contract_violation("According to Wikipedia, Canberra")
    assert contract_violation("Canberra\n\nThis is the capital city.")
    assert contract_violation(" ".join(["word"] * 16))


def test_hotpot_em_f1():
    assert exact_match("The Beatles", "beatles") == 1.0
    assert f1("yes", "no") == 0.0
    assert f1("Andy Fang and Tony Xu", "Tony Xu") > 0.4
    assert f1("", "x") == 0.0


def test_refusals_are_separated():
    from groundgate.evals.grading import compliant_refusal, is_refusal
    assert is_refusal("I don't know") and compliant_refusal("I don't know.")
    assert is_refusal("I cannot determine this from the evidence provided.")
    assert is_refusal("The evidence does not mention any teams.")
    assert not is_refusal("Canberra") and not compliant_refusal("I cannot say")
    # "I don't know" followed by an explanation is a refusal, but not a contract-compliant one
    from groundgate.evals.grading import refusal_format_violation
    verbose = "I don't know\n\nThe evidence mentions the hotel but not its architect."
    assert is_refusal(verbose) and refusal_format_violation(verbose)
    assert is_refusal("**I don't know**") and not refusal_format_violation("I don't know")
    assert not is_refusal("Iowa") and not refusal_format_violation("Canberra")
