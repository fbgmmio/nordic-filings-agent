# Nordic Filings Agent

An AI agent that answers questions about Finnish listed companies' annual reports and names its source, plus a benchmark that measures how often it is right. It compares two setups: a model reading report text, and a model using tools to look up prepared figures.

**Status:** the pipeline, tools, agent and benchmark work, and the first full benchmark run is done: see [Results](#results). The data pipeline works for KONE, Kesko and Neste, for 2024 and 2025. All 42 figures (seven per company and year, each from that year's own report) were checked by hand against the published reports, and all match. The hand-checked values are in `benchmark/hand_checked.csv`, separate from the database. An MCP server offers the figures to AI models through four read-only tools. An agent answers questions with those tools. The 50 benchmark questions are in `benchmark/questions.jsonl`.

Report data comes from [filings.xbrl.org](https://filings.xbrl.org), a public index of European companies' digital annual reports.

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
uv run pytest tests/test_rehearsal.py                           # free: all 50 questions with a fake model
```

- **Expected answers** come from figures read by hand from the published reports, never from the database.
- **Grading** is done by plain code. The company, metric, year, unit and value must all be right. Amounts may differ by 0.5%, and percentages by 0.1 percentage points.
- **Scale mistakes**, such as millions given as euros, are wrong. They are also counted separately, so the score without them can be shown. This was decided after the practice run and before the full run.
- **Trap questions** have no answer, and only `not_found` is correct. A text search and a separate AI review of all 20 pages found no answers to them. They have not been checked by hand: see `benchmark/trap_checks.csv`.
- **Connection failures** are asked again, at most twice. Every attempt is saved, and the number of questions asked again is reported.

- **The comparison** grades the saved answers again with the current rules, and refuses runs with different questions, models or settings.
- **The rehearsal** checks the code, not a model. It shows that the tools hold what every question needs, and that planted mistakes are found.

## Results

One run of each setup on 2026-12-31, with Claude Haiku 5.5 at medium effort:

| | `tools` | `text` |
|---|---|---|
| **Correct** | **50 of 50 (100%)** | **41 of 50 (82%)** |
| Correct: lookups | 20 of 20 | 11 of 20 |
| Correct: calculations | 15 of 15 | 15 of 15 |
| Correct: traps | 15 of 15 | 15 of 15 |
| Correct: English | 25 of 25 | 16 of 25 |
| Correct: Finnish | 25 of 25 | 25 of 25 |
| Wrong answer given | 0 | 9 |
| Of those, wrong only in scale | 0 | 9 |
| Correct if scale mistakes are ignored | 50 of 50 | 50 of 50 |
| Said not found, but there is an answer | 0 | 0 |
| Stopped by a limit or a failure | 0 | 0 |
| Cost per question | $0.0008 | $0.0024 |
| Average time per question | 3.0 s | 1.9 s |

**Main finding:** both setups found the right figure every time, but without tools the model sometimes gave it in the wrong scale.

**A real example:** asked for Kesko's operating profit in 2024, the `text` setup answered 579.5 EUR. Its own explanation said 579.5 million euro. The instructions asked for the full amount, 579500000. All nine mistakes are of this kind. A program that used the value would be wrong by a factor of a million.

**A fix, not yet measured:** after these runs, the instructions for both setups were changed. The model may now give 579.5 with the unit "EUR million", as the report prints it, and code does the conversion. The results above are from before this change.

**The language of the question matters.** In the full run, all 9 English lookups of an amount in euros failed this way, and all 8 Finnish ones were right. The two groups asked about different figures, so the same 17 figures were then asked in the other language (`benchmark/swapped.jsonl`). Both runs together, `text` setup:

| The same 17 figures | Correct | Wrong only in scale |
|---|---|---|
| Asked in English | 0 of 17 | 17 |
| Asked in Finnish | 14 of 17 | 3 |

Each question was asked once in each language, to one model. This shows that the language matters here, but not why. The answers are in `results/benchmark/2026-12-31_125148_swapped_text`.

The full runs are saved in `results/benchmark/2026-12-31_124045_full_tools` and `results/benchmark/2026-12-31_124045_full_text`, with every answer. `benchmark.compare` prints the table again, and lists each question the setups disagreed on.

## Limitations

- **One run, one model.** The same model can answer differently next time, and other models were not tested.
- **The question set is small.** With 50 questions, and 15 or 20 of each type, a small difference between the setups can be chance.
- **The tools setup does not test the source data.** It mainly tests whether the model picks the right tool, company, year and calculation.
- **The right pages are chosen in advance.** The text setup tests reading the main statements, not finding them in a report of about 200 pages.
- **Side-by-side tables are merged line by line.** Where a report prints assets next to equity and liabilities, the extracted text puts both on the same line. This makes the text setup harder than reading the original page.
- **The comparison is not even.** The tools setup gets clean, pre-selected numbers, while the text setup has to find them in the report. The benchmark therefore compares looking up prepared data with reading. It does not show that tools are better in general.

This project reads reported figures. It does not give investment advice.

Built with Claude Code.
