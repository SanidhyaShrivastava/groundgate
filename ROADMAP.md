# Roadmap

## Done
- **Gateway core.** MCP `search` tool; Serper, Wikipedia, SearxNG and scrape.do providers; exact cache and
  Titan-embedding semantic cache with per-provider TTLs and negative caching; fallback with per-provider deadlines,
  circuit breakers, concurrency caps and pacing; per-request telemetry.
- **Evaluation like the paper's.** SimpleQA, HotpotQA and FreshQA at 300 questions each, with no search and with
  depth 2 / 6 / 10, on two Bedrock models, an LLM judge and EM/F1. Results:
  [SimpleQA](docs/results/simpleqa.md) · [HotpotQA](docs/results/hotpotqa.md) · [FreshQA](docs/results/freshqa.md).
- **Contract-aware validation** (paper: "add contract-aware validators at the boundary").
  [Results](docs/results/contract_validation.md).
- **Adaptive retrieval depth, heuristic version** (paper: "learn … retrieval depth"). Escalate-on-refusal was tested
  in an offline replay and live on fresh questions. [Replay](docs/results/adaptive_depth.md) ·
  [live](docs/results/adaptive_live.md).
- **Time-anchored FreshQA** (the paper's FreshQA gap). [Results](docs/results/freshqa_time_anchored.md).

## Next
1. **Iterative multi-hop retrieval** (paper: "learn … multi-hop strategies"; "tighter iterative loops with planning,
   reflection, and repeated evidence acquisition"). The plan is a decompose → search → read → follow-up-search loop
   over the same MCP interface, measured on HotpotQA against single-shot depth 10.
2. **Freshness-aware caching.** Classify each query as never-, slow- or fast-changing, and set the cache TTL
   (`max_age_s`) from that, scored against FreshQA's labels.
3. **Learned routing** (paper: "learn adaptive routing"). This means choosing depth *and provider* per query from
   logged features, instead of the refusal heuristic. It needs a second production-grade provider in the evaluation.
4. **Publish per-item predictions** as a release artifact, so results can be inspected without re-running.

## Not planned
- **A native-search baseline** (model-provider web search). It needs cloud permissions this project doesn't use.
