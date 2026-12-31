# Nordic Filings Agent

An AI agent that answers questions about Finnish listed companies' annual reports and names its source, plus a benchmark that measures how often it is right. A wrong figure stated with confidence is worse than no answer, so the benchmark also asks questions that have no answer. It compares two setups: a model using tools to look up prepared figures, and the same model reading the report text.

## Results in short

![Correct answers out of 50. With tools: 50 before the instructions changed, 48 after. Report text without tools: 41 before, 50 after.](results/chart.svg)

**Both setups found the right figures. The mistakes were in how the answer was filled in, and one change to the instructions was enough for the setup without tools to catch up.**

- **Before the change**, the model without tools read every figure correctly, but gave 9 of 50 in the wrong scale: 579.5 euros instead of 579.5 million.
- **After the change**, those mistakes were gone, but the setup with tools got 2 questions wrong that it had right before.
- **All 15 questions without an answer** got "not found" in every run.

Each version was run once, with Claude Haiku 5.5. More in [Results](#results) and [Limitations](#limitations).

## How the parts connect

```mermaid
flowchart LR
    reports["Annual reports<br/>filings.xbrl.org"] --> pipeline["Data pipeline"]
    pipeline --> database[("Database")]
    database --> server["MCP server<br/>four read-only tools"]
    server <--> agent["Agent<br/>Claude Haiku 5.5"]
    pdf["Report PDFs<br/>20 pages of text"] --> agent
    agent --> grading["Grading<br/>plain code"]
    key["Answers from<br/>hand-checked figures"] --> grading
    grading --> results["Results"]
```

The agent gets either the tools or the text, never both.

- **Data:** KONE, Kesko and Neste, for 2024 and 2025, from [filings.xbrl.org](https://filings.xbrl.org), a public index of European companies' digital annual reports.
- **Hand check:** all 42 figures (seven per company and year, each from that year's own report) were checked by hand against the published reports, and all match. They are in `benchmark/hand_checked.csv`, separate from the database.

## Run the data pipeline

You need [uv](https://docs.astral.sh/uv/). From the project folder:

```
uv run python -m pipeline.fill    # download the reports if needed and fill the database
uv run python -m pipeline.show    # print the figures by company and year
uv run python -m pipeline.check   # compare hand-checked values with the database
uv run pytest                     # run the tests
```

## Use the MCP server

MCP is a standard way to give AI models tools. After filling the database, start Claude Code in the project folder and approve the `nordic-filings` server, which is set up in `.mcp.json`. Then ask a question in plain language.

| Tool | What it does |
|---|---|
| `list_companies` | Lists the companies, years and metrics available |
| `find_report` | Finds a company's report for one year, with its link |
| `get_figure` | Returns one figure with its unit, year and source |
| `compare_years` | Compares two years, with the change calculated in code |

- A missing figure returns "not found" with a reason, never an estimate.
- `get_figure` uses the year's own report. `compare_years` takes both years from the newest report that contains them, so the two can differ when a figure was restated. Both point this out.
- `compare_years` returns "not found" if no single report contains both years, such as 2023 and 2025.

## Use the agent

The agent sends a question and the list of tools to a model, runs the tools the model asks for, sends back the results, and repeats until there is an answer.

```
uv run python -m agent.main --demo                                  # free: a fake model, real tools
uv run python -m agent.main "What was KONE's revenue in 2025?"      # uses a paid model
```

For a paid model, copy `.env.example` to `.env` and add your own Claude API key. Git ignores `.env`.

Every question ends in one of three ways:

| Status | Meaning |
|---|---|
| `answered` | There is an answer, and its source is a report the tools returned |
| `not_found` | The tools do not have what the question needs |
| `stopped` | A limit was reached or something failed, so there is no answer |

- **Limits:** 6 model calls and $0.02 per question, and $0.10 per run. The highest likely cost of each model call is checked before it is made. The limits are in `src/agent/settings.py`.
- **`stopped` is never counted as `not_found`.** Otherwise a question that ran out of money would look like a correct answer to a question that has none.
- **Every paid result is saved** in `results/answers/` with the model, date, exact instructions, tool descriptions, settings, steps, tokens, cost and time.
- The agent calls the Claude API directly, because Windows can block a compiled file that Anthropic's Python library needs.

## The benchmark

The same model answers the same 50 questions in two setups:

| Setup | What the model gets |
|---|---|
| `tools` | The four lookup tools, and no report text |
| `text` | The same 20 pages for every question: the main financial statements of all six reports, and no tools |

```
uv run python -m benchmark.build                                # write the questions
uv run python -m benchmark.text                                 # write the 20 pages to data/report_text.txt
uv run python -m benchmark.run tools --practice --max-dollars 0.02   # paid: five practice questions
uv run python -m benchmark.run text --max-dollars 0.20               # paid: all 50 questions
uv run python -m benchmark.run text --swapped --max-dollars 0.06     # paid: 17 lookups in the other language
uv run python -m benchmark.compare                              # free: the newest full runs side by side
uv run python -m benchmark.chart                                # free: draw results/chart.svg
uv run pytest tests/test_rehearsal.py                           # free: all 50 questions with a fake model
```

- **Expected answers** come from figures read by hand from the published reports, never from the database.
- **Grading** is done by plain code. The company, metric, year, unit and value must all be right. Amounts may differ by 0.5%, and percentages by 0.1 percentage points.
- **Scale mistakes**, such as millions given as euros, are wrong. They are also counted separately, so the score without them can be shown. This was decided after the practice run and before the full run.
- **Trap questions** have no answer, and only `not_found` is correct. A text search and a separate AI review of all 20 pages found no answers to them. They have not been checked by hand: see `benchmark/trap_checks.csv`.
- **Connection failures** are asked again, at most twice. Every attempt is saved, and the number of questions asked again is reported.
- **The comparison** grades the saved answers again with the current rules, and refuses runs with different questions, models, settings or answer rules.
- **The rehearsal** checks the code, not a model. It shows that the tools hold what every question needs, and that planted mistakes are found.

## Results

All runs are from 2026-12-31, with Claude Haiku 5.5 at medium effort. No question was stopped by a limit or a failure.

| Correct answers | `tools` before | `tools` after | `text` before | `text` after |
|---|---|---|---|---|
| **All 50 questions** | **50 (100%)** | **48 (96%)** | **41 (82%)** | **50 (100%)** |
| 20 lookups | 20 | 20 | 11 | 20 |
| 15 calculations | 15 | 13 | 15 | 15 |
| 15 traps | 15 | 15 | 15 | 15 |
| 25 in English | 25 | 24 | 16 | 25 |
| 25 in Finnish | 25 | 24 | 25 | 25 |
| Wrong only in scale | 0 | 0 | 9 | 0 |
| Cost per question | $0.0008 | $0.0008 | $0.0024 | $0.0024 |
| Average time per question | 3.0 s | 3.0 s | 1.9 s | 1.7 s |

**Before: right figure, wrong scale.** Asked for Kesko's operating profit in 2024, the `text` setup answered 579.5 EUR, while its own explanation said 579.5 million euro. The instructions asked for the full amount, 579500000. All nine mistakes were of this kind. A program that used the value would be wrong by a factor of a million.

**The change.** The model may now give 579.5 with the unit "EUR million", as the report prints it, and code does the conversion. Both setups got the same new instructions. 579.5 with the unit "EUR" still counts as wrong.

**After: two new mistakes with tools.** Asked whether KONE or Kesko had the higher operating profit in 2025, the `tools` setup gave the right amount and explained that it was KONE's, but listed both companies in the answer. The rules ask for the winner only, so this is wrong. The same happened with Kesko and Neste. It is not known whether the change caused this: the rule about companies was the same before and after, and each version was run once.

**The language of the question mattered.** Before the change, all 9 English lookups of an amount in euros had the wrong scale, and all 8 Finnish ones were right. The two groups asked about different figures, so the same 17 figures were then asked in the other language (`benchmark/swapped.jsonl`). The `text` setup, both languages together:

| The same 17 figures, before the change | Correct | Wrong only in scale |
|---|---|---|
| Asked in English | 0 of 17 | 17 |
| Asked in Finnish | 14 of 17 | 3 |

Each question was asked once in each language. This shows that the language mattered here, but not why. After the change, all 17 were right in both languages.

**Saved runs,** with every answer, are in `results/benchmark/`. Folders that start with `2026-12-31_1240` and `2026-12-31_1251` are from before the change, and `2026-12-31_1254` from after it.

## Design decisions

- **The answer key does not come from the database.** Otherwise the tools would be graded against their own source.
- **The value alone is not enough.** KONE's operating profit and operating cash flow for 2024 differ by 0.02%, so the company, metric and year must be right too.
- **Rejected: giving the `text` setup whole reports.** It would have cost about $12 per run instead of about $0.12. It gets the 20 pages with the main statements instead, so finding the right page is not tested.
- **Two years are compared within one report.** Neste's operating cash flow for 2024 is EUR 1,183 million in the 2024 report, but was restated to 1,154 in the 2025 report. Mixing reports would give a wrong change.
- **No tool for margins or company comparisons.** The model does that arithmetic itself, so the benchmark also tests calculation.

## Limitations

- **One run, one model.** Each version of each setup was run once. The same model can answer differently next time, and other models were not tested.
- **The fix was tested on the questions that led to it.** The score after the change may be better than it would be on new questions.
- **The question set is small.** With 50 questions, and 15 or 20 of each type, a small difference between the setups can be chance.
- **The tools setup does not test the source data.** It mainly tests whether the model picks the right tool, company, year and calculation.
- **The right pages are chosen in advance.** The text setup tests reading the main statements, not finding them in a report of about 200 pages.
- **Side-by-side tables are merged line by line.** Where a report prints assets next to equity and liabilities, the extracted text puts both on the same line. This makes the text setup harder than reading the original page.
- **The comparison is not even.** The tools setup gets clean, ready-made numbers, while the text setup has to find them in the report. The benchmark therefore compares looking up prepared data with reading. It does not show that tools are better in general.

## Possible next steps

- Run each version several times, to see how much the score changes by chance.
- Write new questions that were not used while making the change.
- Test finding the right page in a whole report.
- Add a comparison tool, and measure whether it helps.

This project reads reported figures. It does not give investment advice.

Built with Claude Code.
