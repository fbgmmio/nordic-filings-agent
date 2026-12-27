"""Store key figures in SQLite, a database that is a single file."""

import sqlite3
from pathlib import Path

from pipeline.facts import Figure
from pipeline.sources import Filing

DATABASE = Path("data/figures.db")

# Values are stored as text so that they stay exact: 0.07 has no exact form
# as an ordinary computer number. They are full amounts, never thousands or
# millions. Each figure has either a value or a reason why it is missing.
SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    lei TEXT NOT NULL UNIQUE,
    country TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS filings (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id),
    fiscal_year INTEGER NOT NULL,
    period_end TEXT NOT NULL,
    language TEXT NOT NULL,
    source_url TEXT NOT NULL,
    UNIQUE (company_id, fiscal_year)
);
CREATE TABLE IF NOT EXISTS figures (
    id INTEGER PRIMARY KEY,
    filing_id INTEGER NOT NULL REFERENCES filings(id),
    metric TEXT NOT NULL,
    fiscal_year INTEGER NOT NULL,
    value TEXT,
    unit TEXT,
    original_tag TEXT NOT NULL,
    missing_reason TEXT,
    UNIQUE (filing_id, metric, fiscal_year),
    CHECK ((value IS NULL) = (missing_reason IS NOT NULL)),
    CHECK ((value IS NULL) = (unit IS NULL))
);
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(SCHEMA)
    return connection


def save_filing(connection: sqlite3.Connection, filing: Filing, figures: list[Figure]) -> None:
    """Save one report and its figures, replacing what was there before.

    Either everything is saved or nothing is.
    """
    company = filing.company
    with connection:
        company_id = connection.execute(
            """INSERT INTO companies (name, lei, country) VALUES (?, ?, ?)
               ON CONFLICT (lei) DO UPDATE SET name = excluded.name, country = excluded.country
               RETURNING id""",
            (company.name, company.lei, company.country),
        ).fetchone()["id"]
        filing_id = connection.execute(
            """INSERT INTO filings (company_id, fiscal_year, period_end, language, source_url)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT (company_id, fiscal_year) DO UPDATE SET
                   period_end = excluded.period_end,
                   language = excluded.language,
                   source_url = excluded.source_url
               RETURNING id""",
            (
                company_id,
                filing.fiscal_year,
                filing.period_end.isoformat(),
                filing.language,
                filing.source_url,
            ),
        ).fetchone()["id"]
        connection.execute("DELETE FROM figures WHERE filing_id = ?", (filing_id,))
        connection.executemany(
            """INSERT INTO figures
               (filing_id, metric, fiscal_year, value, unit, original_tag, missing_reason)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    filing_id,
                    f.metric,
                    f.fiscal_year,
                    None if f.value is None else format(f.value.normalize(), "f"),
                    f.unit,
                    f.original_tag,
                    f.missing_reason,
                )
                for f in figures
            ],
        )


def read_figures(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    """Return every stored figure with its company and report.

    For each figure and year the earliest report comes first. That is the
    year's own report if we have it, and it is the one to use by default.
    """
    return connection.execute(
        """SELECT companies.name AS company, figures.metric, figures.fiscal_year,
                  figures.value, figures.unit, figures.missing_reason,
                  filings.fiscal_year AS report_year, filings.source_url
           FROM figures
           JOIN filings ON filings.id = figures.filing_id
           JOIN companies ON companies.id = filings.company_id
           ORDER BY companies.name, figures.fiscal_year, figures.metric, filings.fiscal_year"""
    ).fetchall()
