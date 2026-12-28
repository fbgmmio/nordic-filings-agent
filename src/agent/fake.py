"""A stand-in for the model that replays prepared replies. Free, no network."""

import json


class FakeModel:
    is_fake = True

    def __init__(self, *replies):
        """Each reply is a dictionary, an error to raise, or a function of the request."""
        self.replies = list(replies)
        self.requests = []

    async def send(self, request: dict) -> dict:
        self.requests.append(json.loads(json.dumps(request)))
        reply = self.replies.pop(0)
        if callable(reply):
            reply = reply(request)
        if isinstance(reply, Exception):
            raise reply
        return reply


def _reply(content: list, stop_reason: str, input_tokens: int, output_tokens: int) -> dict:
    return {
        "id": "msg_fake",
        "model": "fake",
        "content": content,
        "stop_reason": stop_reason,
        "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
    }


def tool_request(name: str, arguments: dict, input_tokens=2_000, output_tokens=150) -> dict:
    call = {"type": "tool_use", "id": "toolu_fake", "name": name, "input": arguments}
    return _reply([call], "tool_use", input_tokens, output_tokens)


def final_answer(answer: dict, input_tokens=2_500, output_tokens=300) -> dict:
    text = {"type": "text", "text": json.dumps(answer, ensure_ascii=False)}
    return _reply([text], "end_turn", input_tokens, output_tokens)


def stopped_reply(stop_reason: str) -> dict:
    return _reply([], stop_reason, 2_000, 100)
