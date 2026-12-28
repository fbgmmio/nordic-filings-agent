"""Tests for the lookup tools. All companies and numbers are made up."""

import asyncio
import json
import sqlite3
from datetime import date
from decimal import Decimal

import pytest
from mcp import Client

from pipeline.database import connect, save_filing
from pipeline.facts import METRICS, Figure
from pipeline.sources import Company, Filing
from server import lookup, main

COMPANY = Company("Example", "LEI123", "FI")
EUR, EPS = "iso4217:EUR", "iso4217:EUR/xbrli:shares"

# {report year: {(metric, fiscal year): value}}. Cash flow 2024 is restated.
REPORTS = {
    2024: {
        ("revenue", 2024): "200000000",
        ("revenue", 2023): "160000000",
        ("profit", 2024): "-5000000",
        ("profit", 2023): "10000000",
        ("operating_cash_flow", 2024): "30000000",
        ("operating_cash_flow", 2023): "20000000",
        ("basic_eps", 2024): "-0.07",
        ("basic_eps", 2023): "0.14",
    },
    2025: {
        ("revenue", 2025): "250500000",
        ("revenue", 2024): "200000000",
        ("profit", 2025): "15000000",
        ("profit", 2024): "-5000000",
        ("operating_cash_flow", 2025): "44000000",
        ("operating_cash_flow", 2024): "22000000",
        ("basic_eps", 2025): "0.21",
        ("basic_eps", 2024): "-0.07",
    },
}


@pytest.fixture
def path(tmp_path):
    database = tmp_path / "test.db"
    connection = connect(database)
    for report_year, values in REPORTS.items():
        figures = []
        for metric, tag in METRICS.items():
            for year in (report_year, report_year - 1):
                value = values.get((metric, year))
                figures.append(
                    Figure(
                        metric,
                        year,
                        date(year, 12, 31),
                        tag,
                        None if value is None else Decimal(value),
                        None if value is None else (EPS if metric == "basic_eps" else EUR),
                        "made-up reason" if value is None else None,
                    )
                )
        filing = Filing(
            COMPANY, date(report_year, 12, 31), "en", "", f"/{report_year}.xhtml", ""
        )
        save_filing(connection, filing, figures)
    connection.close()
    return database


@pytest.fixture
def db(path):
    connection = lookup.open_read_only(path)
    yield connection
    connection.close()


def test_database_cannot_be_changed(db):
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        db.execute("DELETE FROM figures")


def test_list_companies_separates_figures_from_reports(db):
    assert lookup.list_companies(db)["companies"] == [
        {
            "company": "Example",
            "years_with_figures": [2023, 2024, 2025],
            "years_with_own_report": [2024, 2025],
        }
    ]


def test_find_report(db):
    assert lookup.find_report(db, "Example", 2025)["url"].endswith("/2025.xhtml")
    missing = lookup.find_report(db, "Example", 2023)
    assert missing["status"] == "not_found"
    assert "2024, 2025" in missing["reason"]


def test_figure_has_full_value_unit_and_source(db):
    figure = lookup.get_figure(db, "Example", "revenue", 2025)
    assert (figure["value"], figure["unit"]) == (250_500_000, "EUR")
    assert figure["value_text"] == "250.5 million EUR"
    assert figure["source"]["report"] == "Example 2025 annual report"
    assert figure["source"]["url"].endswith("/2025.xhtml")
    assert "restated_in" not in figure


def test_per_share_and_negative_figures(db):
    figure = lookup.get_figure(db, "Example", "basic_eps", 2024)
    assert (figure["value"], figure["unit"]) == (-0.07, "EUR per share")
    assert lookup.get_figure(db, "Example", "profit", 2024)["value"] == -5_000_000


def test_get_figure_uses_own_report_and_shows_restatement(db):
    figure = lookup.get_figure(db, "Example", "operating_cash_flow", 2024)
    assert figure["value"] == 30_000_000
    assert [r["value"] for r in figure["restated_in"]] == [22_000_000]


