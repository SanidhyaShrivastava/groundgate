# SimpleQA results (2026-12-06)

> Terms (depth, closed, seed, run IDs, contract, judge) are defined in [METHOD.md](../METHOD.md).

**Setup.**
- **Questions:** 300 from the SimpleQA test set (4,326 total), seed 7, the same questions for every run.
- **Answering models (Bedrock, us-east-1):** Claude Haiku 4.5 and Amazon Nova Lite. **Judge:** Claude Sonnet 4.6, with
  SimpleQA-style verdicts (correct / incorrect / not attempted).
- **Answer prompt:** use the evidence or your own knowledge; reply with only the answer; if you can't answer, reply
  exactly "I don't know".
- **Evidence:** the gateway's normalised `title / snippet / url` results.
  - **Serper:** Google organic results only (no answer box).
  - **Wikipedia:** the MediaWiki full-text search snippet adapter.
- **Fetching:** depth-10 results were fetched once (cold) and reused from the shared cache for the depth-6 / depth-2
  runs and for the second model (warm). Deeper cache entries serve shallower requests. The semantic cache was off.

## Accuracy
| Setup | Haiku 4.5 | Nova Lite | DoorDash DSG, average of 3 models (their blog post) |
|---|---|---|---|
| No search | 3.0% | 3.0% | n/a |
| Serper, depth 2 | 66.0% | 65.7% | 78.7% |
| Serper, depth 6 | 74.7% | 76.0% | 84.9% |
| Serper, depth 10 | 77.3% | 77.0% | 85.5% |
| Wikipedia (snippet adapter), depth 2 | 5.0% | not run | n/a |
| Wikipedia (snippet adapter), depth 6 | 5.7% | not run | n/a |
| Wikipedia (snippet adapter), depth 10 | 6.0% | not run | n/a |

**Takeaways.**
- **A similar depth curve to DoorDash's, 8–13 points lower.** Going from 2 to 6 results gives the big gain: +8.7 /
  +10.3 points for us, +6.2 for DoorDash. Going to 10 adds little: +2.6 / +1.0 for us, +0.6 for DoorDash. Three
  points per curve and ±5 points of sampling noise, so this is a shape match, not a precise one.
- **Our absolute numbers are lower than DoorDash's.** The models differ, and our prompt lets a model say "I don't
  know". On the questions where it does answer, it is right about 86–88% of the time.
- **A weak provider sinks accuracy.** Google snippets via Serper are often answer-bearing. Wikipedia full-text-search
  snippets (our MediaWiki adapter) rarely are, and long natural-language questions return no Wikipedia hits about a third of
  the time.
- **On SimpleQA, a cheap model plus good grounding matches a pricier one.** Nova Lite equals Haiku 4.5 at about 5%
  of the answer cost (LLM tokens only). This does not hold on FreshQA (see freshqa.md).

## All metrics
| Run | Correct | Correct when attempted | Not attempted | Answer-only violations* | Input tokens/answer | Answer $/1K (est.) | Search p50 ms | Search p95 ms | Cache hit rate | No-evidence rate |
|---|---|---|---|---|---|---|---|---|---|---|
| sqa-closed-haiku | 3.0% | 14.8% | 79.7% | 1.6% | 88.7 | 0.1367 |  |  |  |  |
| sqa-closed-novalite | 3.0% | 7.4% | 59.7% | 0.0% | 76.1 | 0.006 |  |  |  |  |
| sqa-serper-d10-haiku | 77.3% | 87.5% | 11.7% | 0.8% | 881.9 | 1.0205 | 1228.2 | 2561.0 | 0.0% | 0.3% |
| sqa-serper-d6-haiku | 74.7% | 87.2% | 14.3% | 0.8% | 627.0 | 0.7423 | 0.0 | 0.1 | 99.7% | 0.3% |
| sqa-serper-d2-haiku | 66.0% | 86.5% | 23.7% | 0.4% | 265.1 | 0.3392 | 0.0 | 0.1 | 99.7% | 0.3% |
| sqa-serper-d10-novalite | 77.0% | 86.5% | 11.0% | 0.0% | 843.5 | 0.052 | 0.1 | 0.1 | 99.7% | 0.3% |
| sqa-serper-d6-novalite | 76.0% | 88.0% | 13.7% | 0.0% | 595.5 | 0.0372 | 0.0 | 0.1 | 99.7% | 0.3% |
| sqa-serper-d2-novalite | 65.7% | 86.0% | 23.7% | 0.0% | 244.6 | 0.0161 | 0.0 | 0.1 | 99.7% | 0.3% |
| sqa-wiki-d10-haiku | 6.0% | 62.1% | 90.3% | 0.0% | 417.3 | 0.4988 | 6510.6 | 6912.5 | 0.0% | 33.0% |
| sqa-wiki-d6-haiku | 5.7% | 63.0% | 91.0% | 0.0% | 311.3 | 0.3821 | 0.3 | 6673.9 | 67.0% | 32.7% |
| sqa-wiki-d2-haiku | 5.0% | 62.5% | 92.0% | 0.0% | 180.7 | 0.2381 | 0.3 | 6651.7 | 67.3% | 32.7% |

\* Measured on attempted answers only (refusals excluded): explanatory preambles ("Based on the search results…"),
multi-line answers and answers over 15 words. "I don't know" followed by an explanation counts as a refusal (one that breaks the contract), not as an answer. Answer $/1K is the estimated LLM token cost per 1,000
questions; search cost is not included. No-evidence rate is the share of questions where search returned nothing.
Search p50/p95 on the warm rows is cache-lookup time.

## Cache: cold vs warm (Serper)
- **Cold pass (depth-10 fetch):** search p50 1,228 ms, p95 2,561 ms, 0% cache hits.
- **Warm passes:** 99.7% cache hits, with a cache lookup of about 0.1 ms. The one miss was a query with no results;
  those are now negative-cached for a short TTL.
- **This is not DoorDash's production number.** It is the same 300 queries replayed through the exact cache, and the
  latency is the search layer only, not end-to-end. For reference, DoorDash reported a 6.2% → 99.4% hit rate and 68%
  lower end-to-end latency in production.

## Method notes and honesty
- **Judge check:** 30 random verdicts were re-checked against the gold answers in an LLM-assisted review (not a
  human audit), and all 30 agreed.
- **Costs are estimates.** They use AWS Price List on-demand prices (`eval/prices.json`, fetched 2026-12-06). Token
  counts are exact. Serper used about 1 credit per uncached query; DoorDash's reported costs are search-only.
- **No native-search baseline.** Built-in model search (Nova web grounding) needs an IAM permission that isn't
  available here, so we can't reproduce DoorDash's native-vs-decoupled comparison directly.
- **Wikipedia latency is pacing.** It was rate-limited to 10 requests/min (Wikimedia's limit for unidentified clients),
  so its latency reflects that pacing, not the search itself.
- **Scale:** 300 questions per run. Expect roughly ±5 points of sampling noise on accuracy.
- **Raw data:** per-item records are in `results/runs/sqa-*/items.jsonl`. They are kept locally, not committed, and
  can be regenerated with `eval/configs/simpleqa_main.json`.
