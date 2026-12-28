"""The MCP server. Start it with: uv run python -m server.main

It talks over standard input and output, so nothing here may print there.
"""

import sys
from contextlib import closing
from pathlib import Path
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from pipeline.database import DATABASE as DATABASE_IN_PROJECT
from server import lookup

# A full path, so that the server works from any folder.
DATABASE = Path(__file__).parents[2] / DATABASE_IN_PROJECT

mcp = MCPServer(
    "nordic-filings",
    instructions=(
        "Figures from the annual reports of a few Finnish listed companies. "
        "Use these tools for every number and always name the report it came from. "
        "If a tool returns not_found, say so and give the reason. Do not estimate the figure, "
        "use one from memory, or work around the reason with other calls."
    ),
)

# Answers are sent as JSON text, which is what the model reads. The optional
# structured copy is off: clients check it with a compiled library that Windows
# can block.
read_only_tool = mcp.tool(
    annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False),
    structured_output=False,
)

Company = Annotated[str, Field(description="Company name, for example KONE")]
Year = Annotated[int, Field(description="Fiscal year, for example 2025")]
Metric = Annotated[
    str,
    Field(
        description="One of: "
        + "; ".join(f"{name} ({meaning})" for name, meaning in lookup.METRICS.items())
        + ". If the question asks for something else, such as EBITDA or comparable "
        "operating profit, pass that name. Do not substitute a similar metric."
    ),
]


def _ask(function, *arguments) -> dict[str, Any]:
    with closing(lookup.open_read_only(DATABASE)) as connection:
        return function(connection, *arguments)


@read_only_tool
def list_companies() -> dict[str, Any]:
    """List the companies, years and metrics that are available.

    Use this when you are unsure whether a company, year or metric is covered.
    """
    return _ask(lookup.list_companies)


@read_only_tool
def find_report(company: Company, fiscal_year: Year) -> dict[str, Any]:
    """Find a company's annual report for one year, with a link to it.

    Use this when the question is about the report itself. It returns no figures.
    """
    return _ask(lookup.find_report, company, fiscal_year)


@read_only_tool
def get_figure(company: Company, metric: Metric, fiscal_year: Year) -> dict[str, Any]:
    """Get one reported figure for one company and one year, with its source.

    The figure comes from that year's own report when it is available. If a
    later report restated it, the other value is listed under "restated_in".
    For the change between two years, use compare_years instead.
    """
    return _ask(lookup.get_figure, company, metric, fiscal_year)


@read_only_tool
def compare_years(
    company: Company, metric: Metric, year_a: Year, year_b: Year
) -> dict[str, Any]:
    """Compare one figure between two years for one company.

    Returns both values and the change from the earlier to the later year,
    already calculated. Both come from the newest report that contains both
    years, so they are on the same basis and may differ from get_figure if a
    figure was restated. Restated figures are pointed out.
    """
    return _ask(lookup.compare_years, company, metric, year_a, year_b)


def main() -> None:
    if not DATABASE.exists():
        sys.exit("No database yet. Run: uv run python -m pipeline.fill")
    mcp.run()


if __name__ == "__main__":
    main()
