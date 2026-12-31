"""Run questions through one setup and grade them.

    uv run python -m benchmark.run tools --practice --max-dollars 0.02
    uv run python -m benchmark.run text --max-dollars 0.20

This uses a paid model. The run stops asking when the dollar limit is reached.
A question that fails because of the connection or the API is asked again, at
most twice. Every attempt is saved, and only the last one is graded.
"""

import argparse
import asyncio
import json
import sys
from contextlib import AsyncExitStack
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from mcp import Client

from agent.loop import ask, to_json
from agent.main import PROJECT, lookup_server
from agent.model import ClaudeModel, ModelError, read_key
from agent.settings import Settings
from agent.spending import Spending
from benchmark.build import PRACTICE, QUESTIONS, SWAPPED
from benchmark.score import score, summarise
from benchmark.text import build_text, find_statements

RESULTS = PROJECT / "results" / "benchmark"
ATTEMPTS = 3
SECONDS_BETWEEN_ATTEMPTS = 20


def read_questions(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


async def ask_all(questions, model, source, settings, save, wait=asyncio.sleep) -> list[dict]:
    """Ask every question in order. Returns one graded item for each."""
    spending = Spending(settings)
    graded = []
    for question in questions:
        dollars = Decimal(0)
        for attempt in range(1, ATTEMPTS + 1):
            result = await ask(question["question"], model, source, settings, spending)
            dollars += result["totals"]["dollars"]
            grade = score(question, result)
            failed = result["status"] == "stopped" and result["stopped"]["reason"] == "model_error"
            again = failed and attempt < ATTEMPTS
            save(
                {
                    "id": question["id"],
                    "attempt": attempt,
                    "graded": not again,
                    "score": grade,
                    "expected": question["expected"],
                    **result,
                }
            )
            if not again:
                break
            await wait(SECONDS_BETWEEN_ATTEMPTS)
        graded.append(
            {
                "question": question,
                "score": grade,
                "attempts": attempt,
                "dollars": dollars,
                "seconds": result["totals"]["seconds"],
            }
        )
        problems = ", ".join(grade["problems"])
        print(f"{question['id']:<16}{grade['outcome']:<9}{problems}", flush=True)
    return graded


def make_summary(setup: str, settings: Settings, model, graded: list[dict]) -> dict:
    dollars = sum((item["dollars"] for item in graded), Decimal(0))
    return {
        "setup": setup,
        "model": settings.model,
        "fake_model": model.is_fake,
        "scores": summarise(graded),
        "asked_again": sum(item["attempts"] > 1 for item in graded),
        "dollars": dollars,
        "dollars_per_question": dollars / len(graded),
        "seconds_per_question": round(sum(i["seconds"] for i in graded) / len(graded), 2),
    }


def print_summary(summary: dict) -> None:
    print(f"\n{'':<14}{'asked':>7}{'correct':>9}{'wrong':>7}{'missed':>8}{'stopped':>9}")
    rows = {"all": summary["scores"]["all"]}
    rows |= summary["scores"]["type"] | summary["scores"]["language"]
    for name, row in rows.items():
        print(
            f"{name:<14}{row['questions']:>7}{row['correct']:>9}{row['wrong']:>7}"
            f"{row['missed']:>8}{row['stopped']:>9}"
        )
    everything = rows["all"]
    scale_only = everything["wrong_scale_only"]
    print(
        f"\nWrong only in scale, such as millions given as euros: {scale_only}. "
        f"Without those mistakes: {everything['correct'] + scale_only} correct."
    )
    print(
        f"${summary['dollars']:.4f} in total, {summary['seconds_per_question']} s per question, "
        f"{summary['asked_again']} asked again"
    )


async def run(setup: str, questions: list[dict], model, settings: Settings, folder: Path) -> dict:
    folder.mkdir(parents=True)

    def save(line: dict) -> None:
        compact = json.dumps(json.loads(to_json(line)), ensure_ascii=False)
        with (folder / "answers.jsonl").open("a", encoding="utf-8") as file:
            file.write(compact + "\n")

    async with AsyncExitStack() as stack:
        if setup == "text":
            source = build_text(find_statements())
        else:
            source = await stack.enter_async_context(Client(lookup_server()))
        graded = await ask_all(questions, model, source, settings, save)
    summary = make_summary(setup, settings, model, graded)
    (folder / "summary.json").write_text(to_json(summary) + "\n", encoding="utf-8")
    return summary


async def run_paid(setup: str, questions: list[dict], settings: Settings, folder: Path) -> dict:
    model = ClaudeModel(read_key(PROJECT / ".env"))
    try:
        return await run(setup, questions, model, settings, folder)
    finally:
        await model.close()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Run and grade the benchmark questions.")
    parser.add_argument("setup", choices=["tools", "text"])
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--practice", action="store_true", help="the practice questions only")
    which.add_argument(
        "--swapped", action="store_true", help="17 lookups asked in the other language"
    )
    parser.add_argument("--max-dollars", type=Decimal, required=True, help="limit for this run")
    options = parser.parse_args()

    settings = replace(Settings(), max_dollars_per_run=options.max_dollars)
    if options.practice:
        kind, path = "practice", PRACTICE
    elif options.swapped:
        kind, path = "swapped", SWAPPED
    else:
        kind, path = "full", QUESTIONS
    questions = read_questions(path)
    folder = RESULTS / f"{datetime.now():%Y-%m-%d_%H%M%S}_{kind}_{options.setup}"
    print(f"{len(questions)} questions, setup: {options.setup}, {settings.model}\n")
    try:
        summary = asyncio.run(run_paid(options.setup, questions, settings, folder))
    except ModelError as error:
        sys.exit(str(error))
    print_summary(summary)
    print(f"\nSaved in {folder.relative_to(PROJECT).as_posix()}")


if __name__ == "__main__":
    main()
