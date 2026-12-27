"""Command: print the stored figures by company and year."""

import sys
from decimal import Decimal

from pipeline.database import DATABASE, connect, read_figures
from pipeline.facts import METRICS

LABELS = {
    "revenue": "Revenue",
    "operating_profit": "Operating profit",
    "profit": "Profit for the period",
    "total_assets": "Total assets",
    "total_equity": "Total equity",
    "operating_cash_flow": "Operating cash flow",
    "basic_eps": "Basic earnings per share",
}


def format_value(value: str | None, unit: str | None) -> str:
    """Show amounts in millions and per-share figures as they are."""
    if value is None:
        return "missing"
    currency = unit.split("/")[0].removeprefix("iso4217:")
    if unit.endswith("/xbrli:shares"):
        return f"{Decimal(value):,.2f} {currency}"
    return f"{Decimal(value) / 1_000_000:,.1f} {currency}m"


def format_company(name: str, rows: list) -> str:
    """Build the table for one company, then its sources and notes."""
    default, later = {}, []
    for row in rows:
        key = row["metric"], row["fiscal_year"]
        if key in default:
            later.append((default[key], row))
        else:
            default[key] = row

    years = sorted({year for _, year in default})
    lines = [name, " " * 26 + "".join(f"{year:>18}" for year in years)]
    for metric in METRICS:
        cells = (default.get((metric, year)) for year in years)
        texts = (format_value(c["value"], c["unit"]) if c else "-" for c in cells)
        lines.append(f"{LABELS[metric]:<26}" + "".join(f"{text:>18}" for text in texts))

    lines.append("\nSources")
    for year in years:
        source = next(row for (_, y), row in default.items() if y == year)
        note = "" if source["report_year"] == year else " (last year's column)"
        lines.append(f"  {year}: {source['report_year']} report{note}")
        lines.append(f"        {source['source_url']}")

    notes = [
        f"  {LABELS[metric]} {year} is missing: {row['missing_reason']}"
        for (metric, year), row in default.items()
        if row["value"] is None
    ]
    notes += [
        f"  {LABELS[new['metric']]} {new['fiscal_year']} is "
        f"{format_value(new['value'], new['unit'])} in the {new['report_year']} report"
        for old, new in later
        if (old["value"], old["unit"]) != (new["value"], new["unit"])
    ]
    if notes:
        lines += ["\nNotes", *notes]
    return "\n".join(lines)


def main() -> None:
    if not DATABASE.exists():
        sys.exit("No database yet. Run: uv run python -m pipeline.fill")
    connection = connect(DATABASE)
    rows = read_figures(connection)
    connection.close()
    for name in sorted({row["company"] for row in rows}):
        print(format_company(name, [row for row in rows if row["company"] == name]))


if __name__ == "__main__":
    main()
