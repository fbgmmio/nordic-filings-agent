"""Checks on the question set itself."""

import json
from collections import Counter
from decimal import Decimal

import pytest

from benchmark import build
from pipeline.database import DATABASE
from server import lookup

QUESTIONS = [
    json.loads(line) for line in build.QUESTIONS.read_text(encoding="utf-8").splitlines()
]
# Used to try out the agent before the benchmark, so not allowed in it.
TRIED_BEFORE = {
    "What was KONE's revenue in 2024?",
    "Mikä oli Nesteen tilikauden tulos vuonna 2024?",
    "By what percentage did Kesko's operating profit grow from 2024 to 2025?",
    "What was KONE's operating profit as a percentage of revenue in 2024?",
    "What was Kesko's revenue in 2019?",
}


def of_type(name: str) -> list[dict]:
    return [question for question in QUESTIONS if question["type"] == name]


@pytest.fixture
def db():
    if not DATABASE.exists():
        pytest.skip("no database")
    connection = lookup.open_read_only(DATABASE)
    yield connection
    connection.close()


def test_the_file_matches_the_code_and_the_hand_checked_figures():
    assert QUESTIONS == build.build(build.read_figures())


def test_number_of_questions():
    assert Counter(q["type"] for q in QUESTIONS) == {"lookup": 20, "calculation": 15, "trap": 15}
    assert Counter(q["language"] for q in QUESTIONS) == {"en": 25, "fi": 25}


def test_no_question_twice_or_tried_before():
    texts = {q["question"] for q in QUESTIONS}
    assert len(texts) == len({q["id"] for q in QUESTIONS}) == 50
    assert not texts & TRIED_BEFORE


def test_calculations_with_simple_numbers():
    figures = {
        ("A", "revenue", 2024): Decimal(200),
        ("A", "revenue", 2025): Decimal(150),
        ("B", "revenue", 2025): Decimal(400),
        ("A", "profit", 2025): Decimal(30),
    }

    def calculate(kind, companies, metrics, years):
        return build.calculate(kind, companies, metrics, years, figures)

    assert calculate("change", ["A"], ["revenue"], [2024, 2025]) == (["A"], -50, "EUR")
    assert calculate("change_percent", ["A"], ["revenue"], [2024, 2025]) == (["A"], -25, "percent")
    assert calculate("ratio", ["A"], ["profit", "revenue"], [2025]) == (["A"], 20, "percent")
    assert calculate("difference", ["B", "A"], ["revenue"], [2025]) == (["B", "A"], 250, "EUR")
    assert calculate("highest", ["A", "B"], ["revenue"], [2025]) == (["B"], 400, "EUR")


def test_the_tools_have_every_figure_a_question_needs(db):
    """Not where the answers come from: only a check that both sources agree."""
    for q in of_type("lookup"):
        expected = q["expected"]
        found = lookup.get_figure(
            db, expected["company"][0], expected["metrics"][0], expected["year"][0]
        )
        assert (found["value"], found["unit"]) == (expected["value"], expected["unit"]), q["id"]
    for q in of_type("calculation"):
        if q["kind"] in ("change", "change_percent"):
            expected = q["expected"]
            found = lookup.compare_years(
                db, expected["company"][0], expected["metrics"][0], *expected["year"]
            )
            value = found["change"]["value"] if q["kind"] == "change" else found["change_percent"]
            assert value == pytest.approx(expected["value"], abs=0.005), q["id"]
            assert "restated" not in found, q["id"]


def test_the_tools_do_not_have_the_trap_answers(db):
    for q in of_type("trap"):
        if q["kind"] == "missing_quarter":
            continue  # the tools have full years only, so there is nothing to ask them
        expected = q["expected"]
        first_year = int(expected["period"].split(" to ")[0])
        found = lookup.get_figure(db, expected["company"][0], expected["metrics"][0], first_year)
        assert found["status"] == "not_found", q["id"]
