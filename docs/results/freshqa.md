# FreshQA results (2026-12-06)

> Terms (depth, closed, seed, run IDs, contract, judge) are defined in [METHOD.md](../METHOD.md).

**Setup:**
- 300 questions from the FreshQA **2026-04-21** release (TEST split), seed 7.
- Each question is tagged never-, slow- or fast-changing, and some have a false premise.
- Otherwise identical to SimpleQA. The judge is told when a question has a false premise.

## Accuracy (LLM judge), all questions
| Setup | Haiku 4.5 | Nova Lite |
|---|---|---|
| No search | 30.3% | 21.3% |
| Serper, depth 2 | 46.7% | 39.7% |
| Serper, depth 6 | 54.0% | 46.3% |
| Serper, depth 10 | 55.7% | 48.0% |

## By fact type (no search vs depth 10)
| Setup | Never-changing | Slow-changing | Fast-changing (gold may be stale) | False premise* |
|---|---|---|---|---|
| Haiku 4.5, no search | 48.7% (n=117) | 30.2% (n=106) | 2.6% (n=77) | 11.7% (n=77) |
| Haiku 4.5, Serper depth 10 | 76.9% (n=117) | 52.8% (n=106) | 27.3% (n=77) | 28.6% (n=77) |
| Nova Lite, no search | 39.3% (n=117) | 14.2% (n=106) | 3.9% (n=77) | 1.3% (n=77) |
| Nova Lite, Serper depth 10 | 63.2% (n=117) | 48.1% (n=106) | 24.7% (n=77) | 3.9% (n=77) |

\* False-premise questions are a subset that overlaps the three fact types (117 + 106 + 77 = 300).

**Important caveat: stale gold answers.**
- The gold answers are from April 2026, but these runs searched the web in December 2026.
- For **fast-changing** questions, and for some slow-changing ones, a model can be right today and still be graded
  wrong. Examples from our failures:
  - "When did the Patriots last play the Dolphins?" Gold: Jan 4, 2026; we answered Nov 1, 2026.
  - "Latest F1 world champion?" Gold: Lando Norris; we answered Kimi Antonelli.
  - "Most recent Disney animated film?" Gold: Zootopia 2; we answered Hexed (2026).
- The answer prompt also did not state today's date. So questions like "When is the next federal holiday?" were often
  declined. FreshQA's own authors put the date in the prompt.
- **Reliable measure: never-changing questions.** Search lifts Haiku from 48.7% to 76.9% on those.
- Fast-changing numbers are reported for completeness only.

**Follow-up:** the [time-anchored rerun](freshqa_time_anchored.md) tells the model the dataset's date and caps
search to it. The date alone adds +11.7 points on fast-changing questions.

## Output-contract violations
The contract: only the answer (one line, at most 15 words, no preamble), or exactly "I don't know".
- **Answers:** the share of attempted answers that break it.
- **Refusals:** the share of refusals that aren't exactly "I don't know", usually "I don't know" plus an explanation.
- **All replies:** either kind, as a share of all replies.

| Setup | Haiku 4.5: answers | Haiku 4.5: refusals | Haiku 4.5: all replies | Nova Lite: all replies |
|---|---|---|---|---|
| No search | 3.4% | 0.8% | 2.3% | 0.0% |
| Serper, depth 2 | 2.5% | 24.2% | 9.7% | 0.0% |
| Serper, depth 6 | 4.4% | 38.4% | 12.7% | 0.0% |
| Serper, depth 10 | 5.9% | 46.8% | 14.3% | 0.0% |

"I don't know" followed by an explanation counts as a refusal (one that breaks the contract), not as an answer.

The pattern matches HotpotQA, but stronger. Haiku's share of contract-breaking replies rises from 2.3% with no search
to 14.3% at depth 10. 46.8% of its depth-10 refusals carry an explanation, and some of those
explanations are correct premise corrections. That led to the premise-aware contract in
[contract_validation.md](contract_validation.md). The time-anchored rerun is in [freshqa_time_anchored.md](freshqa_time_anchored.md).
