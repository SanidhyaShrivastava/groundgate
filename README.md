# groundgate

An open, independent implementation of **Decoupled Search Grounding (DSG)**, DoorDash's MCP search gateway for LLM
agents, plus experiments on the future work the DSG paper lists.

DSG is described in Boateng, MacDonald, Kumar, Kodwani and Das, *Decoupling Search from Reasoning: A Vendor-Agnostic
Grounding Architecture for LLM Agents* (EMNLP 2026 Industry Track; [ACL Anthology](https://aclanthology.org/2026.emnlp-industry.182/),
[arXiv:2606.18947](https://arxiv.org/abs/2606.18947)), and in DoorDash's post
["How DoorDash Reduced LLM Search Costs by 98% Without Losing Accuracy"](https://careersatdoordash.com/blog/how-doordash-reduced-llm-search-costs-by-98-without-losing-accuracy/).
DSG's code isn't public, so everything here was rebuilt from the paper and the post. No DoorDash code or data is used.

## Architecture
```
 agent / LLM app
     │  MCP tool call: search(query, depth)
     ▼
 ┌─────────────────────────── groundgate gateway ────────────────────────────┐
 │ normalise query → exact cache → semantic cache (Titan embeddings)          │
 │        │ miss                                                              │
 │        ▼                                                                   │
 │ provider chain (Serper, Wikipedia, SearxNG, scrape.do; any order)          │
 │   per-provider deadline · circuit breaker · concurrency cap · pacing       │
 │        │                                                                   │
 │        ▼                                                                   │
 │ normalise to {title, url, snippet} → write caches (per-provider TTL,       │
 │ negative cache for empty results) → telemetry                              │
 └────────────────────────────────────────────────────────────────────────────┘
     │  top-k evidence
     ▼
 agent side (optional)
   groundgate.answer    adaptive depth: answer from the top 6, show more only if the model declines
   groundgate.contract  output-contract validator: check the reply's format and repair it cheaply
```

## The paper's future work, tested
The paper's conclusion proposes to *"add contract-aware validators at the boundary, and learn adaptive routing,
retrieval depth, and multi-hop strategies over the same interface."* Here is what we built for each.

The results below are for Claude Haiku 4.5 on Bedrock with Serper search and 300 questions per dataset, unless noted.
Terms like *contract*, *depth* and *replay* are defined in [docs/METHOD.md](docs/METHOD.md).

| Future-work item | What we built | Result | Status |
|---|---|---|---|
| Contract-aware validators | `groundgate.contract` checks each reply against the caller's **output contract** (default: only the answer, or exactly "I don't know"). It repairs a reply with rules first, then one Nova Micro call. | On SimpleQA and HotpotQA, violations drop to about 0% with accuracy unchanged. On FreshQA, the default contract has no way to say "your premise is false", so correct answers broke it. Adding a third reply form, `False premise: <correction>`, lifts accuracy from 54.0% to **61.0%**, both after validation (+7.0 points, 95% CI [+3.7, +10.3]). Nova Lite doesn't gain. [Details](docs/results/contract_validation.md) | Done (our interpretation, agent side) |
| Retrieval depth | `groundgate.answer`, adaptive depth: answer from the top 6 (or 2) results, and show more only if the model says "I don't know". There is one search either way. | On 150 new questions per dataset: 9–34% fewer input tokens on SimpleQA, for 1–5 points less accuracy than always using 10. No accuracy difference is significant. The offline replay looked better on the design questions, but that didn't hold. [Live](docs/results/adaptive_live.md) · [replay](docs/results/adaptive_depth.md) | Heuristic, not learned |
| Adaptive routing (provider per query) | — | — | Not started |
| Multi-hop strategies | — | Baseline only: search lifts HotpotQA far less than SimpleQA (32 → 52% vs 3 → 77%). | Next ([roadmap](ROADMAP.md)) |
| The FreshQA gap | Time-anchored FreshQA, and a date-capped provider (`serper@YYYY-MM-DD`) | Telling the model the dataset's date adds **+11.7 points** on fast-changing questions for both models, with a CI that excludes 0. Capping search to that date doesn't help. [Details](docs/results/freshqa_time_anchored.md) | Partial |

## Baseline: does the gateway behave like DSG?
Accuracy from an LLM judge (Claude Sonnet 4.6), 300 questions per dataset, Serper search.

| | No search | Depth 2 | Depth 6 | Depth 10 |
|---|---|---|---|---|
| SimpleQA, Haiku 4.5 / Nova Lite | 3.0% / 3.0%\* | 66.0% / 65.7% | 74.7% / 76.0% | 77.3% / 77.0% |
| SimpleQA, DoorDash DSG (average across three models, as reported in their blog post) | — | 78.7% | 84.9% | 85.5% |
| HotpotQA, Haiku 4.5 / Nova Lite | 32.3% / 28.0% | 44.0% / 42.0% | 52.3% / 53.3% | 51.7% / 54.3% |
| FreshQA (all questions), Haiku 4.5 / Nova Lite | 30.3% / 21.3% | 46.7% / 39.7% | 54.0% / 46.3% | 55.7% / 48.0% |

\* The prompt lets the model reply "I don't know". Without search, Haiku declines 80% of SimpleQA questions; of those
it does attempt, it gets 15% right.

- **The depth curve has a similar shape, 8–13 points lower.** Most of the gain comes from going from 2 to 6 results,
  with little from 6 to 10, as in the paper.
- **Multi-hop gains are modest,** as the paper found.
- **A weak provider sinks accuracy.** On SimpleQA with Haiku, Wikipedia search snippets score 6% against 77% for
  Serper.
- **Nova Lite matches Haiku on SimpleQA and HotpotQA** at about 5% of the LLM token cost. It does not on FreshQA
  (48.0% vs 55.7%).
- **Search-Induced Verbosity (the paper's term) shows up mostly in refusals.** On HotpotQA at depth 10, 17% of
  Haiku's refusals add an explanation, while 3% of its answers break the format. The paper calls this verbosity "the
  most consequential open problem we surface". DoorDash saw Claude Sonnet 4 break "answer only" 78.1% of the time
  with native search.
- **The cache works.** Replaying the same 300 queries, the exact cache serves 99.7% of them in about 0.1 ms at the
  search layer, against a 1.2 s median cold.

Per-dataset details: [SimpleQA](docs/results/simpleqa.md) · [HotpotQA](docs/results/hotpotqa.md) ·
[FreshQA](docs/results/freshqa.md).

## Limitations
Read these before comparing anything here with the paper.

- **Different models and judge.** We used Claude Haiku 4.5 and Nova Lite, judged by Claude Sonnet 4.6. The paper
  used GPT-4o / 4o-mini, Gemini 2.5 Flash / Pro and Claude Sonnet 4, judged by GPT-4.1.
- **One provider in the main results.** We used Serper; the paper compared five. **No native-search baseline:** it
  needs cloud permissions this project doesn't use. So neither the 98% cost headline nor the native-vs-DSG accuracy
  comparison is reproduced.
- **Costs are LLM tokens only.** Search is reported in Serper credits, not dollars.
- **Smaller samples.** We used 300 questions per dataset, one sample; the paper used SimpleQA 1,000, HotpotQA 1,000
  and FreshQA 500. Expect
  about ±5 points of noise on a single figure. Comparisons on the same questions use paired 95% intervals. Some
  results are offline replays of saved answers ([METHOD.md](docs/METHOD.md)).
- **Some features are tested only by unit tests.** The semantic cache was off in every evaluation, and every
  evaluation used a single provider, so fallback and the circuit breaker are covered by unit tests only.
- **The judge is an LLM.** An LLM-assisted spot-check of 30 verdicts found no disagreements, but there was no human
  audit.
- **FreshQA's gold answers date from April 2026,** and these runs were made in December 2026. See the
  [time-anchored page](docs/results/freshqa_time_anchored.md).

## Reproduce
```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest -q          # offline unit tests; no keys needed
scripts/get_data.sh                    # SimpleQA, HotpotQA and FreshQA into data/raw/

# MCP server over stdio. Wikipedia and the hash embedder need no keys or AWS.
GROUNDGATE_PROVIDERS=wikipedia GROUNDGATE_EMBEDDER=hash .venv/bin/python -m groundgate.mcp_server
```

The evaluations need AWS Bedrock access (us-east-1) and a Serper key (see the secrets section below). Each config is
resumable and writes `results/summary.md`:

| Result page | Command | Serper credits | Bedrock (est.) |
|---|---|---|---|
| SimpleQA | `.venv/bin/python -I eval/run.py eval/configs/simpleqa_main.json` | ~300 | ~$3.40 |
| HotpotQA | `… eval/run.py eval/configs/hotpotqa_main.json` | ~300 | ~$2.40 |
| FreshQA | `… eval/run.py eval/configs/freshqa_main.json` | ~300 | ~$2.50 |
| Contract validation | `… eval/run.py eval/configs/premise_contract.json`, then `… eval/contract_eval.py` | 0 (reuses the caches above) | ~$2.70 |
| Adaptive depth | `… eval/simulate_routing.py` (replay); `… eval/run.py eval/configs/adaptive_live.json`, then `… eval/simulate_routing.py --live` | ~300 | ~$3.40 |
| Time-anchored FreshQA | `… eval/run.py eval/configs/freshqa_asof.json`, then `… eval/freshqa_breakdown.py` | ~300 | ~$2.00 |

Serper spend is capped at 300 calls per run (`GROUNDGATE_SERPER_MAX_CALLS`) and 2,000 in total through a local
ledger (`GROUNDGATE_SERPER_TOTAL_CAP`). Raise either deliberately.

## Layout
```
src/groundgate/
  gateway.py  cache.py  embeddings.py  telemetry.py  mcp_server.py
  providers/                 serper · wikipedia · searxng · scrapedo
  answer.py                  adaptive depth (+ optional contract validator)
  contract.py                output contracts and the validator
  evals/                     datasets · llm (Bedrock) · grading · runner · report
eval/                        run.py + configs/, contract_eval.py, simulate_routing.py, freshqa_breakdown.py, prices.json
docs/                        METHOD.md, results/
tests/                       offline unit tests
```

## Secrets
No credentials are stored in this repo. Each one is read at runtime from outside the project:

| Secret | Where it is read from |
|---|---|
| Serper API key | `~/.config/serper/key` (mode 600), or env `SERPER_KEY_FILE` |
| scrape.do token | `~/.config/scrapedo/token` (mode 600) |
| SearxNG secret | `~/.config/groundgate/searxng.env` (created by `scripts/searxng.sh`) |
| AWS Bedrock | your normal AWS credential chain |

`scripts/scan_secrets.sh` checks the working tree and the git history for your secrets' exact values and for common
credential patterns. Use `--staged` to run it as a pre-commit hook.

## License and citation
The code is under the MIT license (see [LICENSE](LICENSE)). The datasets are downloaded from their sources, keep their
own licenses, and are not redistributed here.

If you use this, please cite the DSG paper:
```bibtex
@inproceedings{boateng-etal-2026-decoupling,
  title     = {Decoupling Search from Reasoning: A Vendor-Agnostic Grounding Architecture for {LLM} Agents},
  author    = {Boateng, Emmanuel Aboah and MacDonald, Kyle and Kumar, Amardeep and Kodwani, Siddharth and Das, Sudeep},
  booktitle = {Proceedings of the 2026 Conference on Empirical Methods in Natural Language Processing: Industry Track},
  year      = {2026},
  address   = {Budapest, Hungary},
  publisher = {Association for Computational Linguistics},
  pages     = {3079--3094},
  url       = {https://aclanthology.org/2026.emnlp-industry.182/}
}
```
