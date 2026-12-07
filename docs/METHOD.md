# Method and glossary

Every results page uses the terms below. The code that implements each one is named in brackets.

## Data and samples
| Dataset | Source | What we use |
|---|---|---|
| SimpleQA | OpenAI simple-evals test set (4,326 questions) | 300 questions |
| HotpotQA | Dev set, distractor config, first 500 rows | 300 questions. **Questions only:** the provided paragraphs are not given to the model, and evidence comes from search |
| FreshQA | 2026-04-21 release, TEST split | 300 questions, tagged never-, slow- or fast-changing; 77 have a false premise |

`scripts/get_data.sh` downloads all three into `data/raw/`. They are not redistributed here.

- **Seed 7:** a fixed random sample of 300 questions per dataset (`random.Random(7).sample`). Every main run uses
  it, so all runs on a dataset are compared on the same questions.
- **Seed 11:** a separate sample of 150 questions per dataset, drawn only from questions *not* in the seed-7 sample.
  It is used once, for the live check of adaptive depth, so that check is on questions the policies were not designed on.

## Models and prompts
- **Answering models** (AWS Bedrock, us-east-1, temperature 0): Claude Haiku 4.5 and Amazon Nova Lite.
- **Judge:** Claude Sonnet 4.6. It uses the SimpleQA grading scheme and gives one verdict per reply: *correct*,
  *incorrect* or *not attempted*. On FreshQA it is told when a question has a false premise, and a reply must point
  the premise out to be correct. That follows FreshQA's protocol. [`evals/grading.py`]
- **Validator's extraction model:** Amazon Nova Micro. [`contract.py`]
- **Answer prompt** (system), used for every run unless a page says otherwise:
  > You answer factual questions. Use the evidence if it is relevant; you may also use your own knowledge. Reply with
  > only the answer: a few words, no explanation, no preamble. If you cannot answer, reply exactly: I don't know
- **Evidence** is given to the model as one line per result: `[rank] title: snippet (url)`.

## Terms
- **Provider.**
  - *Serper:* Google organic results via serper.dev, without the answer box.
  - *Wikipedia:* MediaWiki full-text search snippets.
  - Both sit behind the same gateway interface. [`providers/`]
- **Depth *k*** ("depth 10", "d10", "10 results"): the model sees the top *k* results. Each question is searched once
  at depth 10. Depth 6 and depth 2 use the top 6 or top 2 of that same cached response, so depths differ only in how
  much evidence the model sees.
- **No search** ("closed" in run IDs): no evidence; the model answers from its own knowledge.
- **Accuracy:** the share of *all* questions judged correct. **Correct when attempted:** correct ÷ (correct +
  incorrect).
- **Refusal:** a reply that declines to answer. That is exactly "I don't know", "I don't know" followed by an
  explanation, or a sentence-long refusal such as "I cannot determine this from the evidence".
- **Output contract:** the reply format the caller asked for. [`contract.py`]
  - *Default:* only the answer (one line, at most 15 words, no preamble), or exactly "I don't know".
  - *Premise-aware:* adds a third reply, `False premise: <correction>`.
  - A **violation** is a reply that breaks the contract. Rates use one of three denominators, and each table says
    which: attempted *answers*, *refusals*, or *all replies*.
- **Adaptive depth** ("adaptive 6→10", "adaptive 2→6→10"): first answer from the top 6 (or 2) results. If the model
  declines, answer again with more results from the *same* search response. This adds LLM calls, never search calls.
  [`answer.py`]
- **Replay:** working out what a policy would have done from the saved fixed-depth answers, instead of calling the
  model again. It works because the depth-*k* evidence is identical in both cases.
- **95% interval (CI):** a paired bootstrap of the accuracy difference between two runs on the same questions
  (questions resampled 4,000 times).
- **Sampling noise:** a single accuracy figure on 300 questions has a 95% margin of about ±5 points; on 150, about
  ±7. Paired comparisons on the same questions are tighter.
- **Costs:**
  - *LLM cost* is estimated from exact token counts and AWS on-demand prices for us-east-1 (`eval/prices.json`,
    taken from the AWS Price List API on 2026-12-06).
  - *Search cost* is reported in Serper credits (one per uncached query), not dollars, so it can't be compared
    with DoorDash's search $/1K.
- **Cache hit rate:** exact-cache hits only. The semantic cache is implemented and tested, but was off in every
  evaluation.

## Run IDs
Run IDs in `results/runs/` follow `<dataset>-<setting>-<model>`:

| Part | Values |
|---|---|
| dataset | `sqa` SimpleQA, `hqa` HotpotQA, `fqa` FreshQA. `sqa11` / `hqa11` are the seed-11 fresh samples |
| setting | `closed` = no search; `serper-d10` = Serper depth 10; `wiki-d6` = Wikipedia depth 6; `adapt-6-10` = adaptive 6→10; `premise-serper-d10` = premise-aware contract; `asof-*` / `date-*` = time-anchored FreshQA variants |
| model | `haiku` Claude Haiku 4.5, `novalite` Nova Lite |

## Differences from the paper
| | Paper (DoorDash) | Here |
|---|---|---|
| Models | GPT-4o, GPT-4o-mini, Gemini 2.5 Flash / Pro, Claude Sonnet 4 | Claude Haiku 4.5, Nova Lite |
| Judge | GPT-4.1 (SimpleQA, FreshQA); EM/F1 (HotpotQA) | Claude Sonnet 4.6; plus EM/F1 on HotpotQA |
| Providers | BrightData, Serper, Firecrawl, Exa, Tavily, and native search | Serper (plus Wikipedia on SimpleQA); no native search |
| Sizes | SimpleQA 1,000; FreshQA 500; HotpotQA 1,000 | 300 each, plus 150 fresh questions for the live check |
| Internal data | QIU retail and tail sets | none |
