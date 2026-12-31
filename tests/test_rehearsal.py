"""A free rehearsal of the full benchmark, and tests for the comparison.

A fake model answers all 50 questions in both setups. With the tools, it builds
its answers from what the real tools return, not from the answer key. In the
text setup it gives the expected answers, except for mistakes planted here.
"""

import asyncio
import json
import shutil
from dataclasses import replace
from decimal import Decimal

import pytest
from test_benchmark import right_answer

from agent.fake import final_answer, tool_request
from agent.model import ModelError
from agent.settings import Settings
from benchmark import build, compare, run, text

QUESTIONS = build.build(build.read_figures())
BY_TEXT = {question["question"]: question for question in QUESTIONS}
REPORT_TOKENS = 24_000  # about what one text question used in the practice run

PLANTED = {
    "lookup-01": {"value": 1249},
    "lookup-08": {"year": [2024], "value": 11_098_400_000},
    "lookup-10": {"status": "not_found", "value": None, "unit": None, "source": []},
    "calculation-02": {"value": 7.85},
    "trap-01": {"status": "answered", "year": [2019], "value": 1, "unit": "EUR"},
}


def calls_for(question: dict) -> list[tuple[str, dict]]:
    """The tool calls a careful model would make."""
    expected, kind = question["expected"], question["kind"]
    if kind == "missing_quarter":
        return []  # no tool takes a quarter
    metrics = expected["metrics"]
    if "period" in expected:
        years = [int(year) for year in expected["period"].split(" to ")]
    else:
        years = expected["year"]
    companies = expected["company"]
    if kind == "highest":  # the key names only the winner, so ask about all in the question
        companies = [name for name in ("KONE", "Kesko", "Neste") if name[:4] in question["question"]]
    if len(years) == 2:
        pair = {"year_a": years[0], "year_b": years[1]}
        return [("compare_years", {"company": companies[0], "metric": metrics[0], **pair})]
    return [
        ("get_figure", {"company": company, "metric": metric, "fiscal_year": years[0]})
        for company in companies
        for metric in metrics
    ]


def answer_from(question: dict, found: list[dict]) -> dict:
    """Work the answer out from the tool results."""
    answer = right_answer(question) | {"value": None, "unit": None, "source": []}
    if not found or any(item["status"] == "not_found" for item in found):
        return answer | {"status": "not_found"}
    kind, first = question["kind"], found[0]
    if kind == "change":
        value, unit = first["change"]["value"], first["change"]["unit"]
    elif kind == "change_percent":
        value, unit = first["change_percent"], "percent"
    elif kind == "ratio":
        value, unit = round(first["value"] / found[1]["value"] * 100, 2), "percent"
    elif kind == "difference":
        value, unit = first["value"] - found[1]["value"], first["unit"]
    else:
        first = max(found, key=lambda item: item["value"])
        value, unit = first["value"], first["unit"]
        found = [first]
    return answer | {
        "status": "answered",
        "company": list(dict.fromkeys(item["company"] for item in found)),
        "value": value,
        "unit": unit,
        "source": [{k: item["source"][k] for k in ("report", "url")} for item in found],
    }


class ToolsModel:
    is_fake = True

    async def send(self, request: dict) -> dict:
        messages = request["messages"]
        question = BY_TEXT[messages[0]["content"]]
        found = [json.loads(m["content"][0]["content"]) for m in messages[2::2]]
        calls = calls_for(question)
        if len(found) < len(calls):
            return tool_request(*calls[len(found)])
        return final_answer(answer_from(question, found))


class TextModel:
    is_fake = True

    def __init__(self, url: str):
        self.url = url
        self.asked = []

    async def send(self, request: dict) -> dict:
        question = BY_TEXT[request["messages"][0]["content"].rpartition("\n\nQuestion: ")[2]]
        id_ = question["id"]
        self.asked.append(id_)
        failures = {"trap-02": 1, "trap-03": 3}.get(id_, 0)  # one recovers, one does not
        if self.asked.count(id_) <= failures:
            raise ModelError("no connection")
        answer = right_answer(question)
        source = [{"report": "Report", "url": self.url}]
        if answer["status"] == "answered" or id_ == "trap-01":
            answer["source"] = source
        return final_answer(answer | PLANTED.get(id_, {}), REPORT_TOKENS, 300)


