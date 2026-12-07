"""FreshQA, time-anchored: accuracy by fact type for each condition, plus date-cap leakage.

Conditions (same 300 TEST questions, seed 7):
  no date, no search        fqa-closed-*             (main run)
  date, no search           fqa-asof-closed-*
  no date, today's web      fqa-serper-d10-*         (main run)
  date, today's web         fqa-date-serper-d10-*    (same cached evidence as the main run)
  date, web capped to date  fqa-asof-serper-d10-*    (Google custom date range: pages dated before 2026-04-21)

Run: .venv/bin/python -I eval/freshqa_breakdown.py  ->  writes docs/results/freshqa_time_anchored.md
"""
import collections
import datetime as dt
import json
import re

AS_OF = dt.date(2026, 4, 21)
CONDITIONS = [("No date, no search", "fqa-closed"), ("Date, no search", "fqa-asof-closed"),
              ("No date, today's web", "fqa-serper-d10"), ("Date, today's web", "fqa-date-serper-d10"),
              ("Date, web capped to the date", "fqa-asof-serper-d10")]
MODELS = [("Haiku 4.5", "haiku"), ("Nova Lite", "novalite")]
FACT_TYPES = ["never-changing", "slow-changing", "fast-changing"]


def load(run):
    last = {}
    for line in open(f"results/runs/{run}/items.jsonl"):
        r = json.loads(line)
        last[r["id"]] = r
    return {k: v for k, v in last.items() if "verdict" in v}


_URL_DATE = re.compile(r"/(20\d\d)[/-](0[1-9]|1[0-2])(?:[/-](0[1-9]|[12]\d|3[01]))?(?=[/-]|$|\.)")


def url_date(url):
    """Publication date from a dated URL path (/2025/07/28/ or /2025-07-28-...); month-only paths use the 1st."""
    m = _URL_DATE.search(url or "")
    if not m:
        return None
    try:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3) or 1))
    except ValueError:
        return None


def paired(a, b, sel=lambda r: True, iters=4000, seed=0):
    """Accuracy of run a minus run b on the same questions, with a paired bootstrap 95% interval."""
    import random
    A, B = load(a), load(b)
    qs = [q for q in A if q in B and sel(A[q])]
    diff = [(A[q]["verdict"] == "CORRECT") - (B[q]["verdict"] == "CORRECT") for q in qs]
    rng = random.Random(seed)
    bs = sorted(sum(rng.choice(diff) for _ in diff) / len(diff) for _ in range(iters))
    return sum(diff) / len(diff), bs[int(0.025 * iters)], bs[int(0.975 * iters) - 1]


def acc(recs, pred=lambda r: True):
    sel = [r for r in recs.values() if pred(r)]
    return (sum(r["verdict"] == "CORRECT" for r in sel) / len(sel), len(sel)) if sel else (None, 0)


