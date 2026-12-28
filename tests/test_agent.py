"""Tests for the agent. The model is fake, so they are free and use no network."""

import asyncio
import json
from decimal import Decimal

import httpx2
import pytest
from mcp import Client
from mcp.server import MCPServer

from agent import main, model
from agent.answer import Answer
from agent.fake import FakeModel, final_answer, stopped_reply, tool_request
from agent.loop import ask, to_json
from agent.model import ClaudeModel, ModelError, read_key
from agent.settings import INSTRUCTIONS, PRICES, Settings
from agent.spending import Spending

URL = "https://example.com/2025.xhtml"
KEY = "sk-ant-made-up-for-tests"
ANSWERED = {
    "status": "answered",
    "company": ["Example"],
    "metric": "revenue",
    "year": [2025],
    "value": 250_500_000,
    "unit": "EUR",
    "source": [{"report": "Example 2025 annual report", "url": URL}],
    "explanation": "Revenue was 250.5 million EUR.",
}
NOT_FOUND = ANSWERED | {
    "status": "not_found",
    "value": None,
    "unit": None,
    "source": [],
    "explanation": "There are no figures for that year.",
}
LOOK_UP = tool_request("get_figure", {"year": 2025})


def make_tools() -> MCPServer:
    server = MCPServer("test")

    @server.tool(structured_output=False)
    def get_figure(year: int) -> dict:
        """Get a figure."""
        if year == 1999:
            raise RuntimeError("database is broken")
        if year != 2025:
            return {"status": "not_found", "reason": "no such year"}
        return {"status": "found", "value": 250_500_000, "source": {"url": URL}}

    return server


def run(fake, settings=Settings(), spending=None) -> dict:
    async def go():
        async with Client(make_tools()) as tools:
            return await ask(
                "What was revenue?", fake, tools, settings, spending or Spending(settings)
            )

    return asyncio.run(go())


def assert_stopped(result: dict, reason: str) -> None:
    assert result["status"] == "stopped"
    assert result["stopped"]["reason"] == reason
    assert result["stopped"]["detail"]
    assert result["answer"] is None


def test_answer_after_one_tool_call():
    fake = FakeModel(LOOK_UP, final_answer(ANSWERED))
    result = run(fake)
    assert result["status"] == "answered"
    assert result["answer"] == ANSWERED
    assert result["stopped"] is None
    assert [step["type"] for step in result["steps"]] == ["model_call", "tool_call", "model_call"]

    question, request, tool_result = fake.requests[1]["messages"]
    assert question == {"role": "user", "content": "What was revenue?"}
    assert request == {"role": "assistant", "content": LOOK_UP["content"]}
    assert tool_result["content"][0]["tool_use_id"] == LOOK_UP["content"][0]["id"]
    assert json.loads(tool_result["content"][0]["content"])["value"] == 250_500_000


def test_not_found():
    result = run(FakeModel(tool_request("get_figure", {"year": 2019}), final_answer(NOT_FOUND)))
    assert result["status"] == "not_found"
    assert result["answer"]["value"] is None


def test_result_saves_what_is_needed_to_compare_runs():
    result = json.loads(to_json(run(FakeModel(LOOK_UP, final_answer(ANSWERED)))))
    assert result["model"] == "claude-haiku-5-5"
    assert result["date"].startswith("20") and result["date"].endswith("+00:00")
    assert result["instructions"] == INSTRUCTIONS
    assert result["tools"][0]["description"] == "Get a figure."
    assert result["settings"]["max_model_calls"] == 6
    assert result["settings"]["effort"] == "medium"
    assert result["price"]["input"] == "0.10"
    assert result["fake_model"] is True
    # 4,500 tokens in at $0.10 and 450 out at $0.50 per million
    assert Decimal(result["totals"]["dollars"]) == Decimal("0.000675")


def test_instructions_saved_are_the_ones_sent():
    fake = FakeModel(final_answer(NOT_FOUND))
    result = run(fake)
    assert fake.requests[0]["system"] == result["instructions"]
    assert fake.requests[0]["tools"] == result["tools"]
    assert fake.requests[0]["model"] == result["model"]


# Every way to stop. The fake model would have said not_found if asked again.


def test_step_limit_is_stopped():
    fake = FakeModel(*[LOOK_UP] * 6, final_answer(NOT_FOUND))
    assert_stopped(run(fake), "step_limit")
    assert len(fake.requests) == 6


def test_question_limit_is_stopped_before_the_call():
    fake = FakeModel(LOOK_UP, final_answer(NOT_FOUND))
    settings = Settings(max_dollars_per_question=Decimal("0.0001"))
    assert_stopped(run(fake, settings), "spending_limit")
    assert fake.requests == []


def test_question_limit_can_stop_halfway():
    expensive = tool_request("get_figure", {"year": 2025}, output_tokens=4_000)
    fake = FakeModel(expensive, final_answer(NOT_FOUND))
    settings = Settings(max_dollars_per_question=Decimal("0.004"))
    assert_stopped(run(fake, settings), "spending_limit")
    assert len(fake.requests) == 1


def test_run_limit_covers_several_questions():
    settings = Settings(max_dollars_per_run=Decimal("0.004"))
    spending = Spending(settings)
    first = run(FakeModel(LOOK_UP, final_answer(ANSWERED)), settings, spending)
    assert first["status"] == "answered"
    spending.add(Decimal("0.002"))
    fake = FakeModel(final_answer(NOT_FOUND))
    second = run(fake, settings, spending)
    assert_stopped(second, "spending_limit")
    assert "per run" in second["stopped"]["detail"]
    assert fake.requests == []


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        (stopped_reply("max_tokens"), "answer_cut_off"),
        (stopped_reply("refusal"), "model_stopped"),
        (stopped_reply("something_new"), "model_stopped"),
        (stopped_reply("end_turn"), "invalid_answer"),
        (ModelError("no connection"), "model_error"),
    ],
)
def test_failures_are_stopped(reply, reason):
    assert_stopped(run(FakeModel(reply, final_answer(NOT_FOUND))), reason)


