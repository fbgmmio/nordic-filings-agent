"""The setup without tools: the main financial statements of all six reports.

Every question gets the same pages, so the choice of pages gives no hint. The
pages are the ones the hand-checked figures were read from: income statement,
balance sheet and cash flow statement. Finding them in a whole report is
therefore not tested.

Write the text to a file to read it: uv run python -m benchmark.text
"""

import csv
import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path

import httpx2
from pypdf import PdfReader

from agent.loop import ReportText
from agent.settings import text_instructions
from benchmark.build import HAND_CHECKED
from pipeline.download import HEADERS
from server.lookup import METRICS

REPORTS = Path("data/raw/reports")
TEXT = Path("data/report_text.txt")


@dataclass(frozen=True)
class Statements:
    company: str
    year: int
    url: str
    first_page: int
    last_page: int

    @property
    def report(self) -> str:
        return f"{self.company} {self.year} annual report"

    @property
    def path(self) -> Path:
        return REPORTS / f"{self.company}-{self.year}.pdf"


def find_statements(path: Path = HAND_CHECKED) -> list[Statements]:
    """The page range of the main statements in each report."""
    pages: dict[tuple, list[int]] = {}
    with path.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            key = (row["company"], int(row["fiscal_year"]), row["report_url"])
            pages.setdefault(key, []).append(int(row["pdf_page"]))
    return [Statements(*key, min(found), max(found)) for key, found in pages.items()]


def download(statements: Statements) -> None:
    if statements.path.exists():
        return
    print(f"Downloading {statements.path.name}")
    REPORTS.mkdir(parents=True, exist_ok=True)
    response = httpx2.get(statements.url, headers=HEADERS, timeout=120, follow_redirects=True)
    response.raise_for_status()
    partial = statements.path.with_suffix(".part")
    partial.write_bytes(response.content)
    os.replace(partial, statements.path)


def read_page(reader: PdfReader, number: int) -> str:
    """One page with its columns kept apart by at most three spaces."""
    text = reader.pages[number - 1].extract_text(extraction_mode="layout")
    lines = (re.sub(r"\s{3,}", "   ", line).rstrip() for line in text.splitlines())
    return "\n".join(line for line in lines if line.strip())


def build_text(all_statements: list[Statements]) -> ReportText:
    parts = []
    for item in all_statements:
        download(item)
        reader = PdfReader(item.path)
        for number in range(item.first_page, item.last_page + 1):
            heading = f"=== {item.report}, page {number}\nurl: {item.url}"
            parts.append(f"{heading}\n{read_page(reader, number)}")
    text = "\n\n".join(parts)
    return ReportText(
        text=text,
        urls=frozenset(item.url for item in all_statements),
        instructions=text_instructions(METRICS),
        description={
            "sha256": hashlib.sha256(text.encode()).hexdigest(),
            "characters": len(text),
            "pages": {
                item.report: f"{item.first_page}-{item.last_page}" for item in all_statements
            },
        },
    )


def main() -> None:
    built = build_text(find_statements())
    TEXT.write_text(built.text + "\n", encoding="utf-8")
    print(f"{built.text.count('=== ')} pages, {len(built.text)} characters: {TEXT.as_posix()}")


if __name__ == "__main__":
    main()
