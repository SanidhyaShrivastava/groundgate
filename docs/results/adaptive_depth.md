# Adaptive depth: offline replay (2026-12-06)

> **Superseded by the [live check on fresh questions](adaptive_live.md).** The accuracy gains below were measured
> on the same questions the policies were designed on, and did not replicate on new questions. The token
> savings did. Terms are defined in [METHOD.md](../METHOD.md).

Replayed from the fixed-depth runs (n=300 per dataset). The policies:

- **fixed d=k:** always retrieve k results.
- **adaptive 2→6→10:** answer with 2 results. If the model declines ("I don't know"), retry with 6, then 10.
  Every call is counted in the cost.
- **adaptive 6→10:** the same idea, starting at 6.
- **oracle:** the cheapest single depth that answers correctly. It is an upper bound, not a real policy.

Search cost is the same for every policy: one Serper query per question returns up to 10 results, and
escalation reads deeper results from the same cached response. The trade-off is LLM tokens (cost and
latency) against accuracy.

**Takeaways (seed-7 replay; refusals re-scored so that "I don't know" + explanation counts as a refusal).**

- **On these questions, escalating on refusal looked like a free win.** On SimpleQA, adaptive 6→10 scored
  77.7% (Haiku) / 78.0% (Nova Lite) against 77.3% / 77.0% at fixed d=10, with 15–16% fewer input tokens. On
  HotpotQA, Haiku's adaptive 6→10 scored 55.7% against 51.7%.
- **The cost is tail latency.** The median is unchanged, but the p95 roughly doubles.
- **There is headroom.** The oracle reaches 82% on SimpleQA at half the tokens. A refusal can't catch
  confidently wrong answers.
- **The live check doesn't confirm the accuracy gains.** On 150 fresh questions per dataset
  ([adaptive_live.md](adaptive_live.md)), the replay predicts the live decisions near-exactly, but every policy
  lands within a few points of fixed d=10, and no difference is significant. The token savings hold up; the
  accuracy gains above were partly specific to this sample.

## SimpleQA · Claude Haiku 4.5 (n=300)

| Policy | Accuracy | Escalated | LLM calls / q | Input tokens / q | vs fixed d=10 tokens | LLM latency p50 / p95 ms | Answer $ / 1K (est.) |
|---|---|---|---|---|---|---|---|
| fixed d=2 | 66.0% | 0% | 1.00 | 265 | -70% | 479 / 604 | $0.339 |
| fixed d=6 | 74.7% | 0% | 1.00 | 627 | -29% | 525 / 628 | $0.742 |
| fixed d=10 | 77.3% | 0% | 1.00 | 882 | +0% | 536 / 632 | $1.021 |
| adaptive 2→6→10 | 75.7% | 23% | 1.36 | 524 | -41% | 511 / 1567 | $0.643 |
| adaptive 6→10 | 77.7% | 14% | 1.14 | 753 | -15% | 532 / 1095 | $0.890 |
| oracle (upper bound) | 82.0% | 0% | 1.00 | 445 | -50% | 491 / 613 | $0.539 |

## SimpleQA · Nova Lite (n=300)

| Policy | Accuracy | Escalated | LLM calls / q | Input tokens / q | vs fixed d=10 tokens | LLM latency p50 / p95 ms | Answer $ / 1K (est.) |
|---|---|---|---|---|---|---|---|
| fixed d=2 | 65.7% | 0% | 1.00 | 245 | -71% | 338 / 532 | $0.016 |
| fixed d=6 | 76.0% | 0% | 1.00 | 596 | -29% | 365 / 593 | $0.037 |
| fixed d=10 | 77.0% | 0% | 1.00 | 844 | +0% | 426 / 620 | $0.052 |
| adaptive 2→6→10 | 75.3% | 24% | 1.36 | 489 | -42% | 406 / 1186 | $0.031 |
| adaptive 6→10 | 78.0% | 14% | 1.14 | 711 | -16% | 409 / 899 | $0.044 |
| oracle (upper bound) | 82.0% | 0% | 1.00 | 416 | -51% | 361 / 576 | $0.026 |

## HotpotQA · Claude Haiku 4.5 (n=300)

