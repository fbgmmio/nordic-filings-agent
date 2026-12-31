"""Tests for the grading, the text setup and the runner. Free: no real model."""

import asyncio
import json
from decimal import Decimal

import pytest

from agent.fake import FakeModel, final_answer, stopped_reply, tool_request
from agent.loop import ReportText
from agent.model import ModelError
from agent.settings import INSTRUCTIONS, Settings, text_instructions
from agent.spending import Spending
from benchmark import build, run, text
from benchmark.score import score, summarise
from server.lookup import METRICS

QUESTIONS = {q["id"]: q for q in build.build(build.read_figures())}
URL = "https://example.com/report.pdf"


def right_answer(question: dict) -> dict:
    expected = question["expected"]
    if expected["status"] == "not_found":
        return {
            "status": "not_found",
            "company": expected["company"],
            "metric": expected["metrics"][0],
            "year": [],
            "value": None,
            "unit": None,
            "source": [],
            "explanation": "It is not there.",
        }
    metric = "_to_".join(expected["metrics"])
    if question["kind"] in ("change", "change_percent"):
        metric += "_" + question["kind"]
    return {
        "status": "answered",
        "company": expected["company"],
        "metric": metric,
        "year": expected["year"],
        "value": expected["value"],
        "unit": expected["unit"],
        "source": [{"report": "Report", "url": URL}],
        "explanation": "It is there.",
    }


def grade(id_: str, **changes) -> dict:
    answer = right_answer(QUESTIONS[id_]) | changes
    return score(QUESTIONS[id_], {"status": answer["status"], "answer": answer, "stopped": None})


def stopped(reason: str) -> dict:
    return {"status": "stopped", "answer": None, "stopped": {"reason": reason, "detail": "x"}}


@pytest.mark.parametrize("id_", QUESTIONS)
def test_the_right_answer_is_correct_for_every_question(id_):
    assert grade(id_) == {"outcome": "correct", "problems": []}


@pytest.mark.parametrize("id_", QUESTIONS)
def test_stopped_is_never_correct(id_):
    for reason in ("spending_limit", "step_limit", "model_error", "invalid_answer"):
        assert score(QUESTIONS[id_], stopped(reason)) == {
            "outcome": "stopped",
            "problems": [reason],
        }


def test_answering_a_trap_is_wrong_and_not_found_is_missed_elsewhere():
    trap = grade("trap-01", status="answered", value=1, unit="EUR")
    assert trap == {"outcome": "wrong", "problems": ["answered a trap"]}
    assert grade("lookup-01", status="not_found") == {"outcome": "missed", "problems": []}


@pytest.mark.parametrize(
    ("id_", "changes", "problems"),
    [
        # The pairs that the value alone cannot tell apart
        ("lookup-01", {"metric": "operating_cash_flow", "value": 1_249_300_000}, ["metric"]),
        ("lookup-03", {"company": ["Kesko"], "value": 2_826_700_000}, ["company"]),
        ("lookup-08", {"year": [2024], "value": 11_098_400_000}, ["year", "value"]),
        ("lookup-07", {"metric": "operating_profit"}, ["metric"]),
        ("lookup-01", {"unit": "percent"}, ["unit"]),
        ("lookup-01", {"value": 1249}, ["scale"]),
        ("lookup-01", {"value": 1_249_000}, ["scale"]),
        ("lookup-01", {"value": 1_249_000_000, "unit": "EUR million"}, ["scale"]),
        ("lookup-01", {"value": 1300}, ["value"]),
        ("lookup-01", {"value": -1249}, ["value"]),
        ("lookup-01", {"value": 1249, "company": ["Kesko"]}, ["company", "scale"]),
        ("lookup-05", {"value": 0.00189}, ["value"]),
        ("calculation-08", {"value": 0.050606}, ["value"]),
        ("lookup-20", {"value": 0.12}, ["value"]),
        ("calculation-02", {"value": 7.85}, ["value"]),
        ("calculation-05", {"value": 103_000_000}, ["value"]),
        ("calculation-08", {"metric": "operating_profit"}, ["metric"]),
        ("calculation-12", {"company": ["KONE", "Kesko"]}, ["company"]),
        ("calculation-12", {"company": ["Kesko"], "value": 631_300_000}, ["company", "value"]),
        ("calculation-14", {"company": ["Kesko"]}, ["company"]),
        ("calculation-01", {"unit": "percentage points"}, ["unit"]),
    ],
)
def test_wrong_answers(id_, changes, problems):
    assert grade(id_, **changes) == {"outcome": "wrong", "problems": problems}


