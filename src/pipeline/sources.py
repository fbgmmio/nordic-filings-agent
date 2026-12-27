"""The companies and reports we use.

One English report per company and year. If a corrected version is published,
change the entry here to the newest one.
"""

from dataclasses import dataclass
from datetime import date

SITE = "filings.xbrl.org"


@dataclass(frozen=True)
class Company:
    name: str
    lei: str  # the official identifier for a company
    country: str


@dataclass(frozen=True)
class Filing:
    company: Company
    period_end: date
    language: str
    data_path: str  # the machine-readable file on the site
    report_path: str  # the readable report on the site
    file_name: str  # our saved copy

    @property
    def fiscal_year(self) -> int:
        return self.period_end.year

    @property
    def source_url(self) -> str:
        return f"https://{SITE}{self.report_path}"


KONE = Company("KONE", "2138001CNF45JP5XZK38", "FI")

FILINGS = [
    Filing(
        company=KONE,
        period_end=date(2024, 12, 31),
        language="en",
        data_path="/2138001CNF45JP5XZK38/2024-12-31/ESEF/FI/1/KONE-2024-12-31-en.json",
        report_path="/2138001CNF45JP5XZK38/2024-12-31/ESEF/FI/1/KONE-2024-12-31-en"
        "/reports/KONE-2024-12-31-en.xhtml",
        file_name="KONE-2024.json",
    ),
    Filing(
        company=KONE,
        period_end=date(2025, 12, 31),
        language="en",
        data_path="/2138001CNF45JP5XZK38/2025-12-31/ESEF/FI/0"
        "/2138001CNF45JP5XZK38-2025-12-31-en.json",
        report_path="/2138001CNF45JP5XZK38/2025-12-31/ESEF/FI/0"
        "/2138001CNF45JP5XZK38-2025-12-31-en/reports/2138001CNF45JP5XZK38-2025-12-31-en.xhtml",
        file_name="KONE-2025.json",
    ),
]