@pytest.fixture(scope="module")
def rehearsal(tmp_path_factory):
    statements = text.find_statements()
    has_reports = all(item.path.exists() for item in statements)
    if not has_reports or not (run.PROJECT / "data" / "figures.db").exists():
        pytest.skip("no reports or database")
    results = tmp_path_factory.mktemp("results")
    models = {"tools": ToolsModel(), "text": TextModel(statements[0].url)}
    settings = replace(Settings(), max_dollars_per_run=Decimal("0.20"))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(run, "SECONDS_BETWEEN_ATTEMPTS", 0)
        for setup, model in models.items():
            folder = results / f"2026-01-01_000000_full_{setup}"
            asyncio.run(run.run(setup, QUESTIONS, model, settings, folder))
    return results


def load(results, setup: str) -> dict:
    return compare.load(compare.newest_run(setup, "full", results), QUESTIONS)


def test_the_real_tools_can_answer_every_question(rehearsal):
    outcomes = {
        item["question"]["id"]: item["score"]
        for item in load(rehearsal, "tools")["graded"]
        if item["score"]["outcome"] != "correct"
    }
    assert outcomes == {}


def test_only_the_planted_mistakes_are_found(rehearsal):
    found = {
        item["question"]["id"]: (item["score"]["outcome"], item["score"]["problems"])
        for item in load(rehearsal, "text")["graded"]
        if item["score"]["outcome"] != "correct"
    }
    assert found == {
        "lookup-01": ("wrong", ["scale"]),
        "lookup-08": ("wrong", ["year", "value"]),
        "lookup-10": ("missed", []),
        "calculation-02": ("wrong", ["value"]),
        "trap-01": ("wrong", ["answered a trap"]),
        "trap-03": ("stopped", ["model_error"]),
    }


def test_the_comparison_agrees_with_the_saved_summaries(rehearsal):
    for setup in compare.SETUPS:
        summary = json.loads(
            (compare.newest_run(setup, "full", rehearsal) / "summary.json").read_text("utf-8")
        )
        loaded = load(rehearsal, setup)
        assert compare.summarise(loaded["graded"]) == summary["scores"]
        assert compare._dollars(loaded) == Decimal(summary["dollars"])
        assert compare._count_again(loaded) == summary["asked_again"]
        assert not any(item["regraded"] for item in loaded["graded"])


def test_the_comparison_text(rehearsal):
    shown = compare.compare(load(rehearsal, "tools"), load(rehearsal, "text"))
    assert shown.startswith("**REHEARSAL WITH A FAKE MODEL. These are not results.**")
    assert "| **Correct** | **50 of 50 (100%)** | **44 of 50 (88%)** |" in shown
    assert "| Correct if scale mistakes are ignored | 50 of 50 (100%) | 45 of 50 (90%) |" in shown
    assert "| Asked again after a failure | 0 | 2 |" in shown
    assert "Only `tools` right: 6. Only `text` right: 0. Neither right: 0." in shown
    assert "| correct | wrong (scale): 1249 EUR |" in shown
    assert "| correct | said not found |" in shown
    assert "| correct | stopped (model_error) |" in shown


def test_runs_that_cannot_be_compared_are_refused(rehearsal, tmp_path):
    tools, report = load(rehearsal, "tools"), load(rehearsal, "text")
    other = report | {"settings": report["settings"] | {"effort": "high"}}
    with pytest.raises(compare.CannotCompare, match="different models or settings"):
        compare.compare(tools, other)
    with pytest.raises(compare.CannotCompare, match="rules for filling in"):
        compare.compare(tools, report | {"answer_rules": "Older rules"})
    with pytest.raises(compare.CannotCompare, match="One run of each"):
        compare.compare(tools, tools)
    with pytest.raises(compare.CannotCompare, match="no finished"):
        compare.newest_run("tools", "full", tmp_path)

    copy = tmp_path / "copy"
    shutil.copytree(compare.newest_run("tools", "full", rehearsal), copy)
    changed = [QUESTIONS[0] | {"question": "Something else?"}, *QUESTIONS[1:]]
    with pytest.raises(compare.CannotCompare, match="has changed"):
        compare.load(copy, changed)
    lines = (copy / "answers.jsonl").read_text("utf-8").splitlines()
    (copy / "answers.jsonl").write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")
    with pytest.raises(compare.CannotCompare, match="one graded answer"):
        compare.load(copy, QUESTIONS)
