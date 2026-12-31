"""Everything that can change how the agent answers or what it costs.

All of it is saved with every result, so that runs can be compared fairly.
"""

from dataclasses import dataclass
from decimal import Decimal

API_VERSION = "2026-10-21"
MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens. Longer prompts can cost more."""

    input: Decimal
    output: Decimal
    long_prompt_over: int | None = None
    long_input: Decimal | None = None
    long_output: Decimal | None = None

    def cost(self, input_tokens: int, output_tokens: int) -> Decimal:
        is_long = self.long_prompt_over is not None and input_tokens > self.long_prompt_over
        input_price = self.long_input if is_long else self.input
        output_price = self.long_output if is_long else self.output
        return (input_tokens * input_price + output_tokens * output_price) / MILLION


# From https://platform.claude.com/docs/en/about-claude/pricing
PRICES_CHECKED_ON = "2026-12-28"
PRICES = {
    "claude-haiku-5-5": Price(
        Decimal("0.10"), Decimal("0.50"), 100_000, Decimal("0.50"), Decimal("2.50")
    ),
    "claude-opus-5-6": Price(Decimal("4"), Decimal("20")),
}


@dataclass(frozen=True)
class Settings:
    model: str = "claude-haiku-5-5"
    effort: str = "medium"  # how much the model thinks: low, medium, high, xhigh or max
    max_output_tokens: int = 4_000  # per model call, thinking included
    max_model_calls: int = 6  # per question
    max_dollars_per_question: Decimal = Decimal("0.02")
    max_dollars_per_run: Decimal = Decimal("0.10")

    def __post_init__(self):
        if self.model not in PRICES:
            raise ValueError(f"No price for {self.model}. Add it to PRICES first.")

    @property
    def price(self) -> Price:
        return PRICES[self.model]


# There are two setups. The rules differ only in where the figures come from, and
# the way to fill in the answer is the same, so that the comparison is fair.
_TASK = """\
You answer questions about figures in the annual reports of Finnish listed companies.
Questions can be in Finnish or English.

"""

_TOOL_RULES = """\
Rules:
- Take every figure from the tools. Never use a figure from memory and never estimate one.
- If a tool returns not_found for something the question needs, answer not_found. Do not
  replace it with a similar metric, another year or another company, and do not work
  around the reason with other calls.
- If the question needs a calculation that no tool does, look up each figure and calculate.
- Do not give investment advice.

"""

_TEXT_RULES = """\
You are given pages from the annual reports. They are your only source.

Rules:
- Take every figure from the pages. Never use a figure from memory and never estimate one.
- If the pages do not have something the question needs, answer not_found. Do not
  replace it with a similar metric, another year or another company.
- If the question needs a calculation, find each figure and calculate.
- Do not give investment advice.

The metrics have these names:
{metrics}

"""

_ANSWER = """\
How to fill in the answer:
- status: "answered", or "not_found" if {the_source} do not have what the question needs.
- company: the companies the answer is about, named as {the_source} name them. If the
  question asks which company, give only that company.
- metric: the given name of the metric, for example revenue. For a change between years
  add _change or _change_percent, for example revenue_change_percent. For one metric
  divided by another use _to_, for example operating_profit_to_revenue. If the
  metric has no given name, use the name in the question.
- year: every fiscal year the answer is about.
- value: the number only. Give money in the scale {the_source} use, and never convert it
  yourself: 12.5 with the unit "EUR million", or 12500000 with the unit "EUR".
  Give a percentage as 8.5, not 0.085. Do not round a value you were given. Give
  calculated percentages with two decimals. Give a decrease as a negative number. Use null for
  not_found.
- unit: "EUR", "EUR million", "EUR per share", "percent" or "percentage points". Use null for not_found.
- source: every report the answer uses, with its name and url exactly as given. Leave it
  empty for not_found.
- explanation: one short sentence in the language of the question. For not_found, give
  the reason.
"""

INSTRUCTIONS = _TASK + _TOOL_RULES + _ANSWER.format(the_source="the tools")


def text_instructions(metrics: dict[str, str]) -> str:
    """Instructions for the setup without tools. The tools give the metric names
    in their descriptions, so this setup has to be given the same names."""
    names = "\n".join(f"- {name}: {meaning}" for name, meaning in metrics.items())
    rules = _TEXT_RULES.format(metrics=names)
    return _TASK + rules + _ANSWER.format(the_source="the pages")
