"""Tests for reading figures. All numbers here are made up."""

from datetime import date
from decimal import Decimal

import pytest

from pipeline.facts import METRICS, ConflictingFactsError, extract_figures, parse_period_end

YEAR_END = date(2025, 12, 31)
YEAR_2025 = "2025-01-01T00:00:00/2026-01-01T00:00:00"
YEAR_2024 = "2024-01-01T00:00:00/2025-01-01T00:00:00"


def fact(metric, value, period=YEAR_2025, decimals=-5, unit="iso4217:EUR", **extra):
    result = {
        "value": value,
        "dimensions": {"concept": METRICS[metric], "period": period, "unit": unit, **extra},
    }
    if decimals is not None:
        result["decimals"] = decimals
    return result


def read(*facts):
    """Return {(metric, year): Figure} for a small made-up report."""
    report = {"facts": {f"f{i}": f for i, f in enumerate(facts)}}
    return {(f.metric, f.fiscal_year): f for f in extract_figures(report, YEAR_END)}


def test_midnight_on_1_january_means_31_december():
    assert parse_period_end("2026-01-01T00:00:00") == date(2025, 12, 31)


def test_period_end_that_is_not_midnight_is_rejected():
    with pytest.raises(ValueError):
        parse_period_end("2025-12-31T12:00:00")


def test_own_year_and_year_before_are_kept_apart():
    figures = read(fact("revenue", "500000000"), fact("revenue", "400000000", YEAR_2024))
    assert figures["revenue", 2025].value == 500_000_000
    assert figures["revenue", 2024].value == 400_000_000


def test_leap_year_counts_as_a_full_year():
    assert read(fact("profit", "7000000", YEAR_2024))["profit", 2024].value == 7_000_000


def test_quarter_is_not_used_as_a_full_year():
    quarter = "2025-10-01T00:00:00/2026-01-01T00:00:00"
    assert read(fact("revenue", "100000000", quarter))["revenue", 2025].value is None


def test_balance_from_two_years_back_is_dropped():
    figures = read(
        fact("total_equity", "300000000", "2026-01-01T00:00:00"),
        fact("total_equity", "200000000", "2025-01-01T00:00:00"),
        fact("total_equity", "100000000", "2024-01-01T00:00:00"),
    )
    assert figures["total_equity", 2025].value == 300_000_000
    assert figures["total_equity", 2024].value == 200_000_000
    assert ("total_equity", 2023) not in figures


def test_negative_numbers_and_cents_are_exact():
    figures = read(
        fact("profit", "-42000000.0"),
        fact("basic_eps", "-0.07", decimals=2, unit="iso4217:EUR/xbrli:shares"),
    )
    assert figures["profit", 2025].value == -42_000_000
    assert figures["basic_eps", 2025].value == Decimal("-0.07")
    assert figures["basic_eps", 2025].unit == "iso4217:EUR/xbrli:shares"


def test_identical_copies_become_one_figure():
    assert read(fact("profit", "7000000"), fact("profit", "7000000.0"))["profit", 2025].value == 7_000_000


@pytest.mark.parametrize("reverse", [False, True])
def test_rounded_copy_is_the_same_number_and_most_precise_is_kept(reverse):
    copies = [fact("revenue", "123000000", decimals=-6), fact("revenue", "123400000", decimals=-5)]
    if reverse:
        copies.reverse()
    assert read(*copies)["revenue", 2025].value == 123_400_000


def test_exact_value_wins_over_rounded_value():
    figures = read(fact("revenue", "123400000"), fact("revenue", "123412345", decimals=None))
    assert figures["revenue", 2025].value == 123_412_345


def test_difference_too_big_for_rounding_stops():
    with pytest.raises(ConflictingFactsError):
        read(fact("revenue", "123000000", decimals=-6), fact("revenue", "123600000", decimals=-5))


def test_equally_precise_copies_must_match():
    with pytest.raises(ConflictingFactsError):
        read(fact("revenue", "123400000"), fact("revenue", "123500000"))


def test_same_figure_in_two_currencies_stops():
    with pytest.raises(ConflictingFactsError):
        read(fact("revenue", "1000000"), fact("revenue", "1000000", unit="iso4217:USD"))


def test_breakdowns_are_ignored():
    segment = {"ifrs-full:SegmentsAxis": "example:EuropeMember"}
    figures = read(fact("revenue", "500000000"), fact("revenue", "90000000", **segment))
    assert figures["revenue", 2025].value == 500_000_000


def test_only_breakdowns_means_missing_with_a_reason():
    segment = {"ifrs-full:SegmentsAxis": "example:EuropeMember"}
    figure = read(fact("revenue", "90000000", **segment))["revenue", 2025]
    assert figure.value is None
    assert "only as breakdowns" in figure.missing_reason


def test_every_missing_figure_has_a_reason():
    figures = read()
    assert len(figures) == 14
    assert all(f.value is None and f.missing_reason for f in figures.values())


def test_company_with_another_tag_uses_only_that_tag():
    other = "ifrs-full:RevenueFromContractsWithCustomers"
    normal, special = fact("revenue", "100000000"), fact("revenue", "200000000")
    special["dimensions"]["concept"] = other
    report = {"facts": {"a": normal, "b": special}}
    default = extract_figures(report, YEAR_END)[0]
    changed = extract_figures(report, YEAR_END, {"revenue": other})[0]
    assert (default.value, default.original_tag) == (100_000_000, METRICS["revenue"])
    assert (changed.value, changed.original_tag) == (200_000_000, other)
