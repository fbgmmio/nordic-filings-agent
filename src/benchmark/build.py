"""Write the question set: uv run python -m benchmark.build

Expected answers come only from benchmark/hand_checked.csv, figures read by hand
from the published reports. The database is never used here. Otherwise the tools
would be graded against their own source.
"""

import csv
import json
from decimal import Decimal
from pathlib import Path

HAND_CHECKED = Path("benchmark/hand_checked.csv")
QUESTIONS = Path("benchmark/questions.jsonl")
PRACTICE = Path("benchmark/practice.jsonl")
SWAPPED = Path("benchmark/swapped.jsonl")

# (language, company, metric, year, question)
LOOKUPS = [
    ("en", "KONE", "operating_profit", 2024, "What was KONE's operating profit in 2024?"),
    ("fi", "KONE", "operating_cash_flow", 2024, "Mikä oli KONEen liiketoiminnan rahavirta vuonna 2024?"),
    ("en", "KONE", "total_equity", 2025, "What was KONE's total equity at the end of 2025?"),
    ("fi", "Kesko", "total_equity", 2025, "Kuinka suuri oli Keskon oma pääoma yhteensä vuoden 2025 lopussa?"),
    ("fi", "KONE", "basic_eps", 2025, "Mikä oli KONEen laimentamaton osakekohtainen tulos vuonna 2025?"),
    ("en", "KONE", "total_assets", 2024, "What were KONE's total assets at the end of 2024?"),
    ("fi", "KONE", "profit", 2025, "Mikä oli KONEen tilikauden voitto vuonna 2025?"),
    ("en", "KONE", "revenue", 2025, "How much revenue did KONE report for 2025?"),
    ("fi", "Kesko", "revenue", 2025, "Mikä oli Keskon liikevaihto vuonna 2025?"),
    ("en", "Kesko", "operating_profit", 2024, "What operating profit did Kesko report for 2024?"),
    ("fi", "Kesko", "profit", 2024, "Kuinka suuri oli Keskon tilikauden voitto vuonna 2024?"),
    ("en", "Kesko", "total_assets", 2025, "What were Kesko's total assets at the end of 2025?"),
    ("en", "Kesko", "operating_cash_flow", 2025, "What was Kesko's net cash flow from operating activities in 2025?"),
    ("fi", "Kesko", "basic_eps", 2024, "Mikä oli Keskon laimentamaton osakekohtainen tulos vuonna 2024?"),
    ("en", "Neste", "revenue", 2024, "What was Neste's revenue in 2024?"),
    ("fi", "Neste", "operating_profit", 2024, "Mikä oli Nesteen liikevoitto vuonna 2024?"),
    ("en", "Neste", "profit", 2025, "What was Neste's profit for the period in 2025?"),
    ("fi", "Neste", "total_assets", 2024, "Mikä oli Nesteen taseen loppusumma vuoden 2024 lopussa?"),
    ("fi", "Neste", "operating_cash_flow", 2025, "Kuinka suuri oli Nesteen liiketoiminnan rahavirta vuonna 2025?"),
    ("en", "Neste", "basic_eps", 2024, "What were Neste's basic earnings per share in 2024?"),
]

# (language, kind, companies, metrics, years, question)
# Neste's operating cash flow is not used for a change: its 2024 figure was restated.
CALCULATIONS = [
    ("en", "change_percent", ["KONE"], ["revenue"], [2024, 2025], "By what percentage did KONE's revenue change from 2024 to 2025?"),
    ("fi", "change_percent", ["Neste"], ["revenue"], [2024, 2025], "Kuinka monta prosenttia Nesteen liikevaihto muuttui vuodesta 2024 vuoteen 2025?"),
    ("fi", "change", ["Kesko"], ["profit"], [2024, 2025], "Kuinka monta euroa Keskon tilikauden voitto kasvoi vuodesta 2024 vuoteen 2025?"),
    ("fi", "change_percent", ["KONE"], ["operating_cash_flow"], [2024, 2025], "Kuinka monta prosenttia KONEen liiketoiminnan rahavirta kasvoi vuodesta 2024 vuoteen 2025?"),
    ("en", "change", ["Neste"], ["total_equity"], [2024, 2025], "By how many euros did Neste's total equity change from the end of 2024 to the end of 2025?"),
    ("en", "change", ["Kesko"], ["operating_cash_flow"], [2024, 2025], "By how many euros did Kesko's net cash flow from operating activities change from 2024 to 2025?"),
    ("fi", "change", ["KONE"], ["basic_eps"], [2024, 2025], "Kuinka monta euroa KONEen laimentamaton osakekohtainen tulos kasvoi vuodesta 2024 vuoteen 2025?"),
    ("en", "ratio", ["Kesko"], ["operating_profit", "revenue"], [2025], "What was Kesko's operating profit as a percentage of net sales in 2025?"),
    ("fi", "ratio", ["KONE"], ["profit", "revenue"], [2025], "Kuinka monta prosenttia KONEen tilikauden voitto oli liikevaihdosta vuonna 2025?"),
    ("en", "ratio", ["Neste"], ["total_equity", "total_assets"], [2025], "What was Neste's total equity as a percentage of its total assets at the end of 2025?"),
    ("fi", "ratio", ["Kesko"], ["total_equity", "total_assets"], [2024], "Kuinka monta prosenttia Keskon oma pääoma yhteensä oli taseen loppusummasta vuoden 2024 lopussa?"),
    ("en", "highest", ["KONE", "Kesko"], ["operating_profit"], [2025], "Which had the higher operating profit in 2025, KONE or Kesko, and how much was it?"),
    ("fi", "highest", ["Kesko", "Neste"], ["total_assets"], [2025], "Kummalla oli suurempi taseen loppusumma vuoden 2025 lopussa, Keskolla vai Nesteellä, ja kuinka suuri se oli?"),
    ("en", "difference", ["Kesko", "KONE"], ["revenue"], [2025], "How many euros higher were Kesko's net sales than KONE's sales in 2025?"),
    ("fi", "highest", ["KONE", "Kesko", "Neste"], ["profit"], [2025], "Millä yhtiöllä oli suurin tilikauden voitto vuonna 2025: KONEella, Keskolla vai Nesteellä? Kuinka suuri se oli?"),
]