def test_year_without_own_report_says_where_the_figure_is_from(db):
    figure = lookup.get_figure(db, "Example", "revenue", 2023)
    assert figure["value"] == 160_000_000
    assert "2024 report" in figure["note"]


@pytest.mark.parametrize("name", ["example", "EXAMPLE OYJ", "Example Corporation"])
def test_company_name_can_be_written_in_different_ways(db, name):
    assert lookup.get_figure(db, name, "revenue", 2025)["status"] == "found"


@pytest.mark.parametrize(
    ("company", "metric", "year", "reason"),
    [
        ("Examplecranes", "revenue", 2025, "no company"),
        ("Exam", "revenue", 2025, "no company"),
        ("", "revenue", 2025, "no company"),
        ("Example", "ebitda", 2025, "no metric"),
        ("Example", "revenue", 2019, "2023, 2024, 2025"),
        ("Example", "total_assets", 2025, "made-up reason"),
    ],
)
def test_not_found_always_has_a_reason_and_no_value(db, company, metric, year, reason):
    for result in (
        lookup.get_figure(db, company, metric, year),
        lookup.compare_years(db, company, metric, 2024, year),
    ):
        assert set(result) == {"status", "reason"}
        assert result["status"] == "not_found"
        assert reason in result["reason"]


def test_compare_calculates_the_change(db):
    result = lookup.compare_years(db, "Example", "revenue", 2024, 2025)
    assert result["change"]["value"] == 50_500_000
    assert result["change_percent"] == 25.25
    assert "restated" not in result


def test_compare_does_not_depend_on_the_order_of_years(db):
    forwards = lookup.compare_years(db, "Example", "revenue", 2024, 2025)
    assert forwards == lookup.compare_years(db, "Example", "revenue", 2025, 2024)


def test_compare_takes_both_years_from_the_newest_report(db):
    result = lookup.compare_years(db, "Example", "operating_cash_flow", 2024, 2025)
    assert (result["earlier"]["value"], result["later"]["value"]) == (22_000_000, 44_000_000)
    assert result["change_percent"] == 100
    assert [(r["fiscal_year"], r["value"]) for r in result["restated"]] == [(2024, 30_000_000)]
    assert result["source"]["report"] == "Example 2025 annual report"


def test_compare_mentions_a_later_restatement(db):
    result = lookup.compare_years(db, "Example", "operating_cash_flow", 2023, 2024)
    assert result["later"]["value"] == 30_000_000
    assert [(r["fiscal_year"], r["value"]) for r in result["restated"]] == [(2024, 22_000_000)]


def test_compare_gives_no_percentage_from_a_negative_figure(db):
    result = lookup.compare_years(db, "Example", "profit", 2024, 2025)
    assert result["change"]["value"] == 20_000_000
    assert result["change_percent"] is None
    assert "negative" in result["change_percent_reason"]


def test_compare_per_share_change_is_exact(db):
    assert lookup.compare_years(db, "Example", "basic_eps", 2024, 2025)["change"]["value"] == 0.28


def test_compare_does_not_mix_reports(db):
    result = lookup.compare_years(db, "Example", "revenue", 2023, 2025)
    assert set(result) == {"status", "reason"}
    assert "No single report" in result["reason"]


def test_tools_over_mcp(path, monkeypatch):
    monkeypatch.setattr(main, "DATABASE", path)

    async def run():
        async with Client(main.mcp, raise_exceptions=True) as client:
            tools = (await client.list_tools()).tools
            arguments = {"company": "Example", "metric": "revenue", "fiscal_year": 2025}
            return tools, await client.call_tool("get_figure", arguments)

    tools, result = asyncio.run(run())
    assert {t.name for t in tools} == {
        "list_companies",
        "find_report",
        "get_figure",
        "compare_years",
    }
    assert all(t.description and t.annotations.read_only_hint for t in tools)
    assert json.loads(result.content[0].text)["value"] == 250_500_000
