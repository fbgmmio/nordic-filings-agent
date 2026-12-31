"""Put the newest run of each setup side by side: uv run python -m benchmark.compare

Free: it only reads saved runs. For the practice runs, add --practice.

The saved answers are graded again with the current rules, so that both runs are
judged in the same way even if the grading changed after one of them.
"""

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

from benchmark.build import PRACTICE, QUESTIONS
from benchmark.run import RESULTS, read_questions
from benchmark.score import score, summarise

SETUPS = ("tools", "text")


class CannotCompare(Exception):
    """The two runs are missing, unfinished or too different to compare."""


def newest_run(setup: str, kind: str, results: Path = RESULTS) -> Path:
    """The newest finished run. Folder names start with the date and time."""
    folders = [f for f in results.glob(f"*_{kind}_{setup}") if (f / "summary.json").exists()]
    if not folders:
        raise CannotCompare(f"There is no finished {kind} run of the {setup} setup yet.")
    return max(folders, key=lambda folder: folder.name)


def load(folder: Path, questions: list[dict]) -> dict:
    """Read one run and grade its answers again."""
    text = (folder / "answers.jsonl").read_text(encoding="utf-8")
    lines = [json.loads(line) for line in text.splitlines()]
    final = {line["id"]: line for line in lines if line["graded"]}
    if final.keys() != {question["id"] for question in questions}:
        raise CannotCompare(f"{folder.name} does not have one graded answer for every question.")

    graded = []
    for question in questions:
        line = final[question["id"]]
        if (line["question"], line["expected"]) != (question["question"], question["expected"]):
            raise CannotCompare(f"{question['id']} has changed since {folder.name} was made.")
        attempts = [other for other in lines if other["id"] == question["id"]]
        graded.append(
            {
                "question": question,
                "score": score(question, line),
                "regraded": score(question, line) != line["score"],
                "answer": line["answer"],
                "attempts": len(attempts),
                "dollars": sum((Decimal(a["totals"]["dollars"]) for a in attempts), Decimal(0)),
                "seconds": line["totals"]["seconds"],
            }
        )
    # The limit per run only decides when to stop. Everything else must be the same.
    conditions = [
        {k: v for k, v in line["settings"].items() if k != "max_dollars_per_run"}
        for line in lines
    ]
    if any(condition != conditions[0] for condition in conditions):
        raise CannotCompare(f"The settings changed during {folder.name}.")
    return {
        "name": folder.name,
        "setup": lines[0]["setup"],
        "fake_model": any(line["fake_model"] for line in lines),
        "settings": conditions[0],
        "answer_rules": _answer_rules(lines[0]),
        "graded": graded,
    }


def compare(tools: dict, text: dict) -> str:
    """The comparison as Markdown."""
    if (tools["setup"], text["setup"]) != SETUPS:
        raise CannotCompare("One run of each setup is needed.")
    if tools["settings"] != text["settings"]:
        raise CannotCompare("The two runs used different models or settings.")
    if tools["answer_rules"] != text["answer_rules"]:
        raise CannotCompare("The rules for filling in the answer changed between the two runs.")

    runs = (tools, text)
    settings = tools["settings"]
    parts = [f"Model: `{settings['model']}`, effort {settings['effort']}. One run of each setup."]
    if any(run["fake_model"] for run in runs):
        parts.insert(0, "**REHEARSAL WITH A FAKE MODEL. These are not results.**")
    parts.append(_totals(runs))

    pairs = list(zip(tools["graded"], text["graded"], strict=True))
    right = [tuple(item["score"]["outcome"] == "correct" for item in pair) for pair in pairs]
    parts.append(
        f"Both right: {right.count((True, True))}. Only `tools` right: "
        f"{right.count((True, False))}. Only `text` right: {right.count((False, True))}. "
        f"Neither right: {right.count((False, False))}."
    )
    for title, wanted in (
        ("Only one setup was right", ((True, False), (False, True))),
        ("Neither setup was right", ((False, False),)),
    ):
        chosen = [pair for pair, result in zip(pairs, right, strict=True) if result in wanted]
        if chosen:
            parts.append(f"### {title}\n\n{_questions(chosen)}")

    names = " and ".join(f"`{run['name']}`" for run in runs)
    parts.append(f"Saved runs: {names}.")
    regraded = [
        f"{item['question']['id']} ({run['setup']})"
        for run in runs
        for item in run["graded"]
        if item["regraded"]
    ]
    if regraded:
        parts.append(
            "Graded differently now than when the run was saved, because the grading "
            f"rules changed: {', '.join(regraded)}."
        )
    return "\n\n".join(parts)


