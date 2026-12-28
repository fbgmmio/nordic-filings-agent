"""The fixed format of an answer, and the checks it must pass."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report: str
    url: str


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["answered", "not_found"]
    company: list[str]
    metric: str
    year: list[int]
    value: int | float | None
    unit: str | None
    source: list[Source]
    explanation: str


ANSWER_FORMAT = Answer.model_json_schema()


def problem_with(answer: Answer, urls_from_tools: set[str]) -> str | None:
    """Say what makes an answer contradict itself or its sources, if anything does."""
    if not answer.explanation.strip():
        return "the explanation is empty"
    if answer.status == "not_found":
        if answer.value is not None:
            return "it says not_found but gives a value"
        return None
    if (answer.value is None) != (answer.unit is None):
        return "it has a value without a unit, or a unit without a value"
    if not answer.source:
        return "it names no source"
    if any(source.url not in urls_from_tools for source in answer.source):
        return "it names a source that no tool returned"
    return None
