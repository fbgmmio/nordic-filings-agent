"""Look up figures in the database. Plain functions with no MCP in them.

Every function returns a dictionary with a "status". It is "found", or
"not_found" together with a reason. Every number comes with its source.
"""

import sqlite3
from decimal import Decimal
from pathlib import Path

METRICS = {
    "revenue": "Revenue (Kesko calls it net sales)",
    "operating_profit": "Operating profit as officially reported, not comparable or adjusted",
    "profit": "Profit for the period, including the share of non-controlling interests",
    "total_assets": "Total assets at year-end",
    "total_equity": "Total equity at year-end, including non-controlling interests",
    "operating_cash_flow": "Net cash flow from operating activities",
    "basic_eps": "Basic earnings per share",
}

# Endings that are part of a company's legal name but not of its short name.
NAME_ENDINGS = {"oyj", "corporation", "corp", "plc", "group"}


def open_read_only(path: Path) -> sqlite3.Connection:
    """Open the database so that nothing can be written to it."""
    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def list_companies(connection: sqlite3.Connection) -> dict:
    companies = []
    for company in connection.execute("SELECT id, name FROM companies ORDER BY name").fetchall():
        reports = connection.execute(
            "SELECT fiscal_year FROM filings WHERE company_id = ? ORDER BY fiscal_year",
            (company["id"],),
        )
        companies.append(
            {
                "company": company["name"],
                "years_with_figures": _years_with_figures(connection, company["id"]),
                "years_with_own_report": [row["fiscal_year"] for row in reports],
            }
        )
    return {"status": "found", "companies": companies, "metrics": METRICS}


def find_report(connection: sqlite3.Connection, company: str, fiscal_year: int) -> dict:
    found = _find_company(connection, company)
    if found is None:
        return _unknown_company(connection, company)
    reports = {
        row["fiscal_year"]: row
        for row in connection.execute(
            "SELECT * FROM filings WHERE company_id = ? ORDER BY fiscal_year", (found["id"],)
        )
    }
    if fiscal_year not in reports:
        return _not_found(
            f"There is no {found['name']} report for {fiscal_year}. "
            f"Reports available: {_join(reports)}."
        )
    report = reports[fiscal_year]
    return {
        "status": "found",
        "company": found["name"],
        "fiscal_year": fiscal_year,
        "period_end": report["period_end"],
        "language": report["language"],
        "url": report["source_url"],
    }


def get_figure(
    connection: sqlite3.Connection, company: str, metric: str, fiscal_year: int
) -> dict:
    """Return one figure, by default from that year's own report."""
    found = _find_company(connection, company)
    if found is None:
        return _unknown_company(connection, company)
    if metric not in METRICS:
        return _unknown_metric(metric)
    rows = _figure_rows(connection, found["id"], metric, fiscal_year)
    if not rows:
        return _unknown_year(connection, found, fiscal_year)

    row = rows[0]  # the earliest report, which is the year's own if we have it
    if row["value"] is None:
        return _not_found(
            f"{metric} for {fiscal_year} is missing from {found['name']}'s "
            f"{row['report_year']} report: {row['missing_reason']}."
        )
    result = {
        "status": "found",
        "company": found["name"],
        "metric": metric,
        "fiscal_year": fiscal_year,
        **_amount(row),
        "source": _source(found["name"], row),
    }
    if row["report_year"] != fiscal_year:
        result["note"] = (
            f"The {fiscal_year} report is not available. This is the previous-year "
            f"figure shown in the {row['report_year']} report."
        )
    restated = _other_values(found["name"], rows, row)
    if restated:
        result["restated_in"] = restated
    return result