| Policy | Accuracy | Escalated | LLM calls / q | Input tokens / q | vs fixed d=10 tokens | LLM latency p50 / p95 ms | Answer $ / 1K (est.) |
|---|---|---|---|---|---|---|---|
| fixed d=2 | 44.0% | 0% | 1.00 | 255 | -70% | 352 / 586 | $0.330 |
| fixed d=6 | 52.3% | 0% | 1.00 | 600 | -30% | 394 / 661 | $0.716 |
| fixed d=10 | 51.7% | 0% | 1.00 | 851 | +0% | 529 / 718 | $0.998 |
| adaptive 2→6→10 | 55.0% | 41% | 1.70 | 746 | -12% | 537 / 1625 | $0.919 |
| adaptive 6→10 | 55.7% | 35% | 1.35 | 897 | +5% | 539 / 1253 | $1.071 |
| oracle (upper bound) | 58.0% | 0% | 1.00 | 562 | -34% | 438 / 616 | $0.673 |

## HotpotQA · Nova Lite (n=300)

| Policy | Accuracy | Escalated | LLM calls / q | Input tokens / q | vs fixed d=10 tokens | LLM latency p50 / p95 ms | Answer $ / 1K (est.) |
|---|---|---|---|---|---|---|---|
| fixed d=2 | 42.0% | 0% | 1.00 | 235 | -71% | 338 / 563 | $0.015 |
| fixed d=6 | 53.3% | 0% | 1.00 | 568 | -30% | 343 / 542 | $0.035 |
| fixed d=10 | 54.3% | 0% | 1.00 | 814 | +0% | 342 / 564 | $0.050 |
| adaptive 2→6→10 | 53.3% | 40% | 1.65 | 667 | -18% | 486 / 1251 | $0.042 |
| adaptive 6→10 | 55.0% | 28% | 1.28 | 791 | -3% | 397 / 853 | $0.049 |
| oracle (upper bound) | 57.3% | 0% | 1.00 | 541 | -34% | 337 / 555 | $0.034 |

## FreshQA · Claude Haiku 4.5 (n=300)

| Policy | Accuracy | Escalated | LLM calls / q | Input tokens / q | vs fixed d=10 tokens | LLM latency p50 / p95 ms | Answer $ / 1K (est.) |
|---|---|---|---|---|---|---|---|
| fixed d=2 | 46.7% | 0% | 1.00 | 251 | -70% | 527 / 824 | $0.346 |
| fixed d=6 | 54.0% | 0% | 1.00 | 601 | -28% | 560 / 892 | $0.741 |
| fixed d=10 | 55.7% | 0% | 1.00 | 830 | +0% | 404 / 772 | $0.999 |
| adaptive 2→6→10 | 54.7% | 33% | 1.55 | 644 | -22% | 550 / 2111 | $0.850 |
| adaptive 6→10 | 56.0% | 24% | 1.24 | 809 | -2% | 573 / 1500 | $1.009 |
| oracle (upper bound) | 59.0% | 0% | 1.00 | 546 | -34% | 525 / 805 | $0.685 |

## FreshQA · Nova Lite (n=300)

| Policy | Accuracy | Escalated | LLM calls / q | Input tokens / q | vs fixed d=10 tokens | LLM latency p50 / p95 ms | Answer $ / 1K (est.) |
|---|---|---|---|---|---|---|---|
| fixed d=2 | 39.7% | 0% | 1.00 | 237 | -71% | 329 / 541 | $0.015 |
| fixed d=6 | 46.3% | 0% | 1.00 | 591 | -28% | 425 / 580 | $0.037 |
| fixed d=10 | 48.0% | 0% | 1.00 | 821 | +0% | 458 / 613 | $0.050 |
| adaptive 2→6→10 | 45.3% | 41% | 1.67 | 701 | -15% | 495 / 1374 | $0.044 |
| adaptive 6→10 | 48.0% | 28% | 1.28 | 821 | +0% | 467 / 959 | $0.051 |
| oracle (upper bound) | 49.3% | 0% | 1.00 | 583 | -29% | 444 / 582 | $0.036 |

