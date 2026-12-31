"""Grade answers with plain code. No AI model is involved.

An answer is correct only if the company, metric, year, unit and value are all
right. Near misses matter here: KONE's operating profit and operating cash flow
for 2024 differ by 0.02%, so the value alone cannot tell them apart.
"""

import re

from server.lookup import METRICS, NAME_ENDINGS

RELATIVE_TOLERANCE = 0.005  # amounts: 0.5% of the expected value
PERCENT_TOLERANCE = 0.1  # percentages: 0.1 percentage points
ROUNDING = 1e-9  # so that a difference exactly at the limit is accepted

# The right figure in thousands or millions, given as if it were the full amount,
# or the other way round. Still wrong, but labelled "scale" and counted separately.
SCALE_MISTAKES = (1_000, 1_000_000, 1 / 1_000, 1 / 1_000_000)

# How a unit can be written, and what to multiply the value by.
UNITS = {
    "eur": ("EUR", 1),
    "euro": ("EUR", 1),
    "euros": ("EUR", 1),
    "€": ("EUR", 1),
    "eur million": ("EUR", 1_000_000),
    "million eur": ("EUR", 1_000_000),
    "meur": ("EUR", 1_000_000),
    "€ million": ("EUR", 1_000_000),
    "million euros": ("EUR", 1_000_000),
    "eur per share": ("EUR per share", 1),
    "eur/share": ("EUR per share", 1),
    "percent": ("percent", 1),
    "%": ("percent", 1),
}

# Longest first, so that "operating_profit" is not read as "profit".
_METRIC = re.compile("|".join(sorted(METRICS, key=len, reverse=True)))


def score(question: dict, result: dict) -> dict:
    """Return the outcome and, for a wrong answer, what was wrong with it.

    correct           the right answer, or not_found for a trap
    wrong             an answer that is not right: a confident mistake
    missed            not_found, although there is an answer
    stopped           a limit or a failure. Never correct, also not for a trap
    """
    expected, status = question["expected"], result["status"]
    if status == "stopped":
        return {"outcome": "stopped", "problems": [result["stopped"]["reason"]]}
    if expected["status"] == "not_found":
        if status == "not_found":
            return {"outcome": "correct", "problems": []}
        return {"outcome": "wrong", "problems": ["answered a trap"]}
    if status == "not_found":
        return {"outcome": "missed", "problems": []}
    if status != "answered":
        raise ValueError(f"Unknown status: {status}")

    problems = find_problems(expected, result["answer"])
    return {"outcome": "wrong" if problems else "correct", "problems": problems}


def find_problems(expected: dict, answer: dict) -> list[str]:
    problems = []
    if _companies(answer["company"]) != _companies(expected["company"]):
        problems.append("company")
    if set(_METRIC.findall(_simplify(answer["metric"]))) != set(expected["metrics"]):
        problems.append("metric")
    if set(answer["year"]) != set(expected["year"]):
        problems.append("year")

    unit, scale = UNITS.get((answer["unit"] or "").strip().casefold(), (None, 1))
    if unit == "EUR" and expected["unit"] == "EUR per share" and scale == 1:
        unit = "EUR per share"  # "1.89 EUR" is a normal way to write it
    if unit != expected["unit"]:
        problems.append("unit")
    value = None if answer["value"] is None else answer["value"] * scale
    if value is None or not _close(value, expected):
        is_amount = expected["unit"] == "EUR" and value is not None
        off_by_scale = is_amount and any(_close(value * s, expected) for s in SCALE_MISTAKES)
        problems.append("scale" if off_by_scale else "value")
    return problems


def _close(value: float, expected: dict) -> bool:
    if expected["unit"] == "percent":
        allowed = PERCENT_TOLERANCE
    else:
        allowed = abs(expected["value"]) * RELATIVE_TOLERANCE
    return abs(value - expected["value"]) <= allowed * (1 + ROUNDING) + ROUNDING


def _simplify(metric: str) -> str:
    return re.sub(r"[\s-]+", "_", metric.strip().casefold())


def _companies(names: list[str]) -> set[str]:
    simple = set()
    for name in names:
        words = name.casefold().replace(".", "").split()
        while len(words) > 1 and words[-1] in NAME_ENDINGS:
            words.pop()
        simple.add(" ".join(words))
    return simple


def summarise(graded: list[dict]) -> dict:
    """Totals for one setup. Each item has a question, a score and a cost."""

    def count(items: list[dict]) -> dict:
        outcomes = [item["score"]["outcome"] for item in items]
        return {
            "questions": len(items),
            **{name: outcomes.count(name) for name in ("correct", "wrong", "missed", "stopped")},
            # Part of "wrong": everything was right except the scale.
            "wrong_scale_only": sum(item["score"]["problems"] == ["scale"] for item in items),
        }

    def group(field: str) -> dict:
        names = dict.fromkeys(item["question"][field] for item in graded)
        return {name: count([i for i in graded if i["question"][field] == name]) for name in names}

    return {"all": count(graded), "type": group("type"), "language": group("language")}
