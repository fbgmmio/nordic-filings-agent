"""Ask one question: uv run python -m agent.main "What was KONE's revenue in 2025?"

This uses a paid model. For a free example with a fake model: --demo
"""

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

from mcp import Client, StdioServerParameters

from agent.fake import FakeModel, final_answer, tool_request
from agent.loop import ask, to_json
from agent.model import ClaudeModel, ModelError, read_key
from agent.settings import Settings
from agent.spending import Spending

PROJECT = Path(__file__).parents[2]
RESULTS = PROJECT / "results" / "answers"
DEMO_QUESTION = "By what percentage did Kesko's operating profit grow from 2024 to 2025?"


def lookup_server() -> StdioServerParameters:
    """Start the MCP server as a separate program. It is not given the API key."""
    return StdioServerParameters(
        command=sys.executable, args=["-m", "server.main"], cwd=PROJECT
    )


def demo_model() -> FakeModel:
    """Replies written in advance. The tool and its figures are real."""

    def answer(request: dict) -> dict:
        found = json.loads(request["messages"][-1]["content"][0]["content"])
        source = found["source"]
        return final_answer(
            {
                "status": "answered",
                "company": [found["company"]],
                "metric": "operating_profit_change_percent",
                "year": [2024, 2025],
                "value": found["change_percent"],
                "unit": "percent",
                "source": [{"report": source["report"], "url": source["url"]}],
                "explanation": f"Operating profit rose from {found['earlier']['value_text']} "
                f"to {found['later']['value_text']}.",
            }
        )

    arguments = {
        "company": "Kesko",
        "metric": "operating_profit",
        "year_a": 2024,
        "year_b": 2025,
    }
    return FakeModel(tool_request("compare_years", arguments), answer)


def show_step(step: dict) -> None:
    if step["type"] == "tool_call":
        arguments = ", ".join(f"{name}={value}" for name, value in step["arguments"].items())
        print(f"\nTOOL    {step['tool']}({arguments})")
        print(f"        {'FAILED: ' if step['failed'] else ''}{step['result']}")
        return
    asked_for = ", ".join(step["asked_for"])
    print(f"\nMODEL   {'asks for ' + asked_for if asked_for else 'gives its final reply'}")
    print(
        f"        {step['input_tokens']} tokens in, {step['output_tokens']} out, "
        f"${step['dollars']:.6f}, {step['seconds']} s"
    )


def show_result(result: dict) -> None:
    print(f"\nRESULT  {result['status']}")
    if result["stopped"]:
        print(f"        {result['stopped']['reason']}: {result['stopped']['detail']}")
    else:
        for name, value in result["answer"].items():
            if name == "source":
                value = "; ".join(f"{s['report']} {s['url']}" for s in value)
            elif isinstance(value, list):
                value = ", ".join(map(str, value))
            print(f"        {name}: {value}")
    totals = result["totals"]
    print(
        f"\nTOTAL   {totals['model_calls']} model calls, {totals['tool_calls']} tool calls, "
        f"${totals['dollars']:.6f}, {totals['seconds']} s"
    )


def save(result: dict, folder: Path = RESULTS) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{datetime.now():%Y-%m-%d_%H%M%S_%f}.json"
    path.write_text(to_json(result) + "\n", encoding="utf-8")
    return path


async def run(question: str, model, settings: Settings) -> dict:
    async with Client(lookup_server()) as tools:
        return await ask(question, model, tools, settings, Spending(settings), show_step)


async def run_paid(question: str, settings: Settings) -> dict:
    model = ClaudeModel(read_key(PROJECT / ".env"))
    try:
        return await run(question, model, settings)
    finally:
        await model.close()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Ask a question about the reported figures.")
    parser.add_argument("question", nargs="?")
    parser.add_argument("--demo", action="store_true", help="free example with a fake model")
    options = parser.parse_args()
    settings = Settings()

    if options.demo:
        print("DEMO: a fake model with prepared replies. Token counts and costs are made up.")
        print(f"\nQUESTION  {DEMO_QUESTION}")
        show_result(asyncio.run(run(DEMO_QUESTION, demo_model(), settings)))
        return
    if not options.question:
        parser.error("write a question, or use --demo")

    print(f"QUESTION  {options.question}")
    print(f"          {settings.model}, at most ${settings.max_dollars_per_question}")
    try:
        result = asyncio.run(run_paid(options.question, settings))
    except ModelError as error:
        sys.exit(str(error))
    show_result(result)
    print(f"\nSaved in {save(result).relative_to(PROJECT)}")


if __name__ == "__main__":
    main()