def test_not_found_after_a_broken_tool_is_stopped():
    broken = tool_request("get_figure", {"year": 1999})
    result = run(FakeModel(broken, final_answer(NOT_FOUND)))
    assert_stopped(result, "tool_failed")
    assert result["steps"][1]["failed"] is True


def test_the_model_can_recover_from_a_failed_tool():
    bad_arguments = tool_request("get_figure", {"year": "next"})
    assert run(FakeModel(bad_arguments, LOOK_UP, final_answer(ANSWERED)))["status"] == "answered"


def test_the_model_cannot_say_stopped():
    assert Answer.model_json_schema()["properties"]["status"]["enum"] == ["answered", "not_found"]
    assert_stopped(run(FakeModel(final_answer(ANSWERED | {"status": "stopped"}))), "invalid_answer")


@pytest.mark.parametrize(
    "change",
    [
        {"source": []},
        {"source": [{"report": "Example 2025 annual report", "url": "https://invented.example"}]},
        {"unit": None},
        {"explanation": " "},
        {"status": "not_found"},
    ],
)
def test_contradictory_answers_are_stopped(change):
    assert_stopped(run(FakeModel(LOOK_UP, final_answer(ANSWERED | change))), "invalid_answer")


def test_lost_connection_counts_the_highest_cost():
    settings = Settings()
    spending = Spending(settings)
    run(FakeModel(ModelError("lost", may_be_billed=True)), settings, spending)
    assert spending.run > Decimal("0.002")


def test_long_prompts_cost_more():
    haiku = PRICES["claude-haiku-5-5"]
    assert haiku.cost(100_000, 1_000) == Decimal("0.0105")
    assert haiku.cost(100_001, 1_000) == Decimal("0.0525005")


def test_model_without_a_price_is_refused():
    with pytest.raises(ValueError, match="No price"):
        Settings(model="unknown")


def test_demo_with_the_real_server_program(monkeypatch):
    """Starts the MCP server the way the agent does, if there is a database."""
    if not (main.PROJECT / "data" / "figures.db").exists():
        pytest.skip("no database")
    result = asyncio.run(main.run(main.DEMO_QUESTION, main.demo_model(), Settings()))
    assert result["status"] == "answered"
    assert result["answer"]["value"] == 8.94


# The API key and the connection


def write(tmp_path, text: str):
    path = tmp_path / ".env"
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "text",
    [
        f"ANTHROPIC_API_KEY={KEY}",
        f"\ufeff# note\nOTHER=1\nANTHROPIC_API_KEY = '{KEY}' \n",
    ],
)
def test_read_key(tmp_path, text):
    assert read_key(write(tmp_path, text)) == KEY


@pytest.mark.parametrize(
    "text", ["", "ANTHROPIC_API_KEY=", "ANTHROPIC_API_KEY=secret", f"ANTHROPIC_API_KEY={KEY} ä"]
)
def test_unusable_key_is_never_repeated(tmp_path, text):
    with pytest.raises(ModelError) as error:
        read_key(write(tmp_path, text))
    assert "secret" not in str(error.value) and KEY not in str(error.value)


def send(*responses, monkeypatch) -> tuple[object, list]:
    """Send one request to a made-up API that gives these responses in order."""
    waits, seen, queue = [], [], list(responses)

    async def no_wait(seconds):
        waits.append(seconds)

    def handle(request):
        seen.append(request)
        response = queue.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    async def go():
        claude = ClaudeModel(KEY, httpx2.MockTransport(handle))
        try:
            return await claude.send({"model": "x"})
        except ModelError as error:
            return error
        finally:
            await claude.close()

    monkeypatch.setattr(model.asyncio, "sleep", no_wait)
    outcome = asyncio.run(go())
    assert KEY not in str(outcome)
    assert seen[0].headers["x-api-key"] == KEY
    assert seen[0].headers["anthropic-version"] == "2026-10-21"
    return outcome, waits


def api_error(status: int, headers=None, **details) -> httpx2.Response:
    body = {"type": "error", "error": {"type": "made_up", "message": "Sorry", **details}}
    return httpx2.Response(status, json=body, headers=headers)


def test_busy_api_is_tried_again(monkeypatch):
    ok = httpx2.Response(200, json={"id": "msg"})
    busy = [api_error(529), api_error(429, {"retry-after": "7"})]
    outcome, waits = send(*busy, ok, monkeypatch=monkeypatch)
    assert outcome == {"id": "msg"}
    assert waits == [1, 7]


def test_gives_up_after_three_tries(monkeypatch):
    outcome, waits = send(*[api_error(500)] * 3, monkeypatch=monkeypatch)
    assert isinstance(outcome, ModelError) and "500" in str(outcome)
    assert len(waits) == 2


@pytest.mark.parametrize(
    "response",
    [
        api_error(401),
        api_error(500, {"x-should-retry": "false"}),
        api_error(429, details={"error_code": "enforced_spend_limit_reached"}),
        api_error(429, {"retry-after": "3600"}),
    ],
)
def test_errors_that_are_not_tried_again(monkeypatch, response):
    outcome, waits = send(response, monkeypatch=monkeypatch)
    assert isinstance(outcome, ModelError) and not outcome.may_be_billed
    assert waits == []


def test_lost_connection_is_not_paid_for_twice(monkeypatch):
    outcome, waits = send(httpx2.ReadTimeout("slow"), monkeypatch=monkeypatch)
    assert outcome.may_be_billed
    assert waits == []