def _answer_rules(line: dict) -> str:
    """The part of the instructions that must be the same in both setups."""
    rules = line["instructions"].partition("How to fill in the answer:")[2]
    return rules.replace("the tools", "the source").replace("the pages", "the source")


def _totals(runs: tuple) -> str:
    summaries = [summarise(run["graded"]) for run in runs]
    everything = [summary["all"] for summary in summaries]
    rows = [("**Correct**", [f"**{_share(row)}**" for row in everything])]
    for group, names in (
        ("type", {"lookup": "lookups", "calculation": "calculations", "trap": "traps"}),
        ("language", {"en": "English", "fi": "Finnish"}),
    ):
        for key, name in names.items():
            if key in summaries[0][group]:
                rows.append((f"Correct: {name}", [_share(s[group][key]) for s in summaries]))
    rows += [
        ("Wrong answer given", [row["wrong"] for row in everything]),
        ("Of those, wrong only in scale", [row["wrong_scale_only"] for row in everything]),
        (
            "Correct if scale mistakes are ignored",
            [_share(row, row["wrong_scale_only"]) for row in everything],
        ),
        ("Said not found, but there is an answer", [row["missed"] for row in everything]),
        ("Stopped by a limit or a failure", [row["stopped"] for row in everything]),
        ("Asked again after a failure", [_count_again(run) for run in runs]),
        ("Total cost", [f"${_dollars(run):.4f}" for run in runs]),
        ("Cost per question", [f"${_dollars(run) / len(run['graded']):.5f}" for run in runs]),
        ("Average time per question", [f"{_seconds(run):.1f} s" for run in runs]),
    ]
    return _table(("", "`tools`", "`text`"), [(name, *cells) for name, cells in rows])


def _questions(pairs: list[tuple]) -> str:
    rows = [
        (tools["question"]["id"], tools["question"]["question"], _describe(tools), _describe(text))
        for tools, text in pairs
    ]
    return _table(("Id", "Question", "`tools`", "`text`"), rows)


def _describe(item: dict) -> str:
    outcome, problems = item["score"]["outcome"], item["score"]["problems"]
    if outcome == "correct":
        return outcome
    if outcome == "missed":
        return "said not found"
    text = f"{outcome} ({', '.join(problems)})"
    if outcome == "wrong":
        text += f": {item['answer']['value']} {item['answer']['unit']}"
    return text


def _share(row: dict, extra: int = 0) -> str:
    correct = row["correct"] + extra
    return f"{correct} of {row['questions']} ({correct / row['questions']:.0%})"


def _count_again(run: dict) -> int:
    return sum(item["attempts"] > 1 for item in run["graded"])


def _dollars(run: dict) -> Decimal:
    return sum((item["dollars"] for item in run["graded"]), Decimal(0))


def _seconds(run: dict) -> float:
    return sum(item["seconds"] for item in run["graded"]) / len(run["graded"])


def _table(header: tuple, rows: list[tuple]) -> str:
    lines = [header, ("---",) * len(header), *rows]
    return "\n".join(
        "| " + " | ".join(str(cell).replace("|", "\\|") for cell in line) + " |" for line in lines
    )


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Compare the newest run of each setup.")
    parser.add_argument("--practice", action="store_true", help="the practice runs")
    options = parser.parse_args()
    kind = "practice" if options.practice else "full"
    questions = read_questions(PRACTICE if options.practice else QUESTIONS)
    try:
        print(compare(*(load(newest_run(setup, kind), questions) for setup in SETUPS)))
    except CannotCompare as problem:
        sys.exit(str(problem))


if __name__ == "__main__":
    main()
