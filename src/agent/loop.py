"""The agent loop: ask the model, run the tools it asks for, repeat.

A question ends in one of three ways:
  answered   the model gave an answer with a source
  not_found  the model said the tools do not have it
  stopped    a limit was reached or something failed, so there is no answer

"stopped" is set only here and never by the model. It is kept apart from
"not_found", because a question that ran out of money would otherwise look
like a correct answer to a question that has none.
"""

import json
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from decimal import Decimal

from mcp import Client
from pydantic import ValidationError

from agent.answer import ANSWER_FORMAT, Answer, problem_with
from agent.model import ModelError
from agent.settings import API_VERSION, INSTRUCTIONS, PRICES_CHECKED_ON, Settings
from agent.spending import LimitReached, Spending


@dataclass(frozen=True)
class ReportText:
    """What the setup without tools gets: pages from reports, and their links."""

    text: str
    urls: frozenset[str]
    instructions: str
    description: dict  # saved with the result in place of the text itself


class Stopped(Exception):
    def __init__(self, reason: str, detail: str):
        super().__init__(detail)
        self.reason = reason
        self.detail = detail


async def ask(
    question: str,
    model,
    source: Client | ReportText,
    settings: Settings,
    spending: Spending,
    show=None,
) -> dict:
    """Answer one question. Returns the result with everything needed to compare runs.

    The source is either the tools or the text of report pages, never both.
    """
    uses_text = isinstance(source, ReportText)
    started = time.perf_counter()
    spending.start_question()
    definitions = [] if uses_text else await _describe_tools(source)
    instructions = source.instructions if uses_text else INSTRUCTIONS
    result = {
        "question": question,
        "setup": "text" if uses_text else "tools",
        "status": None,
        "answer": None,
        "stopped": None,
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "model": settings.model,
        "fake_model": model.is_fake,
        "instructions": instructions,
        "report_text": source.description if uses_text else None,
        "tools": definitions,
        "answer_format": ANSWER_FORMAT,
        "settings": {**asdict(settings), "api_version": API_VERSION},
        "price": {**asdict(settings.price), "checked_on": PRICES_CHECKED_ON},
        "steps": [],
    }

    def record(step: dict) -> None:
        result["steps"].append(step)
        if show:
            show(step)

    try:
        answer = await _loop(
            question, model, source, instructions, definitions, settings, spending, record
        )
        result["status"] = answer.status
        result["answer"] = answer.model_dump()
    except Stopped as stop:
        result["status"] = "stopped"
        result["stopped"] = {"reason": stop.reason, "detail": stop.detail}

    calls = [step for step in result["steps"] if step["type"] == "model_call"]
    result["totals"] = {
        "model_calls": len(calls),
        "tool_calls": len(result["steps"]) - len(calls),
        "input_tokens": sum(step["input_tokens"] for step in calls),
        "output_tokens": sum(step["output_tokens"] for step in calls),
        "dollars": spending.question,
        "seconds": round(time.perf_counter() - started, 2),
    }
    return result


async def _describe_tools(tools: Client) -> list[dict]:
    return [
        {"name": tool.name, "description": tool.description, "input_schema": tool.input_schema}
        for tool in (await tools.list_tools()).tools
    ]


async def _loop(
    question, model, source, instructions, definitions, settings, spending, record
) -> Answer:
    messages = [{"role": "user", "content": question}]
    urls: set[str] = set()  # every report link the model has been given
    if isinstance(source, ReportText):
        messages[0]["content"] = f"{source.text}\n\nQuestion: {question}"
        urls.update(source.urls)
    failed: set[str] = set()  # tools whose latest call failed

    for call_number in range(1, settings.max_model_calls + 1):
        request = {
            "model": settings.model,
            "max_tokens": settings.max_output_tokens,
            "system": instructions,
            "output_config": {
                "effort": settings.effort,
                "format": {"type": "json_schema", "schema": ANSWER_FORMAT},
            },
            "messages": messages,
        }
        if definitions:
            request["tools"] = definitions
        reply = await _call_model(request, model, settings, spending, record)
        reason = reply["stop_reason"]
        if reason == "end_turn":
            return _read_answer(reply, urls, failed)
        if reason == "max_tokens":
            raise Stopped("answer_cut_off", "The model used all its output tokens for one call.")
        if reason != "tool_use":
            raise Stopped("model_stopped", f"The model stopped with the reason '{reason}'.")
        if call_number == settings.max_model_calls:
            break  # there is no call left to read the tool results

        # The reply goes back unchanged: the API requires that of thinking blocks.
        messages.append({"role": "assistant", "content": reply["content"]})
        results = [
            await _run_tool(block, source, urls, failed, record)
            for block in reply["content"]
            if block["type"] == "tool_use"
        ]
        messages.append({"role": "user", "content": results})

    raise Stopped("step_limit", f"No answer after {settings.max_model_calls} model calls.")