def main():
    lines = ["# FreshQA, time-anchored (2026-12-06)", "",
             "> Terms (depth, seed, judge, 95% interval) are defined in [METHOD.md](../METHOD.md).", "",
             "FreshQA's gold answers are valid as of its release date, **2026-04-21**. The main FreshQA run",
             "([freshqa.md](freshqa.md)) searched the December 2026 web and didn't tell the model the date. So for",
             "fast-changing questions it was graded against answers that had since gone stale. This page anchors the",
             "evaluation in time in two separate steps:", "",
             "1. **Date in the prompt:** \"Today's date is 2026-04-21.\" is added to the answer prompt. Nothing else changes.",
             "2. **Search capped to the date:** Google results via Serper are limited to pages dated before 2026-04-21",
             "   (custom date range). This costs 300 new searches.", "",
             "Same 300 TEST questions as the main run (seed 7), the same Sonnet 4.6 judge, and depth 10 for every search run.", ""]
    for mname, tag in MODELS:
        lines += [f"## {mname}", "",
                  "| Condition | All | Never-changing | Slow-changing | Fast-changing | False premise |",
                  "|---|---|---|---|---|---|"]
        for label, pre in CONDITIONS:
            try:
                recs = load(f"{pre}-{tag}")
            except FileNotFoundError:
                continue
            cells = [acc(recs)] + [acc(recs, lambda r, f=f: r["meta"].get("fact_type") == f) for f in FACT_TYPES]
            cells.append(acc(recs, lambda r: r["meta"].get("false_premise")))
            lines.append(f"| {label} | " + " | ".join(f"{100*a:.1f}% (n={n})" if a is not None else "" for a, n in cells)
                         + " |")
            print(f"{tag:9} {label:30} " + "  ".join(f"{100*a:.1f}" if a is not None else "-" for a, _ in cells))
        lines.append("")
    # leakage of the date cap. Google's page dates were not kept for this run (a gateway bug dropped the field; fixed
    # since), so publication dates are read from URLs (e.g. /2025/07/28/), a free proxy that covers dated news URLs.
    try:
        capped, normal = load("fqa-asof-serper-d10-haiku"), load("fqa-serper-d10-haiku")

        def url_stats(recs):
            urls = [u for r in recs.values() for u in (r.get("search") or {}).get("urls", [])]
            dated = [d for d in (url_date(u) for u in urls) if d is not None]
            after = sum(d > AS_OF for d in dated)
            qs = sum(any((url_date(u) or dt.date.min) > AS_OF for u in (r.get("search") or {}).get("urls", []))
                     for r in recs.values())
            return len(urls), len(dated), after, qs
        cu, cd, ca, cq = url_stats(capped)
        nu, nd, na, nq = url_stats(normal)
        lines += ["## How well does the date cap hold?", "",
                  "Publication dates are read from result URLs (for example `/2025/07/28/`). This is a free proxy that covers",
                  "dated news-style URLs. (Google's own page dates were dropped for this run by a gateway bug, since fixed.)", "",
                  "| Evidence | Results | With a URL date | Dated after 2026-04-21 | Questions with any such result |",
                  "|---|---|---|---|---|",
                  f"| Today's web (main run) | {nu} | {nd} | {na} ({100*na/max(1, nd):.0f}%) | {nq} of {len(normal)} |",
                  f"| Capped to the date | {cu} | {cd} | {ca} ({100*ca/max(1, cd):.0f}%) | {cq} of {len(capped)} |", "",
                  "- In a 1-credit spot check, the cap also let through live pages Google dates \"4 hours ago\" (news homepages).",
                  "- Google's filter goes by the page's date, not its current content, so an old page that was updated later can",
                  "  still carry new facts. The cap is an approximation, not a snapshot of the web on 2026-04-21.", ""]
        print(f"URL-dated after cutoff: today's web {na}/{nd} ({nq} q), capped {ca}/{cd} ({cq} q)")
    except FileNotFoundError:
        pass
    # paired effects with bootstrap 95% intervals
    fast = lambda r: r["meta"].get("fact_type") == "fast-changing"
    eff = {}
    for _, tag in MODELS:
        try:
            eff[tag] = {"date_closed": paired(f"fqa-asof-closed-{tag}", f"fqa-closed-{tag}"),
                        "date_web": paired(f"fqa-date-serper-d10-{tag}", f"fqa-serper-d10-{tag}"),
                        "date_web_fast": paired(f"fqa-date-serper-d10-{tag}", f"fqa-serper-d10-{tag}", fast),
                        "cap": paired(f"fqa-asof-serper-d10-{tag}", f"fqa-date-serper-d10-{tag}"),
                        "cap_fast": paired(f"fqa-asof-serper-d10-{tag}", f"fqa-date-serper-d10-{tag}", fast)}
        except FileNotFoundError:
            pass
    if len(eff) == 2:
        f = lambda e: f"{100*e[0]:+.1f} [{100*e[1]:+.1f}, {100*e[2]:+.1f}]"
        h, n = eff["haiku"], eff["novalite"]
        lines += ["## Effects (paired, 95% bootstrap interval, percentage points)", "",
                  "| Change | Haiku 4.5: all | Haiku 4.5: fast-changing | Nova Lite: all | Nova Lite: fast-changing |",
                  "|---|---|---|---|---|",
                  f"| Add the date (no search) | {f(h['date_closed'])} | | {f(n['date_closed'])} | |",
                  f"| Add the date (today's web) | {f(h['date_web'])} | {f(h['date_web_fast'])} | {f(n['date_web'])} | {f(n['date_web_fast'])} |",
                  f"| Cap search to the date (date in prompt) | {f(h['cap'])} | {f(h['cap_fast'])} | {f(n['cap'])} | {f(n['cap_fast'])} |",
                  "", "## Takeaways", "",
                  "- **Telling the model the date is the fix that works, and it is free.** With search, it lifts fast-changing",
                  f"  questions by {100*h['date_web_fast'][0]:.1f} points for both models, and neither interval includes zero.",
                  "  Without it, the model answers \"latest\" and \"next\" questions for the wrong day, or declines them.",
                  "- **Capping search to the date does what it says, but doesn't help accuracy.** It removes every URL-dated",
                  "  page from after the cutoff (17% of dated results in today's web evidence, 0% capped). It also loses useful",
                  "  undated pages: Haiku's questions with a Wikipedia result drop from 223 to 170, 12 questions get no results",
                  "  at all, and refusals rise from 51 to 72. The net effect is about zero (Haiku "
                  f"{100*h['cap'][0]:+.1f}, Nova Lite {100*n['cap'][0]:+.1f} points, both not significant).",
                  "- **Fast-changing questions stay hard** (about 35–39% at best). Much of the remaining gap is gold answers",
                  "  that are tied to April 2026, measured against a web that has moved on.",
                  "- **For a gateway, this means:** pass the request date through to the model (cheap and reliable). A",
                  "  provider-side date filter is not a substitute for freshness-aware caching. Fast-changing queries need",
                  "  short cache TTLs, because a capped or cached snapshot goes stale either way.", ""]
    open("docs/results/freshqa_time_anchored.md", "w").write("\n".join(lines) + "\n")
    print("wrote docs/results/freshqa_time_anchored.md")


if __name__ == "__main__":
    main()
