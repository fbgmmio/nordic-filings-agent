"""Command: fill the database. Prints counts only, not the figures."""

import sys
from pathlib import Path

from pipeline.database import DATABASE, connect, save_filing
from pipeline.download import DownloadError, download_missing
from pipeline.facts import ConflictingFactsError, extract_figures, load_report
from pipeline.sources import FILINGS, Filing

DATA_FOLDER = Path("data/raw/facts")


def check_company(report: dict, filing: Filing) -> None:
    """Stop if the file belongs to another company than expected."""
    found = {f["dimensions"]["entity"].split(":")[-1] for f in report["facts"].values()}
    if found != {filing.company.lei}:
        raise ValueError(f"{filing.file_name}: expected {filing.company.lei}, found {found}")


def fill(filings: list[Filing], folder: Path, database: Path) -> None:
    downloaded = download_missing(filings, folder)
    connection = connect(database)
    try:
        for filing in filings:
            report = load_report(folder / filing.file_name)
            check_company(report, filing)
            figures = extract_figures(report, filing.period_end, filing.company.other_tags)
            save_filing(connection, filing, figures)

            origin = "downloaded" if filing.file_name in downloaded else "saved copy"
            stored = sum(f.value is not None for f in figures)
            print(
                f"{filing.company.name} {filing.fiscal_year} report ({origin}): "
                f"{stored} figures stored, {len(figures) - stored} missing"
            )
    finally:
        connection.close()


def main() -> None:
    try:
        fill(FILINGS, DATA_FOLDER, DATABASE)
    except (DownloadError, ConflictingFactsError, ValueError) as error:
        sys.exit(f"Stopped: {error}")
    print(f"Database: {DATABASE}")


if __name__ == "__main__":
    main()
