# Contract-aware output validation (2026-12-06)

> Terms (depth, seed, run labels, judge) are defined in [METHOD.md](../METHOD.md).

**What this tests.** The paper's conclusion asks for "contract-aware validators at the boundary". This page is
our reading of that: a validator on the agent side, after the model replies, that checks the reply against the
output format the caller asked for (the *contract*) and repairs it. DoorDash's motivation was that Claude Sonnet 4
with native search broke an explicit "answer only" instruction 78.1% of the time on HotpotQA.

**The default contract:** *only the answer, a few words, no preamble; or exactly "I don't know"*.
A reply violates it if it is an answer with a preamble, several lines, or more than 15 words, or a refusal
that isn't exactly "I don't know" (for example "I don't know" followed by an explanation).

The validator (`groundgate.contract`) checks every reply against the caller's contract and repairs violations,
cheapest step first:

1. **Rules** (free): strip markdown, quotes and known preambles ("Based on the evidence, ..."); turn a short
   one-line refusal into "I don't know".
2. **Extraction**: one Nova Micro call rewrites the reply into the contract, copying only from the reply. Its
   few-shot examples are invented, so no benchmark question appears in the prompt.

Repaired replies are re-graded by the same Sonnet 4.6 judge, and unchanged replies keep their grade. Everything
is replayed on saved predictions (n=300 per run, seed 7).

*Rules / extract / unrepaired* counts the violating replies fixed by each step, or left as they were. *Verdict
changes* lists judge verdicts (correct / incorrect / not attempted) that changed after repair.

## 1. Default contract (all main runs)

| Run | Violations before → after | Accuracy before → after | Rules / extract / unrepaired | Verdict changes | Validator $ / 1K q (est.) |
|---|---|---|---|---|---|
| FreshQA · Haiku 4.5 · no search | 2.3% → 0.0% | 30.3% → 30.3% | 0 / 7 / 0 | none | $0.0003 |
| FreshQA · Haiku 4.5 · depth 10 | 14.3% → 0.3% | 55.7% → 54.0% | 0 / 42 / 1 | CORRECT→INCORRECT ×3, CORRECT→NOT_ATTEMPTED ×3, NOT_ATTEMPTED→CORRECT ×1 | $0.0021 |
| FreshQA · Haiku 4.5 · depth 2 | 9.7% → 0.3% | 46.7% → 45.7% | 0 / 28 / 1 | CORRECT→INCORRECT ×1, CORRECT→NOT_ATTEMPTED ×2 | $0.0014 |
| FreshQA · Haiku 4.5 · depth 6 | 12.7% → 0.0% | 54.0% → 52.3% | 0 / 38 / 0 | CORRECT→INCORRECT ×2, CORRECT→NOT_ATTEMPTED ×3 | $0.0018 |
| HotpotQA · Haiku 4.5 · no search | 0.7% → 0.0% | 32.3% → 32.0% | 0 / 2 / 0 | CORRECT→INCORRECT ×1 | $0.0001 |
| HotpotQA · Haiku 4.5 · depth 10 | 8.0% → 0.3% | 51.7% → 51.3% | 0 / 23 / 1 | CORRECT→NOT_ATTEMPTED ×1 | $0.0012 |
| HotpotQA · Nova Lite · depth 10 | 0.3% → 0.0% | 54.3% → 54.3% | 1 / 0 / 0 | none | $0.0000 |
| HotpotQA · Haiku 4.5 · depth 2 | 3.7% → 0.0% | 44.0% → 44.0% | 0 / 11 / 0 | none | $0.0005 |
| HotpotQA · Haiku 4.5 · depth 6 | 6.0% → 0.3% | 52.3% → 52.3% | 0 / 17 / 1 | none | $0.0009 |
| SimpleQA · Haiku 4.5 · no search | 0.3% → 0.0% | 3.0% → 3.0% | 0 / 1 / 0 | none | $0.0000 |
| SimpleQA · Haiku 4.5 · depth 10 | 1.3% → 0.0% | 77.3% → 77.3% | 0 / 4 / 0 | none | $0.0002 |
| SimpleQA · Haiku 4.5 · depth 2 | 1.3% → 0.0% | 66.0% → 66.0% | 0 / 4 / 0 | NOT_ATTEMPTED→INCORRECT ×1 | $0.0002 |
| SimpleQA · Haiku 4.5 · depth 6 | 2.0% → 0.0% | 74.7% → 74.7% | 0 / 6 / 0 | INCORRECT→NOT_ATTEMPTED ×1 | $0.0003 |

Runs with no violations, and so nothing to repair: 11 of 24. All of them are Nova Lite.

**Total:** 188 of 7200 replies violated the contract (2.6%), and 4 still do after validation. Correct answers went from 3428 to 3413.

**Where it fails: false premises.** On SimpleQA and HotpotQA the validator is accuracy-neutral (±1 answer
per run). On FreshQA it costs 1–2 points. Almost every lost answer is a **correct premise correction**, for
example "I don't know. Argentina has won three times, not five" or "The 2022 Winter Olympics were not held
in a Russian city. They were held in Beijing". The default contract has no form for "your question is
wrong", so a correct reply must break it. Neither the rules nor the extractor can then recover the
correction reliably.

