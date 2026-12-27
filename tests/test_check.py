"""Tests for comparing hand-checked values with the database. Made-up numbers."""

import pytest

from pipeline.check import compare


def item(value, metric="revenue", unit="EUR million"):
    return {"company": "Example", "fiscal_year": "2025", "metric": metric, "value": value, "unit": unit}


def row(value, metric="revenue", unit="iso4217:EUR", report_year=2025):
    return {
        "company": "Example",
        "fiscal_year": 2025,
        "metric": metric,
        "value": value,
        "unit": unit,
        "report_year": report_year,
    }


@pytest.mark.parametrize(
    ("checked", "stored", "match"),
    [
        (item("123.4"), row("123400000"), True),
        (item("123.4"), row("123500000"), False),
        (item("-0.07", "basic_eps", "EUR"), row("-0.07", "basic_eps", "iso4217:EUR/xbrli:shares"), True),
        (item("123.4"), row("123400000", metric="profit"), False),
        (item("123.4"), row("123400000", unit="iso4217:USD"), False),
        (item("123.4"), row("123400000", report_year=2026), False),
        (item("123.4"), row(None, unit=None), False),
    ],
)
def test_only_the_right_figure_with_the_right_value_matches(checked, stored, match):
    assert compare([checked], [stored])[0][2] is match
