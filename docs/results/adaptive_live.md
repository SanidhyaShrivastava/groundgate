# Adaptive depth: live check on fresh questions (2026-12-06)

The [offline replay](adaptive_depth.md) picked its policies on the seed-7 questions, so its numbers could be
flattering. This page runs the policies **live**, as a real feature (`groundgate.answer.GroundedAnswerer`),
on **150 new questions per dataset**. They are sampled with seed 11 from the pool that excludes every
seed-7 question. The model and judge are unchanged (Sonnet 4.6).

Each question is searched once at depth 10 (one Serper credit). The adaptive policies answer from the top-k
slice of that same response and move up the ladder only when the model declines.

"Replay" applies the same policy offline to the fixed-depth runs on these fresh questions. "Agree" is the
share of questions where the live run's final answer is word-for-word the one the replay predicts.

Δ vs d=10 is the accuracy difference from fixed depth 10 on the same questions, with a paired bootstrap 95%
interval (4,000 resamples). Contract violations are the share of all replies that break the output contract.
Terms are defined in [METHOD.md](../METHOD.md).

## SimpleQA · Claude Haiku 4.5 (n=150 fresh questions)

| Policy | Accuracy | Δ vs d=10 (95% CI) | Escalated | LLM calls / q | Input tokens / q (vs d=10) | LLM latency p50 / p95 ms | Contract violations | Answer $ / 1K (est.) | Replay accuracy (agree) |
|---|---|---|---|---|---|---|---|---|---|
| fixed d=2 | 61.3% | -8.0 [-13.3, -3.3] | 0% | 1.00 | 266 (-70%) | 513 / 580 | 1.3% | $0.340 |  |
| fixed d=6 | 67.3% | -2.0 [-4.7, +0.0] | 0% | 1.00 | 631 (-30%) | 544 / 609 | 2.0% | $0.745 |  |
| fixed d=10 | 69.3% | — | 0% | 1.00 | 896 (+0%) | 566 / 669 | 2.7% | $1.037 |  |
| adaptive 6→10 | 68.0% | -1.3 [-3.3, +0.0] | 20% | 1.20 | 815 (-9%) | 535 / 1118 | 2.0% | $0.960 | 68.0% (100%) |
| adaptive 2→6→10 | 67.3% | -2.0 [-5.3, +1.3] | 29% | 1.47 | 614 (-31%) | 521 / 1607 | 1.3% | $0.746 | 67.3% (100%) |

## SimpleQA · Nova Lite (n=150 fresh questions)

| Policy | Accuracy | Δ vs d=10 (95% CI) | Escalated | LLM calls / q | Input tokens / q (vs d=10) | LLM latency p50 / p95 ms | Contract violations | Answer $ / 1K (est.) | Replay accuracy (agree) |
|---|---|---|---|---|---|---|---|---|---|
| fixed d=2 | 59.3% | -10.7 [-16.7, -4.7] | 0% | 1.00 | 248 (-71%) | 318 / 545 | 0.0% | $0.016 |  |
| fixed d=6 | 68.0% | -2.0 [-4.7, +0.7] | 0% | 1.00 | 606 (-30%) | 338 / 557 | 0.0% | $0.038 |  |
| fixed d=10 | 70.0% | — | 0% | 1.00 | 863 (+0%) | 380 / 564 | 0.0% | $0.053 |  |
| adaptive 6→10 | 68.7% | -1.3 [-4.0, +1.3] | 17% | 1.17 | 758 (-12%) | 357 / 775 | 0.0% | $0.047 | 68.7% (99%) |
| adaptive 2→6→10 | 65.3% | -4.7 [-9.3, +0.0] | 28% | 1.44 | 569 (-34%) | 430 / 1054 | 0.0% | $0.036 | 65.3% (100%) |

## HotpotQA · Claude Haiku 4.5 (n=150 fresh questions)

