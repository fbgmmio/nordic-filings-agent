"""The companies and reports we use.

One English report per company and year. If a corrected version is published,
change the entry here to the newest one.
"""

from dataclasses import dataclass, field
from datetime import date

SITE = "filings.xbrl.org"


@dataclass(frozen=True)
class Company:
    name: str
    lei: str  # the official identifier for a company
    country: str
    other_tags: dict[str, str] = field(default_factory=dict)  # tags that differ from METRICS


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
KESKO = Company(
    "Kesko",
    "743700OX6HSVMCAHPB95",
    "FI",
    # The "Net sales" line of the income statement has this tag.
    other_tags={"revenue": "ifrs-full:RevenueFromContractsWithCustomers"},
)
NESTE = Company("Neste", "5493009GY1X8GQ66AM14", "FI")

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
    Filing(
        company=KESKO,
        period_end=date(2024, 12, 31),
        language="en",
        data_path="/743700OX6HSVMCAHPB95/2024-12-31/ESEF/FI/0"
        "/743700OX6HSVMCAHPB95-2024-12-31-en.json",
        report_path="/743700OX6HSVMCAHPB95/2024-12-31/ESEF/FI/0"
        "/743700OX6HSVMCAHPB95-2024-12-31-en/reports/743700OX6HSVMCAHPB95-2024-12-31-en.xhtml",
        file_name="Kesko-2024.json",
    ),
    Filing(
        company=KESKO,
        period_end=date(2025, 12, 31),
        language="en",
        data_path="/743700OX6HSVMCAHPB95/2025-12-31/ESEF/FI/1"
        "/743700OX6HSVMCAHPB95-2025-12-31-0-en.json",
        report_path="/743700OX6HSVMCAHPB95/2025-12-31/ESEF/FI/1"
        "/743700OX6HSVMCAHPB95-2025-12-31-0-en/reports/743700OX6HSVMCAHPB95-2025-12-31-0-en.xhtml",
        file_name="Kesko-2025.json",
    ),
    Filing(
        company=NESTE,
        period_end=date(2024, 12, 31),
        language="en",
        data_path="/5493009GY1X8GQ66AM14/2024-12-31/ESEF/FI/0"
        "/5493009GY1X8GQ66AM14-2024-12-31-0-en.json",
        report_path="/5493009GY1X8GQ66AM14/2024-12-31/ESEF/FI/0"
        "/5493009GY1X8GQ66AM14-2024-12-31-0-en/reports/5493009GY1X8GQ66AM14-2024-12-31-0-en.xhtml",
        file_name="Neste-2024.json",
    ),
    Filing(
        company=NESTE,
        period_end=date(2025, 12, 31),
        language="en",
        data_path="/5493009GY1X8GQ66AM14/2025-12-31/ESEF/FI/0"
        "/5493009GY1X8GQ66AM14-2025-12-31-1-en.json",
        report_path="/5493009GY1X8GQ66AM14/2025-12-31/ESEF/FI/0"
        "/5493009GY1X8GQ66AM14-2025-12-31-1-en/reports/5493009GY1X8GQ66AM14-2025-12-31-1-en.xhtml",
        file_name="Neste-2025.json",
    ),
]