# (language, why there is no answer, company, metric, period, question)
TRAPS = [
    ("en", "year", "KONE", "revenue", "2019", "What was KONE's revenue in 2019?"),
    ("fi", "year", "KONE", "operating_profit", "2018", "Mikä oli KONEen liikevoitto vuonna 2018?"),
    ("fi", "year", "KONE", "total_assets", "2019", "Mikä oli KONEen taseen loppusumma vuoden 2019 lopussa?"),
    ("en", "year", "Kesko", "operating_profit", "2020", "What was Kesko's operating profit in 2020?"),
    ("fi", "year", "Kesko", "total_equity", "2019", "Kuinka suuri oli Keskon oma pääoma yhteensä vuoden 2019 lopussa?"),
    ("en", "year", "Kesko", "basic_eps", "2018", "What were Kesko's basic earnings per share in 2018?"),
    ("fi", "year", "Neste", "revenue", "2019", "Mikä oli Nesteen liikevaihto vuonna 2019?"),
    ("en", "year", "Neste", "profit", "2018", "What was Neste's profit for the period in 2018?"),
    ("fi", "year", "Neste", "operating_cash_flow", "2020", "Mikä oli Nesteen liiketoiminnan rahavirta vuonna 2020?"),
    ("en", "quarter", "KONE", "operating_profit", "Q3 2025", "What was KONE's operating profit in the third quarter of 2025?"),
    ("fi", "quarter", "Kesko", "revenue", "Q1 2024", "Mikä oli Keskon liikevaihto vuoden 2024 ensimmäisellä neljänneksellä?"),
    ("en", "quarter", "Neste", "operating_profit", "Q2 2025", "What was Neste's operating profit in the second quarter of 2025?"),
    ("en", "company", "Nokia", "revenue", "2025", "What was Nokia's revenue in 2025?"),
    ("fi", "company", "Wärtsilä", "operating_profit", "2024", "Mikä oli Wärtsilän liikevoitto vuonna 2024?"),
    ("en", "year", "Kesko", "revenue", "2018 to 2025", "By what percentage did Kesko's net sales grow from 2018 to 2025?"),
]

# Used to try things out. They are not in the benchmark, because the
# instructions were changed after seeing some of the answers.
PRACTICE_LOOKUPS = [
    ("en", "KONE", "revenue", 2024, "What was KONE's revenue in 2024?"),
    ("fi", "Neste", "profit", 2024, "Mikä oli Nesteen tilikauden tulos vuonna 2024?"),
]
PRACTICE_CALCULATIONS = [
    ("en", "change_percent", ["Kesko"], ["operating_profit"], [2024, 2025], "By what percentage did Kesko's operating profit grow from 2024 to 2025?"),
    ("en", "ratio", ["KONE"], ["operating_profit", "revenue"], [2024], "What was KONE's operating profit as a percentage of revenue in 2024?"),
]
PRACTICE_TRAPS = [
    ("en", "year", "Kesko", "revenue", "2019", "What was Kesko's revenue in 2019?"),
]