async def _call_model(request, model, settings, spending, record) -> dict:
    try:
        spending.check(request)
    except LimitReached as limit:
        raise Stopped("spending_limit", str(limit)) from None

    started = time.perf_counter()
    try:
        reply = await model.send(request)
    except ModelError as error:
        if error.may_be_billed:
            spending.add(spending.highest_cost(request))
        raise Stopped("model_error", str(error)) from None

    usage = reply["usage"]
    dollars = settings.price.cost(usage["input_tokens"], usage["output_tokens"])
    spending.add(dollars)
    record(
        {
            "type": "model_call",
            "model": reply["model"],
            "message_id": reply["id"],
            "stop_reason": reply["stop_reason"],
            "text": "".join(b["text"] for b in reply["content"] if b["type"] == "text"),
            "asked_for": [b["name"] for b in reply["content"] if b["type"] == "tool_use"],
            "input_tokens": usage["input_tokens"],
            "output_tokens": usage["output_tokens"],
            "dollars": dollars,
            "seconds": round(time.perf_counter() - started, 2),
        }
    )
    return reply


async def _run_tool(block: dict, tools: Client, urls: set, failed: set, record) -> dict:
    name, arguments = block["name"], block["input"]
    started = time.perf_counter()
    try:
        outcome = await tools.call_tool(name, arguments)
        text = "".join(part.text for part in outcome.content if part.type == "text")
        is_error = bool(outcome.is_error)
    except Exception as error:  # whatever went wrong, the model is told and it is logged
        text, is_error = f"The tool failed ({type(error).__name__}).", True

    if is_error:
        failed.add(name)
    else:
        failed.discard(name)
        urls.update(_find_urls(json.loads(text)))
    record(
        {
            "type": "tool_call",
            "tool": name,
            "arguments": arguments,
            "result": text,
            "failed": is_error,
            "seconds": round(time.perf_counter() - started, 2),
        }
    )
    return {
        "type": "tool_result",
        "tool_use_id": block["id"],
        "content": text,
        "is_error": is_error,
    }


def _find_urls(data) -> set[str]:
    """Every value stored under "url", however deep it is."""
    if isinstance(data, dict):
        found = {data["url"]} if isinstance(data.get("url"), str) else set()
        return found.union(*(_find_urls(value) for value in data.values()))
    if isinstance(data, list):
        return set().union(*(_find_urls(item) for item in data))
    return set()


def _read_answer(reply: dict, urls: set, failed: set) -> Answer:
    text = "".join(block["text"] for block in reply["content"] if block["type"] == "text")
    try:
        answer = Answer.model_validate_json(text)
    except ValidationError:
        raise Stopped("invalid_answer", "The answer is not in the agreed format.") from None
    problem = problem_with(answer, urls)
    if problem:
        raise Stopped("invalid_answer", f"The answer was rejected because {problem}: {text}")
    if answer.status == "not_found" and failed:
        # A broken tool is not evidence that a figure does not exist.
        raise Stopped("tool_failed", f"Not found, but a tool had failed: {_join(failed)}.")
    return answer


def _join(names: set[str]) -> str:
    return ", ".join(sorted(names))


def to_json(result: dict) -> str:
    def convert(value):
        if isinstance(value, Decimal):
            return str(value)  # text keeps it exact
        raise TypeError(type(value).__name__)

    return json.dumps(result, ensure_ascii=False, indent=2, default=convert)