The first extraction prompt (v1) did worse: 18 replies still violated the contract and 20 correct answers
were lost. The current prompt (v2) adds explicit rules for corrections and partial answers.

## 2. A premise-aware contract

Since the failure is in the contract, the fix belongs in the contract. `Contract(premise_form=True)` adds a
third form, `False premise: <correction>`. The answer prompt, the validator and the metrics all read the
same contract object. These runs re-answer the main depth-10 runs' questions over the same cached evidence,
and the only change is the contract.

| Dataset · model | Accuracy: default → premise-aware | False-premise questions | Other questions | Violations before validation | Accuracy after validation | Δ after validation (95% CI) |
|---|---|---|---|---|---|---|
| FreshQA · Haiku 4.5 | 55.7% → 61.0% | 28.6% → 54.5% | 65.0% → 63.2% | 14.3% → 18.7% | 54.0% → 61.0% | +7.0 [+3.7, +10.3] |
| FreshQA · Nova Lite | 48.0% → 47.3% | 3.9% → 2.6% | 63.2% → 62.8% | 0.0% → 0.0% | 48.0% → 47.3% | -0.7 [-2.0, +0.7] |
| HotpotQA · Haiku 4.5 | 51.7% → 50.7% | n/a | 51.7% → 50.7% | 8.0% → 24.7% | 51.3% → 50.7% | -0.7 [-3.0, +1.7] |
| HotpotQA · Nova Lite | 54.3% → 54.3% | n/a | 54.3% → 54.3% | 0.3% → 0.3% | 54.3% → 54.3% | +0.0 [-2.0, +2.0] |
| SimpleQA · Haiku 4.5 | 77.3% → 77.0% | n/a | 77.3% → 77.0% | 1.3% → 3.7% | 77.3% → 76.7% | -0.7 [-2.7, +1.3] |
| SimpleQA · Nova Lite | 77.0% → 77.3% | n/a | 77.0% → 77.3% | 0.0% → 0.0% | 77.0% → 77.3% | +0.3 [-1.7, +2.3] |

Columns show the default contract → the premise-aware contract, at Serper depth 10. The interval is a
paired bootstrap over the same questions (4,000 resamples).

**Judge caveat.** Following FreshQA's protocol, the judge is told when a question has a false premise. The
same judge prompt is used for both contracts, but an explicit "False premise:" reply may be easier for it
to credit than a correction buried in prose.

Under the premise-aware contract, the rules may also cut "I don't know" plus commentary down to "I don't
know", because corrections now have their own form. 0 of the 113 such replies in these runs were graded
correct, against 6 of 128 under the default contract. What is safe to repair depends on the contract.

Validator on the premise-aware runs:

| Run | Violations before → after | Accuracy before → after | Rules / extract / unrepaired | Verdict changes | Validator $ / 1K q (est.) |
|---|---|---|---|---|---|
| FreshQA · Haiku 4.5 · depth 10 · premise contract | 18.7% → 0.0% | 61.0% → 61.0% | 41 / 15 / 0 | NOT_ATTEMPTED→INCORRECT ×1 | $0.0007 |
| HotpotQA · Haiku 4.5 · depth 10 · premise contract | 24.7% → 0.0% | 50.7% → 50.7% | 64 / 10 / 0 | CORRECT→INCORRECT ×1, INCORRECT→CORRECT ×1 | $0.0005 |
| HotpotQA · Nova Lite · depth 10 · premise contract | 0.3% → 0.0% | 54.3% → 54.3% | 1 / 0 / 0 | none | $0.0000 |
| SimpleQA · Haiku 4.5 · depth 10 · premise contract | 3.7% → 0.0% | 77.0% → 76.7% | 8 / 3 / 0 | CORRECT→INCORRECT ×1, INCORRECT→NOT_ATTEMPTED ×1 | $0.0001 |

**Total:** 142 of 1800 replies violated the contract, and 0 still do after validation. Correct answers went from 1103 to 1102.

## Takeaways

- **Validation is cheap and accuracy-neutral where the contract fits the task.** On SimpleQA and HotpotQA
  it brings violations to about 0% for at most $0.0021 per 1,000 questions (Nova Micro), give or
  take one answer per run.
- **When the contract doesn't fit, repair can't fix it.** Under the default contract, FreshQA loses 1–2
  points, because a correct premise correction has no valid form.
- **Fix the contract, then validate.** With a premise form, Haiku on FreshQA goes from 55.7% (raw) or
  54.0% (default contract, validated) to **61.0% with zero violations after validation**. On false-premise
  questions it goes from 28.6% to 54.5%. Other FreshQA questions dip 1.8 points (65.0% → 63.2%).
- **It depends on the model.** Nova Lite almost never uses the premise form (2.6% on false-premise
  questions). Under the longer prompt, Haiku explains its refusals more often (HotpotQA violations 8.0% →
  24.7%), but the free rules step repairs most of those, and the premise contract is what makes that rule
  safe.

