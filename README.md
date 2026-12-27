# Nordic Filings Agent

An AI agent that answers questions about Finnish listed companies' annual reports and names its source, plus a benchmark that measures how often it is right. It compares two setups: a model reading report text, and a model using tools to look up prepared figures.

**Status:** early work in progress. The data pipeline works for KONE, Kesko and Neste, for 2024 and 2025. All 14 of KONE's figures (seven per year) were checked by hand against the published reports, and all match. The hand-checked values are in `benchmark/hand_checked.csv`, separate from the database. The figures for Kesko and Neste have not been checked by hand yet. The agent and the benchmark are not built, and there are no results yet.

Report data comes from [filings.xbrl.org](https://filings.xbrl.org), a public index of European companies' digital annual reports.

## Run the data pipeline

You need [uv](https://docs.astral.sh/uv/). From the project folder:

```
uv run python -m pipeline.fill    # download the reports if needed and fill the database
uv run python -m pipeline.show    # print the figures by company and year
uv run python -m pipeline.check   # compare hand-checked values with the database
uv run pytest                     # run the tests
```

## Limitations

- **The comparison is not even.** The tools setup gets clean, pre-selected numbers, while the text setup has to find them in the report. The benchmark therefore compares looking up prepared data with reading. It does not show that tools are better in general.

This project reads reported figures. It does not give investment advice.

Built with Claude Code.