| Policy | Accuracy | Δ vs d=10 (95% CI) | Escalated | LLM calls / q | Input tokens / q (vs d=10) | LLM latency p50 / p95 ms | Contract violations | Answer $ / 1K (est.) | Replay accuracy (agree) |
|---|---|---|---|---|---|---|---|---|---|
| fixed d=2 | 45.3% | -6.0 [-12.0, +0.0] | 0% | 1.00 | 251 (-71%) | 350 / 561 | 5.3% | $0.329 |  |
| fixed d=6 | 47.3% | -4.0 [-8.7, +0.7] | 0% | 1.00 | 600 (-30%) | 373 / 640 | 8.0% | $0.721 |  |
| fixed d=10 | 51.3% | — | 0% | 1.00 | 852 (+0%) | 389 / 682 | 9.3% | $1.006 |  |
| adaptive 6→10 | 52.7% | +1.3 [-2.0, +4.7] | 41% | 1.41 | 965 (+13%) | 507 / 1173 | 10.7% | $1.160 | 52.7% (100%) |
| adaptive 2→6→10 | 54.7% | +3.3 [-1.3, +8.7] | 43% | 1.79 | 832 (-2%) | 506 / 1495 | 10.7% | $1.034 | 54.7% (100%) |

## HotpotQA · Nova Lite (n=150 fresh questions)

| Policy | Accuracy | Δ vs d=10 (95% CI) | Escalated | LLM calls / q | Input tokens / q (vs d=10) | LLM latency p50 / p95 ms | Contract violations | Answer $ / 1K (est.) | Replay accuracy (agree) |
|---|---|---|---|---|---|---|---|---|---|
| fixed d=2 | 44.7% | -7.3 [-13.3, -1.3] | 0% | 1.00 | 234 (-72%) | 284 / 473 | 0.0% | $0.015 |  |
| fixed d=6 | 49.3% | -2.7 [-6.7, +1.3] | 0% | 1.00 | 576 (-30%) | 298 / 480 | 0.0% | $0.036 |  |
| fixed d=10 | 52.0% | — | 0% | 1.00 | 824 (+0%) | 313 / 485 | 0.0% | $0.051 |  |
| adaptive 6→10 | 51.3% | -0.7 [-4.7, +3.3] | 29% | 1.29 | 833 (+1%) | 318 / 725 | 0.0% | $0.052 | 50.7% (98%) |
| adaptive 2→6→10 | 52.7% | +0.7 [-4.0, +6.0] | 43% | 1.70 | 716 (-13%) | 377 / 935 | 0.0% | $0.045 | 52.0% (98%) |

## Takeaways

- **The replay is near-exact.** The live runs make the decisions the offline replay predicts: identical final
  answers on 100% of questions for Haiku 4.5 and 98–99% for Nova Lite, which is not fully deterministic even at
  temperature 0. For policies whose every step is a logged fixed-depth answer, replay is a cheap, reliable
  way to evaluate them.
- **The seed-7 gains did not replicate on fresh questions.** On these 150 new questions per dataset, every
  adaptive policy is within 5 points of fixed depth 10, and every paired 95% interval includes zero (two end
  exactly at zero, so those losses are borderline). On seed 7,
  adaptive 6→10 looked slightly *better* than depth 10. Here it is 1.3 points worse on SimpleQA, for both
  models.
- **What it reliably buys is tokens.** On SimpleQA, adaptive 6→10 cuts input tokens by 9–12% and 2→6→10 by
  31–34%, for 1–5 points of accuracy. On HotpotQA the models decline more often (escalation in 29–43% of
  questions), so the savings shrink or turn into extra cost.
- **It costs tail latency.** Escalated questions make two or three LLM calls, so p95 LLM latency rises
  1.4–2.4×, while the median barely moves.
- **Verdict:** escalate-on-refusal is a cost dial, not a free accuracy win. Use adaptive 6→10 when tokens matter and
  about 1 point of accuracy is acceptable. A refusal is a weak routing signal: it can't catch confidently wrong
  answers, which is where the oracle's headroom is.