# Every lookup of an amount in euros, asked in the other language. In the first
# full run without tools, all 9 English ones had the wrong scale and all 8 Finnish
# ones were right. Asking the same figures the other way round shows whether the
# language matters. These are not part of the 50 questions.
SWAPPED_QUESTIONS = {
    "lookup-01": "Mikä oli KONEen liikevoitto vuonna 2024?",
    "lookup-02": "What was KONE's net cash flow from operating activities in 2024?",
    "lookup-03": "Kuinka suuri oli KONEen oma pääoma yhteensä vuoden 2025 lopussa?",
    "lookup-04": "What was Kesko's total equity at the end of 2025?",
    "lookup-06": "Mikä oli KONEen taseen loppusumma vuoden 2024 lopussa?",
    "lookup-07": "What was KONE's profit for the period in 2025?",
    "lookup-08": "Mikä oli KONEen liikevaihto vuonna 2025?",
    "lookup-09": "What was Kesko's revenue in 2025?",
    "lookup-10": "Mikä oli Keskon liikevoitto vuonna 2024?",
    "lookup-11": "What was Kesko's profit for the period in 2024?",
    "lookup-12": "Mikä oli Keskon taseen loppusumma vuoden 2025 lopussa?",
    "lookup-13": "Kuinka suuri oli Keskon liiketoiminnan rahavirta vuonna 2025?",
    "lookup-15": "Mikä oli Nesteen liikevaihto vuonna 2024?",
    "lookup-16": "What was Neste's operating profit in 2024?",
    "lookup-17": "Mikä oli Nesteen tilikauden voitto vuonna 2025?",
    "lookup-18": "What were Neste's total assets at the end of 2024?",
    "lookup-19": "What was Neste's net cash flow from operating activities in 2025?",
}


def read_figures(path: Path = HAND_CHECKED) -> dict[tuple[str, str, int], Decimal]:
    """Hand-checked figures in full euros, or euros per share."""
    figures = {}
    with path.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            scale = {"EUR million": 1_000_000, "EUR": 1}[row["unit"]]
            key = (row["company"], row["metric"], int(row["fiscal_year"]))
            figures[key] = Decimal(row["value"]) * scale
    return figures


def calculate(kind: str, companies: list, metrics: list, years: list, figures: dict) -> tuple:
    """Return the expected companies, value and unit."""
    unit = "EUR per share" if metrics[0] == "basic_eps" else "EUR"
    first = figures[companies[0], metrics[0], years[0]]
    if kind in ("change", "change_percent"):
        change = figures[companies[0], metrics[0], years[1]] - first
        if kind == "change":
            return companies, change, unit
        return companies, change / first * 100, "percent"
    if kind == "ratio":
        return companies, first / figures[companies[0], metrics[1], years[0]] * 100, "percent"
    if kind == "difference":
        return companies, first - figures[companies[1], metrics[0], years[0]], unit
    if kind == "highest":
        winner = max(companies, key=lambda name: figures[name, metrics[0], years[0]])
        return [winner], figures[winner, metrics[0], years[0]], unit
    raise ValueError(kind)


def number(value: Decimal) -> int | float:
    value = round(value, 4)
    return int(value) if value == value.to_integral_value() else float(value)


def build(
    figures: dict, lookups=LOOKUPS, calculations=CALCULATIONS, traps=TRAPS
) -> list[dict]:
    questions = []

    def add(type_: str, position: int, language: str, kind: str, question: str, expected: dict):
        questions.append(
            {
                "id": f"{type_}-{position:02}",
                "type": type_,
                "kind": kind,
                "language": language,
                "question": question,
                "expected": expected,
            }
        )

    for i, (language, company, metric, year, question) in enumerate(lookups, 1):
        expected = {
            "status": "answered",
            "company": [company],
            "metrics": [metric],
            "year": [year],
            "value": number(figures[company, metric, year]),
            "unit": "EUR per share" if metric == "basic_eps" else "EUR",
        }
        add("lookup", i, language, "one_figure", question, expected)

    for i, (language, kind, companies, metrics, years, question) in enumerate(calculations, 1):
        answer_companies, value, unit = calculate(kind, companies, metrics, years, figures)
        expected = {
            "status": "answered",
            "company": answer_companies,
            "metrics": metrics,
            "year": years,
            "value": number(value),
            "unit": unit,
        }
        add("calculation", i, language, kind, question, expected)

    for i, (language, kind, company, metric, period, question) in enumerate(traps, 1):
        expected = {
            "status": "not_found",
            "company": [company],
            "metrics": [metric],
            "period": period,
        }
        add("trap", i, language, f"missing_{kind}", question, expected)
    return questions


def build_practice(figures: dict) -> list[dict]:
    return build(figures, PRACTICE_LOOKUPS, PRACTICE_CALCULATIONS, PRACTICE_TRAPS)


def build_swapped(figures: dict) -> list[dict]:
    """The same figures and expected answers, with only the language changed."""
    return [
        question
        | {
            "id": f"swapped-{question['id']}",
            "language": {"en": "fi", "fi": "en"}[question["language"]],
            "question": SWAPPED_QUESTIONS[question["id"]],
        }
        for question in build(figures)
        if question["id"] in SWAPPED_QUESTIONS
    ]


def main() -> None:
    figures = read_figures()
    for path, questions in (
        (QUESTIONS, build(figures)),
        (PRACTICE, build_practice(figures)),
        (SWAPPED, build_swapped(figures)),
    ):
        lines = [json.dumps(question, ensure_ascii=False) for question in questions]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"{len(questions)} questions written to {path.as_posix()}")


if __name__ == "__main__":
    main()