@pytest.mark.parametrize(
    ("id_", "changes"),
    [
        ("lookup-01", {"value": 1249.0, "unit": "EUR million"}),
        ("lookup-01", {"company": ["KONE Oyj"], "metric": "Operating profit"}),
        ("lookup-05", {"unit": "EUR"}),
        ("calculation-01", {"value": 1.3, "unit": "%"}),
        ("calculation-14", {"metric": "revenue_difference", "company": ["KONE", "Kesko"]}),
        ("calculation-04", {"year": [2025, 2024]}),
    ],
)
def test_other_ways_to_write_a_right_answer(id_, changes):
    assert grade(id_, **changes)["outcome"] == "correct"


@pytest.mark.parametrize("unit", ["EUR million", "MEUR", "€ million", "million euros"])
def test_every_amount_can_be_given_in_millions(unit):
    amounts = [id_ for id_, q in QUESTIONS.items() if q["expected"].get("unit") == "EUR"]
    assert len(amounts) == 24  # 17 lookups and 7 calculations
    for id_ in amounts:
        value = QUESTIONS[id_]["expected"]["value"] / 1_000_000
        assert grade(id_, value=value, unit=unit)["outcome"] == "correct"
        assert grade(id_, value=value)["problems"] == ["scale"]


def test_tolerances_at_the_limit():
    exact = 11_245_200_000
    assert grade("lookup-08", value=exact * 1.005)["outcome"] == "correct"
    assert grade("lookup-08", value=exact * 1.0051)["outcome"] == "wrong"
    exact = QUESTIONS["calculation-08"]["expected"]["value"]
    assert grade("calculation-08", value=exact - 0.1)["outcome"] == "correct"
    assert grade("calculation-08", value=exact - 0.101)["outcome"] == "wrong"


def test_summary_counts_by_type_and_language():
    graded = [
        {"question": QUESTIONS["lookup-01"], "score": grade("lookup-01")},
        {"question": QUESTIONS["lookup-02"], "score": grade("lookup-02", status="not_found")},
        {"question": QUESTIONS["trap-01"], "score": score(QUESTIONS["trap-01"], stopped("x"))},
        {"question": QUESTIONS["lookup-03"], "score": grade("lookup-03", value=2826.8)},
    ]
    summary = summarise(graded)
    assert summary["all"] == {
        "questions": 4,
        "correct": 1,
        "wrong": 1,
        "missed": 1,
        "stopped": 1,
        "wrong_scale_only": 1,
    }
    assert summary["type"]["lookup"]["correct"] == 1
    assert summary["language"]["fi"]["missed"] == 1


# The text setup


def test_both_setups_get_the_same_answer_rules_and_metric_names():
    rules = text_instructions(METRICS)
    ours, theirs = (s.split("How to fill in the answer:")[1] for s in (INSTRUCTIONS, rules))
    assert ours.replace("the tools", "X") == theirs.replace("the pages", "X")
    assert all(name in rules and meaning in rules for name, meaning in METRICS.items())
    assert "tool" not in rules


@pytest.fixture(scope="module")
def report_text() -> ReportText:
    statements = text.find_statements()
    if not all(item.path.exists() for item in statements):
        pytest.skip("reports not downloaded")
    return text.build_text(statements)


def test_text_has_twenty_labelled_pages_and_every_hand_checked_figure(report_text):
    pages = {}
    for part in report_text.text.split("=== ")[1:]:
        label, _, body = part.partition("\n")
        pages[label.strip()] = body
    assert len(pages) == 20
    with build.HAND_CHECKED.open(encoding="utf-8") as file:
        for row in build.csv.DictReader(file):
            label = f"{row['company']} {row['fiscal_year']} annual report, page {row['pdf_page']}"
            decimals = len(row["value"].partition(".")[2])
            printed = f"{Decimal(row['value']):,.{decimals}f}"
            assert printed in pages[label], (label, row["metric"])


