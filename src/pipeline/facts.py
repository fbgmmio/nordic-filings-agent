"""Pick the key figures out of one annual report's data file (xBRL-JSON).

A data file is a long list of facts. Each fact has a value, a tag saying what
it measures, a period and a unit. This module keeps only the consolidated
totals we need, for the report's own year and the year before.
"""

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

# Our name for each figure, and the tag it normally has in the data file.
# A company that uses another tag has it listed in sources.py.
METRICS = {
    "revenue": "ifrs-full:Revenue",
    "operating_profit": "ifrs-full:ProfitLossFromOperatingActivities",
    "profit": "ifrs-full:ProfitLoss",
    "total_assets": "ifrs-full:Assets",
    "total_equity": "ifrs-full:Equity",
    "operating_cash_flow": "ifrs-full:CashFlowsFromUsedInOperatingActivities",
    "basic_eps": "ifrs-full:BasicEarningsLossPerShare",
}

# Figures measured on one day. All the others cover a full year.
BALANCE_METRICS = {"total_assets", "total_equity"}

# Every fact may have these. Anything else means the fact is a breakdown,
# such as one segment or one type of equity, and not the total.
STANDARD_DIMENSIONS = {"concept", "entity", "period", "unit", "language", "noteId"}


class ConflictingFactsError(Exception):
    """The same figure appears with values that really disagree."""


@dataclass(frozen=True)
class Figure:
    metric: str
    fiscal_year: int
    period_end: date
    original_tag: str
    value: Decimal | None  # None means the figure is missing
    unit: str | None
    missing_reason: str | None = None


def parse_period_end(text: str) -> date:
    """Turn a period end into the last day of the period.

    The format writes the end of 31 December 2025 as midnight at the start of
    1 January 2026, so one day is subtracted.
    """
    moment = datetime.fromisoformat(text)
    if moment.time() != time(0):
        raise ValueError(f"Expected a period end at midnight, got {text}")
    return moment.date() - timedelta(days=1)


def parse_period(text: str) -> tuple[date | None, date]:
    """Return (first day, last day). The first day is None for a single date."""
    if "/" not in text:
        return None, parse_period_end(text)
    start, end = text.split("/")
    return datetime.fromisoformat(start).date(), parse_period_end(end)


def rounding_error(fact: dict) -> Decimal:
    """How far a value can be from the exact one because of rounding.

    "decimals" is -5 for a value rounded to 100,000 and 2 for one rounded to
    0.01. If it is absent, the value is exact.
    """
    decimals = fact.get("decimals")
    if decimals is None:
        return Decimal(0)
    return Decimal(5).scaleb(-int(decimals) - 1)


def merge_duplicates(facts: list[dict], label: str) -> dict:
    """Return the most precise of several copies of one figure.

    Copies that differ only by rounding are the same number. Anything else is
    a real disagreement and raises an error.
    """
    units = {fact["dimensions"].get("unit") for fact in facts}
    if len(units) > 1:
        raise ConflictingFactsError(f"{label}: different units {sorted(map(str, units))}")

    best = min(facts, key=rounding_error)
    for fact in facts:
        difference = abs(Decimal(fact["value"]) - Decimal(best["value"]))
        if difference > rounding_error(fact):
            values = sorted({str(f["value"]) for f in facts})
            raise ConflictingFactsError(f"{label}: values disagree {values}")
    return best


def _covers(metric: str, period: str, year_end: date) -> bool:
    """Is this the right kind of period for the metric, ending on year_end?"""
    start, end = parse_period(period)
    if end != year_end:
        return False
    if metric in BALANCE_METRICS:
        return start is None
    return start is not None and (end - start).days + 1 in (365, 366)


def extract_figures(
    report: dict, year_end: date, other_tags: dict[str, str] | None = None
) -> list[Figure]:
    """Return every metric for the report's own year and the year before.

    A figure that is not in the file is returned as missing, with a reason.
    other_tags holds the tags this company uses instead of the normal ones.
    """
    figures = []
    for metric, tag in (METRICS | (other_tags or {})).items():
        tagged = [f for f in report["facts"].values() if f["dimensions"]["concept"] == tag]
        totals = [f for f in tagged if set(f["dimensions"]) <= STANDARD_DIMENSIONS]

        for end in (year_end, year_end.replace(year=year_end.year - 1)):
            matches = [
                f
                for f in totals
                if f["value"] is not None and _covers(metric, f["dimensions"]["period"], end)
            ]
            if matches:
                fact = merge_duplicates(matches, f"{metric} {end.year}")
                value, unit, reason = Decimal(fact["value"]), fact["dimensions"].get("unit"), None
            else:
                value, unit = None, None
                if not tagged:
                    reason = f"tag {tag} is not in the file"
                elif not totals:
                    reason = f"tag {tag} appears only as breakdowns"
                else:
                    reason = f"no total for the year ending {end}"
            figures.append(Figure(metric, end.year, end, tag, value, unit, reason))
    return figures


def load_report(path: Path) -> dict:
    with open(path, encoding="utf-8") as file:
        return json.load(file)
