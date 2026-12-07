# HotpotQA results (2026-12-06)

> Terms (depth, closed, seed, run IDs, contract, judge) are defined in [METHOD.md](../METHOD.md).

**Setup:** 300 questions from the HotpotQA dev set (distractor config; multi-hop bridge and comparison), seed 7.
Only the questions are used: the dataset's provided paragraphs are **not** given to the model, and the evidence
is Serper search results, as in [simpleqa.md](simpleqa.md). Sonnet 4.6 judge, plus the official-style EM and F1.

## Accuracy (LLM judge)
| Setup | Haiku 4.5 | Nova Lite |
|---|---|---|
| No search | 32.3% | 28.0% |
| Serper, depth 2 | 44.0% | 42.0% |
| Serper, depth 6 | 52.3% | 53.3% |
| Serper, depth 10 | 51.7% | 54.3% |

## Exact match and F1 (normalised token overlap)
| Setup | Haiku 4.5: EM / F1 | Nova Lite: EM / F1 |
|---|---|---|
| No search | 19.0% / 26.9% | 18.0% / 25.3% |
| Serper, depth 2 | 29.3% / 39.2% | 30.0% / 39.0% |
| Serper, depth 6 | 35.0% / 44.8% | 39.3% / 49.2% |
| Serper, depth 10 | 34.3% / 44.9% | 39.7% / 50.1% |

## Output-contract violations
The contract: only the answer (one line, at most 15 words, no preamble), or exactly "I don't know".
- **Answers:** the share of attempted answers that break it.
- **Refusals:** the share of refusals that aren't exactly "I don't know", usually "I don't know" plus an explanation.
- **All replies:** either kind, as a share of all replies.

| Setup | Haiku 4.5: answers | Haiku 4.5: refusals | Haiku 4.5: all replies | Nova Lite: all replies |
|---|---|---|---|---|
| No search | 1.3% | 0.0% | 0.7% | 0.0% |
| Serper, depth 2 | 2.3% | 5.7% | 3.7% | 0.0% |
| Serper, depth 6 | 3.1% | 11.3% | 6.0% | 0.0% |
| Serper, depth 10 | 3.1% | 17.1% | 8.0% | 0.3% |

"I don't know" followed by an explanation counts as a refusal (one that breaks the contract), not as an answer.

**Takeaways.**
- **Search helps multi-hop questions much less than single-fact lookups.** Haiku gains +20 points (32 → 52%) here,
  against +74 on SimpleQA. Depth beyond 6 adds nothing (Haiku 52.3 → 51.7%). This matches the paper's finding that search
  "provides only modest gains for complex, multi-hop reasoning tasks compared to single-hop factoid retrieval". Iterative
  multi-hop retrieval is on our [roadmap](../../ROADMAP.md).
- **Search makes Haiku explain its refusals.** Haiku's share of contract-breaking replies rises from 0.7% with no
  search to 8.0% at depth 10. Most of these are refusals: 17.1% of its depth-10 refusals append an explanation,
  against 3.1% of its answers. Nova Lite stays near 0%. The direction matches DoorDash's observation that "enabling search changed how the
  model behaved" (their Claude Sonnet 4 broke "answer only" 78.1% of the time with native search). The [contract validator](contract_validation.md) repairs these.
- **The cheap model holds up here.** Nova Lite with search matches or beats Haiku (54.3% at depth 10) at about 5% of
  the answer cost (LLM tokens only).
