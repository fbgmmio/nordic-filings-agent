"""Tests for downloading, storing and printing figures. All numbers are made up."""

import json
from datetime import date

import pytest

from pipeline import download
from pipeline.database import connect, read_figures
from pipeline.facts import METRICS
from pipeline.fill import fill
from pipeline.show import format_company
from pipeline.sources import Company, Filing

COMPANY = Company("Example", "LEI123", "FI")


def filing(year):
    return Filing(COMPANY, date(year, 12, 31), "en", f"/{year}.json", f"/{year}.xhtml", f"{year}.json")


def report(year, own, previous, lei="LEI123"):
    """A made-up report with revenue for its own year and the year before."""
    facts = {
        f"f{y}": {
            "value": value,
            "decimals": -5,
            "dimensions": {
                "concept": METRICS["revenue"],
                "entity": f"scheme:{lei}",
                "period": f"{y}-01-01T00:00:00/{y + 1}-01-01T00:00:00",
                "unit": "iso4217:EUR",
            },
        }
        for y, value in ((year, own), (year - 1, previous))
    }
    return {"facts": facts}


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "2024.json").write_text(json.dumps(report(2024, "200000000", "100000000")))
    (tmp_path / "2025.json").write_text(json.dumps(report(2025, "300000000", "190000000")))
    return tmp_path


def rows_after_fill(folder, times=1):
    for _ in range(times):
        fill([filing(2024), filing(2025)], folder, folder / "test.db")
    connection = connect(folder / "test.db")
    rows = read_figures(connection)
    connection.close()
    return rows


def test_filling_twice_adds_no_copies(folder):
    assert len(rows_after_fill(folder, times=2)) == 28  # 2 reports x 7 figures x 2 years


def test_own_report_comes_first_and_later_report_is_kept(folder):
    revenue = [
        (r["report_year"], r["value"])
        for r in rows_after_fill(folder)
        if r["metric"] == "revenue" and r["fiscal_year"] == 2024
    ]
    assert revenue == [(2024, "200000000"), (2025, "190000000")]


def test_missing_figures_are_stored_with_a_reason(folder):
    equity = [r for r in rows_after_fill(folder) if r["metric"] == "total_equity"]
    assert len(equity) == 4
    assert all(r["value"] is None and r["missing_reason"] for r in equity)


def test_table_shows_default_values_sources_and_changes(folder):
    text = format_company("Example", rows_after_fill(folder))
    revenue = next(line for line in text.splitlines() if line.startswith("Revenue"))
    assert revenue.split() == ["Revenue", "100.0", "EURm", "200.0", "EURm", "300.0", "EURm"]
    assert "2023: 2024 report (last year's column)" in text
    assert "Revenue 2024 is 190.0 EURm in the 2025 report" in text


def test_file_from_another_company_stops(folder):
    (folder / "2025.json").write_text(json.dumps(report(2025, "1", "1", lei="OTHER")))
    with pytest.raises(ValueError):
        fill([filing(2025)], folder, folder / "test.db")


class FakeConnection:
    """Stands in for the site. Fails once, then returns a file."""

    calls = 0

    def __init__(self, *args, **kwargs):
        pass

    def request(self, *args, **kwargs):
        FakeConnection.calls += 1
        if FakeConnection.calls == 1:
            raise ConnectionResetError("dropped")

    def getresponse(self):
        return self

    status = 200

    def read(self):
        return b'{"facts": {}}'

    def close(self):
        pass


def test_dropped_connection_is_retried_and_file_saved(tmp_path, monkeypatch):
    FakeConnection.calls = 0
    monkeypatch.setattr(download.http.client, "HTTPSConnection", FakeConnection)
    monkeypatch.setattr(download.time, "sleep", lambda seconds: None)
    assert download.download_missing([filing(2025)], tmp_path) == ["2025.json"]
    assert (tmp_path / "2025.json").read_bytes() == b'{"facts": {}}'


def test_saved_copy_is_not_downloaded_again(folder, monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("should not connect")

    monkeypatch.setattr(download.http.client, "HTTPSConnection", fail)
    assert download.download_missing([filing(2024), filing(2025)], folder) == []
