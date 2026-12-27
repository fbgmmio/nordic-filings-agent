"""Command: compare hand-checked values with the database.

The hand-checked values were read from the published reports by a person and
are kept in their own file. This command only reads them, and never changes
either side.
"""

import csv
import sys
from decimal import Decimal
from pathlib import Path

from pipeline.database import DATABASE, connect, read_figures

HAND_CHECKED = Path("benchmark/hand_checked.csv")

# What one unit in the hand-checked file is in the database.
UNITS = {
    "EUR million": (Decimal(1_000_000), "iso4217:EUR"),
    "EUR": (Decimal(1), "iso4217:EUR/xbrli:shares"),
}


def compare(checked: list[dict], rows: list) -> list[tuple[dict, Decimal | None, bool]]:
    """Return (hand-checked row, database value in the same unit, match).

    Only the figure from the year's own report counts, and it must match
    exactly.
    """
    stored = {
        (r["company"], r["fiscal_year"], r["metric"]): r
        for r in rows
        if r["report_year"] == r["fiscal_year"]
    }
    results = []
    for item in checked:
        scale, unit = UNITS[item["unit"]]
        row = stored.get((item["company"], int(item["fiscal_year"]), item["metric"]))
        if row is None or row["value"] is None or row["unit"] != unit:
            results.append((item, None, False))
            continue
        value = Decimal(row["value"]) / scale
        results.append((item, value, value == Decimal(item["value"])))
    return results


def main() -> None:
    if not DATABASE.exists():
        sys.exit("No database yet. Run: uv run python -m pipeline.fill")
    with open(HAND_CHECKED, encoding="utf-8", newline="") as file:
        checked = list(csv.DictReader(file))
    connection = connect(DATABASE)
    results = compare(checked, read_figures(connection))
    connection.close()

    print(f"{'Company':<9}{'Year':<6}{'Figure':<22}{'By hand':>10}{'Database':>10}  Match")
    for item, value, match in results:
        shown = "missing" if value is None else str(value)
        print(
            f"{item['company']:<9}{item['fiscal_year']:<6}{item['metric']:<22}"
            f"{item['value']:>10}{shown:>10}  {'yes' if match else 'NO'}"
        )
    matches = sum(match for *_, match in results)
    print(f"{matches} of {len(results)} match")
    if matches != len(results):
        sys.exit(1)


if __name__ == "__main__":
    main()
