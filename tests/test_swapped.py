"""Tests for the lookups asked in the other language. Free: no real model."""

from test_benchmark import right_answer

from benchmark import build, run
from benchmark.score import score

QUESTIONS = {question["id"]: question for question in build.build(build.read_figures())}
SWAPPED = build.build_swapped(build.read_figures())


def test_the_file_is_up_to_date():
    assert run.read_questions(build.SWAPPED) == SWAPPED


def test_every_lookup_in_euros_is_included_once():
    euros = [
        id_
        for id_, question in QUESTIONS.items()
        if question["type"] == "lookup" and question["expected"]["unit"] == "EUR"
    ]
    assert [question["id"] for question in SWAPPED] == [f"swapped-{id_}" for id_ in euros]
    languages = [question["language"] for question in SWAPPED]
    assert (languages.count("fi"), languages.count("en")) == (9, 8)


def test_only_the_language_and_wording_change():
    asked = {question["question"] for question in QUESTIONS.values()}
    for question in SWAPPED:
        original = QUESTIONS[question["id"].removeprefix("swapped-")]
        assert question["expected"] == original["expected"]
        assert question["language"] != original["language"]
        assert question["question"] not in asked


def test_the_wording_names_the_right_company_metric_and_year():
    words = {
        "revenue": ("liikevaihto", "revenue"),
        "operating_profit": ("liikevoitto", "operating profit"),
        "profit": ("tilikauden voitto", "profit for the period"),
        "total_assets": ("taseen loppusumma", "total assets"),
        "total_equity": ("oma pääoma yhteensä", "total equity"),
        "operating_cash_flow": ("liiketoiminnan rahavirta", "net cash flow from operating"),
    }
    names = {"KONE": ("KONEen", "KONE's"), "Kesko": ("Keskon", "Kesko's")}
    names["Neste"] = ("Nesteen", "Neste's")
    for question in SWAPPED:
        expected, text = question["expected"], question["question"]
        which = 0 if question["language"] == "fi" else 1
        assert names[expected["company"][0]][which] in text
        assert words[expected["metrics"][0]][which] in text
        assert str(expected["year"][0]) in text


def test_the_right_answers_are_graded_as_correct():
    for question in SWAPPED:
        answer = right_answer(question)
        result = {"status": "answered", "answer": answer, "stopped": None}
        assert score(question, result)["outcome"] == "correct"
