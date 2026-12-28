"""The spending limits. Checked before every model call, not after."""

import json
from decimal import Decimal

from agent.settings import Settings

# The API adds a few hundred tokens of its own to a request that has tools.
HIDDEN_TOKENS = 1_000


class LimitReached(Exception):
    """The next model call could pass a spending limit."""


class Spending:
    """Counts dollars for one question and for the whole run."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.run = Decimal(0)
        self.question = Decimal(0)

    def start_question(self) -> None:
        self.question = Decimal(0)

    def highest_cost(self, request: dict) -> Decimal:
        """What a request could cost at most, estimated on the high side.

        A token is usually three or four characters, so counting one for every
        two bytes is too many on purpose. Output is counted at its full limit.
        """
        size = len(json.dumps(request, ensure_ascii=False).encode())
        return self.settings.price.cost(size // 2 + HIDDEN_TOKENS, request["max_tokens"])

    def check(self, request: dict) -> None:
        cost = self.highest_cost(request)
        for name, spent, limit in (
            ("question", self.question, self.settings.max_dollars_per_question),
            ("run", self.run, self.settings.max_dollars_per_run),
        ):
            if spent + cost > limit:
                raise LimitReached(
                    f"The next model call could cost up to ${cost:.4f}. With ${spent:.4f} "
                    f"already spent, that could pass the limit of ${limit} per {name}."
                )

    def add(self, dollars: Decimal) -> None:
        self.question += dollars
        self.run += dollars
