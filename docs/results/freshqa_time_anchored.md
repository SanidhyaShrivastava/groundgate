# FreshQA, time-anchored (2026-12-06)

> Terms (depth, seed, judge, 95% interval) are defined in [METHOD.md](../METHOD.md).

FreshQA's gold answers are valid as of its release date, **2026-04-21**. The main FreshQA run
([freshqa.md](freshqa.md)) searched the December 2026 web and didn't tell the model the date. So for
fast-changing questions it was graded against answers that had since gone stale. This page anchors the
evaluation in time in two separate steps:

1. **Date in the prompt:** "Today's date is 2026-04-21." is added to the answer prompt. Nothing else changes.
2. **Search capped to the date:** Google results via Serper are limited to pages dated before 2026-04-21
   (custom date range). This costs 300 new searches.

Same 300 TEST questions as the main run (seed 7), the same Sonnet 4.6 judge, and depth 10 for every search run.

## Haiku 4.5

| Condition | All | Never-changing | Slow-changing | Fast-changing | False premise |
|---|---|---|---|---|---|
| No date, no search | 30.3% (n=300) | 48.7% (n=117) | 30.2% (n=106) | 2.6% (n=77) | 11.7% (n=77) |
| Date, no search | 36.0% (n=300) | 53.0% (n=117) | 33.0% (n=106) | 14.3% (n=77) | 16.9% (n=77) |
| No date, today's web | 55.7% (n=300) | 76.9% (n=117) | 52.8% (n=106) | 27.3% (n=77) | 28.6% (n=77) |
| Date, today's web | 57.3% (n=300) | 76.1% (n=117) | 50.0% (n=106) | 39.0% (n=77) | 26.0% (n=77) |
| Date, web capped to the date | 55.0% (n=300) | 69.2% (n=117) | 53.8% (n=106) | 35.1% (n=77) | 23.4% (n=77) |

## Nova Lite

| Condition | All | Never-changing | Slow-changing | Fast-changing | False premise |
|---|---|---|---|---|---|
| No date, no search | 21.3% (n=300) | 39.3% (n=117) | 14.2% (n=106) | 3.9% (n=77) | 1.3% (n=77) |
| Date, no search | 22.7% (n=300) | 39.3% (n=117) | 15.1% (n=106) | 7.8% (n=77) | 0.0% (n=77) |
| No date, today's web | 48.0% (n=300) | 63.2% (n=117) | 48.1% (n=106) | 24.7% (n=77) | 3.9% (n=77) |
| Date, today's web | 51.0% (n=300) | 64.1% (n=117) | 47.2% (n=106) | 36.4% (n=77) | 3.9% (n=77) |
| Date, web capped to the date | 50.0% (n=300) | 59.8% (n=117) | 49.1% (n=106) | 36.4% (n=77) | 3.9% (n=77) |

## How well does the date cap hold?

Publication dates are read from result URLs (for example `/2025/07/28/`). This is a free proxy that covers
dated news-style URLs. (Google's own page dates were dropped for this run by a gateway bug, since fixed.)

| Evidence | Results | With a URL date | Dated after 2026-04-21 | Questions with any such result |
|---|---|---|---|---|
| Today's web (main run) | 2576 | 126 | 22 (17%) | 17 of 300 |
| Capped to the date | 2783 | 193 | 0 (0%) | 0 of 300 |

- In a 1-credit spot check, the cap also let through live pages Google dates "4 hours ago" (news homepages).
- Google's filter goes by the page's date, not its current content, so an old page that was updated later can
  still carry new facts. The cap is an approximation, not a snapshot of the web on 2026-04-21.

## Effects (paired, 95% bootstrap interval, percentage points)

| Change | Haiku 4.5: all | Haiku 4.5: fast-changing | Nova Lite: all | Nova Lite: fast-changing |
|---|---|---|---|---|
| Add the date (no search) | +5.7 [+2.7, +8.7] | | +1.3 [-1.7, +4.3] | |
| Add the date (today's web) | +1.7 [-1.0, +4.7] | +11.7 [+3.9, +20.8] | +3.0 [+0.7, +5.3] | +11.7 [+5.2, +19.5] |
| Cap search to the date (date in prompt) | -2.3 [-6.7, +2.3] | -3.9 [-14.3, +6.5] | -1.0 [-5.3, +3.3] | +0.0 [-10.4, +11.7] |

## Takeaways

- **Telling the model the date is the fix that works, and it is free.** With search, it lifts fast-changing
  questions by 11.7 points for both models, and neither interval includes zero.
  Without it, the model answers "latest" and "next" questions for the wrong day, or declines them.
- **Capping search to the date does what it says, but doesn't help accuracy.** It removes every URL-dated
  page from after the cutoff (17% of dated results in today's web evidence, 0% capped). It also loses useful
  undated pages: Haiku's questions with a Wikipedia result drop from 223 to 170, 12 questions get no results
  at all, and refusals rise from 51 to 72. The net effect is about zero (Haiku -2.3, Nova Lite -1.0 points, both not significant).
- **Fast-changing questions stay hard** (about 35–39% at best). Much of the remaining gap is gold answers
  that are tied to April 2026, measured against a web that has moved on.
- **For a gateway, this means:** pass the request date through to the model (cheap and reliable). A
  provider-side date filter is not a substitute for freshness-aware caching. Fast-changing queries need
  short cache TTLs, because a capped or cached snapshot goes stale either way.

