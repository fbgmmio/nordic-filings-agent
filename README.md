# Nordic Filings Agent

An AI agent that answers questions about Finnish listed companies' annual reports and names its source, plus a benchmark that measures how often it is right. It compares two setups: a model reading report text, and a model using tools to look up prepared figures.

**Status:** early work in progress. There is no working code and there are no results yet.

Report data comes from [filings.xbrl.org](https://filings.xbrl.org), a public index of European companies' digital annual reports.

## Limitations

- **The comparison is not even.** The tools setup gets clean, pre-selected numbers, while the text setup has to find them in the report. The benchmark therefore compares looking up prepared data with reading. It does not show that tools are better in general.

This project reads reported figures. It does not give investment advice.

Built with Claude Code.