def compare_years(
    connection: sqlite3.Connection, company: str, metric: str, year_a: int, year_b: int
) -> dict:
    """Compare two years using the newest report that contains both.

    Taking both figures from one report keeps them on the same basis, because
    a later report can restate an earlier year.
    """
    found = _find_company(connection, company)
    if found is None:
        return _unknown_company(connection, company)
    if metric not in METRICS:
        return _unknown_metric(metric)
    if year_a == year_b:
        return _not_found("The two years are the same, so there is nothing to compare.")

    earlier, later = sorted((year_a, year_b))
    rows = {year: _figure_rows(connection, found["id"], metric, year) for year in (earlier, later)}
    for year in (earlier, later):
        if not rows[year]:
            return _unknown_year(connection, found, year)

    by_report = {
        year: {row["report_year"]: row for row in rows[year] if row["value"] is not None}
        for year in (earlier, later)
    }
    for year in (earlier, later):
        if not by_report[year]:
            return _not_found(f"{metric} for {year} is missing: {rows[year][0]['missing_reason']}.")
    shared = by_report[earlier].keys() & by_report[later].keys()
    if not shared:
        return _not_found(
            f"No single report contains {metric} for both {earlier} and {later}. "
            f"{earlier} is in the report for {_join(by_report[earlier])}, and {later} is in the "
            f"report for {_join(by_report[later])}. Figures from different reports are not "
            "compared, because they may not be on the same basis."
        )

    report_year = max(shared)
    old, new = by_report[earlier][report_year], by_report[later][report_year]
    if old["unit"] != new["unit"]:
        return _not_found(f"{metric} has different units in {earlier} and {later}.")

    old_value, new_value = Decimal(old["value"]), Decimal(new["value"])
    result = {
        "status": "found",
        "company": found["name"],
        "metric": metric,
        "earlier": {"fiscal_year": earlier, **_amount(old)},
        "later": {"fiscal_year": later, **_amount(new)},
        "change": _amount({"value": new_value - old_value, "unit": new["unit"]}),
        "source": _source(found["name"], new),
    }
    if old_value > 0:
        percent = (new_value - old_value) / old_value * 100
        result["change_percent"] = float(round(percent, 2))
    else:
        result["change_percent"] = None
        result["change_percent_reason"] = (
            f"The {earlier} figure is zero or negative, so a percentage would be misleading."
        )
    restated = [
        {"fiscal_year": year, **other}
        for year, used in ((earlier, old), (later, new))
        for other in _other_values(found["name"], rows[year], used)
    ]
    if restated:
        result["restated"] = restated
        result["note"] = (
            f"A figure was restated. Both years here come from the {report_year} report. "
            "The values other reports give are listed under 'restated'."
        )
    return result


def _find_company(connection: sqlite3.Connection, name: str) -> sqlite3.Row | None:
    """Match the whole name, ignoring case and endings such as Oyj."""

    def simplify(text: str) -> str:
        words = text.casefold().replace(".", "").split()
        while len(words) > 1 and words[-1] in NAME_ENDINGS:
            words.pop()
        return " ".join(words)

    for row in connection.execute("SELECT id, name FROM companies"):
        if simplify(row["name"]) == simplify(name):
            return row
    return None


def _figure_rows(connection, company_id: int, metric: str, fiscal_year: int) -> list[sqlite3.Row]:
    """Every report's version of one figure, earliest report first."""
    return connection.execute(
        """SELECT figures.*, filings.fiscal_year AS report_year, filings.source_url
           FROM figures JOIN filings ON filings.id = figures.filing_id
           WHERE filings.company_id = ? AND figures.metric = ? AND figures.fiscal_year = ?
           ORDER BY filings.fiscal_year""",
        (company_id, metric, fiscal_year),
    ).fetchall()


def _years_with_figures(connection, company_id: int) -> list[int]:
    rows = connection.execute(
        """SELECT DISTINCT figures.fiscal_year FROM figures
           JOIN filings ON filings.id = figures.filing_id
           WHERE filings.company_id = ? AND figures.value IS NOT NULL
           ORDER BY figures.fiscal_year""",
        (company_id,),
    )
    return [row["fiscal_year"] for row in rows]


def _amount(row) -> dict:
    """The full value, its unit, and a form that is easier to read."""
    value = Decimal(row["value"])
    currency = row["unit"].split("/")[0].removeprefix("iso4217:")
    if row["unit"].endswith("/xbrli:shares"):
        unit = f"{currency} per share"
        text = f"{value:,f} {unit}"
    else:
        unit = currency
        text = f"{value / 1_000_000:,f} million {unit}"
    number = int(value) if value == value.to_integral_value() else float(value)
    return {"value": number, "unit": unit, "value_text": text}


def _source(company: str, row: sqlite3.Row) -> dict:
    return {
        "report": f"{company} {row['report_year']} annual report",
        "url": row["source_url"],
        "original_tag": row["original_tag"],
    }


def _other_values(company: str, rows: list[sqlite3.Row], used: sqlite3.Row) -> list[dict]:
    """Versions of the same figure in other reports that differ from the one used."""
    return [
        {**_amount(row), "source": _source(company, row)}
        for row in rows
        if row["value"] is not None and (row["value"], row["unit"]) != (used["value"], used["unit"])
    ]


def _not_found(reason: str) -> dict:
    return {"status": "not_found", "reason": reason}


def _unknown_company(connection, name: str) -> dict:
    names = [row["name"] for row in connection.execute("SELECT name FROM companies ORDER BY name")]
    return _not_found(f"There is no company called '{name}'. Available: {_join(names)}.")


def _unknown_metric(metric: str) -> dict:
    return _not_found(f"There is no metric called '{metric}'. Available: {_join(METRICS)}.")


def _unknown_year(connection, company: sqlite3.Row, year: int) -> dict:
    years = _years_with_figures(connection, company["id"])
    return _not_found(
        f"There are no {company['name']} figures for {year}. Years available: {_join(years)}."
    )


def _join(items) -> str:
    return ", ".join(str(item) for item in items)