def test_text_setup_sends_the_text_and_no_tools(tmp_path):
    source = ReportText("PAGES", frozenset({URL}), "RULES", {"sha256": "abc"})
    fake = FakeModel(final_answer(right_answer(QUESTIONS["lookup-01"])))
    settings = Settings()
    result = asyncio.run(run.ask("Question?", fake, source, settings, Spending(settings)))
    assert result["status"] == "answered"
    assert (result["setup"], result["instructions"], result["tools"]) == ("text", "RULES", [])
    assert result["report_text"] == {"sha256": "abc"}
    request = fake.requests[0]
    assert "tools" not in request
    assert request["system"] == "RULES"
    assert request["messages"][0]["content"] == "PAGES\n\nQuestion: Question?"


def test_real_text_fits_the_limit_per_question(report_text):
    settings = Settings()
    request = {
        "max_tokens": settings.max_output_tokens,
        "system": report_text.instructions,
        "messages": [{"role": "user", "content": report_text.text}],
    }
    assert Spending(settings).highest_cost(request) < settings.max_dollars_per_question / 2


# The runner


def ask_all(questions: list[str], fake, settings=Settings()):
    source = ReportText("PAGES", frozenset({URL}), "RULES", {})
    saved, waits = [], []

    async def wait(seconds):
        waits.append(seconds)

    chosen = [QUESTIONS[id_] for id_ in questions]
    graded = asyncio.run(run.ask_all(chosen, fake, source, settings, saved.append, wait))
    return graded, saved, waits


def test_connection_failure_is_asked_again_and_both_attempts_are_saved():
    right = final_answer(right_answer(QUESTIONS["trap-01"]))
    graded, saved, waits = ask_all(["trap-01"], FakeModel(ModelError("no connection"), right))
    assert graded[0]["score"]["outcome"] == "correct"
    assert graded[0]["attempts"] == 2
    assert [(line["attempt"], line["graded"], line["status"]) for line in saved] == [
        (1, False, "stopped"),
        (2, True, "not_found"),
    ]
    assert len(waits) == 1


def test_gives_up_after_three_attempts():
    graded, saved, _ = ask_all(["trap-01"], FakeModel(*[ModelError("no connection")] * 3))
    assert graded[0]["score"]["outcome"] == "stopped"
    assert [line["graded"] for line in saved] == [False, False, True]


def test_a_bad_answer_is_not_asked_again():
    fake = FakeModel(stopped_reply("max_tokens"), final_answer(right_answer(QUESTIONS["trap-01"])))
    graded, saved, _ = ask_all(["trap-01"], fake)
    assert graded[0]["score"]["outcome"] == "stopped"
    assert len(saved) == 1


def test_run_limit_stops_the_rest():
    fake = FakeModel(final_answer(right_answer(QUESTIONS["lookup-01"])))
    settings = Settings(max_dollars_per_run=Decimal("0.0025"))
    graded, _, _ = ask_all(["lookup-01", "trap-01", "trap-02"], fake, settings)
    assert [item["score"]["outcome"] for item in graded] == ["correct", "stopped", "stopped"]
    assert len(fake.requests) == 1


def test_a_whole_run_with_the_real_tools(tmp_path):
    if not (run.PROJECT / "data" / "figures.db").exists():
        pytest.skip("no database")

    def answer(request):
        found = json.loads(request["messages"][-1]["content"][0]["content"])
        source = {"report": found["source"]["report"], "url": found["source"]["url"]}
        return final_answer(right_answer(QUESTIONS["lookup-01"]) | {"source": [source]})

    arguments = {"company": "KONE", "metric": "operating_profit", "fiscal_year": 2024}
    fake = FakeModel(tool_request("get_figure", arguments), answer)
    folder = tmp_path / "run"
    summary = asyncio.run(run.run("tools", [QUESTIONS["lookup-01"]], fake, Settings(), folder))
    assert summary["scores"]["all"]["correct"] == 1
    assert summary["fake_model"] is True
    line = json.loads((folder / "answers.jsonl").read_text(encoding="utf-8"))
    assert line["model"] == "claude-haiku-5-5" and line["instructions"] == INSTRUCTIONS
    assert json.loads((folder / "summary.json").read_text(encoding="utf-8"))["setup"] == "tools"
