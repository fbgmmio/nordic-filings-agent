"""Send requests to the Claude API over HTTPS.

Anthropic's own Python library is not used, because Windows can block one of
the compiled files it needs.
"""

import asyncio
from pathlib import Path

import httpx2

from agent.settings import API_VERSION

URL = "https://api.anthropic.com/v1/messages"
KEY_NAME = "ANTHROPIC_API_KEY"
MAX_RETRIES = 2
LONGEST_WAIT = 60  # seconds


class ModelError(Exception):
    """A request failed. The message never contains the API key."""

    def __init__(self, message: str, may_be_billed: bool = False):
        super().__init__(message)
        self.may_be_billed = may_be_billed


def read_key(path: Path) -> str:
    """Read the API key from a .env file. Errors never repeat what the file says."""
    if not path.exists():
        raise ModelError(f"There is no .env file. Copy .env.example and add {KEY_NAME}.")
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except UnicodeDecodeError:
        raise ModelError("The .env file is not saved as UTF-8 text.") from None
    for line in lines:
        name, _, value = line.partition("=")
        if name.strip() == KEY_NAME:
            key = value.strip().strip("\"'")
            if not key.startswith("sk-ant-") or not key.isascii() or not key.isprintable():
                break
            if " " in key:
                break
            return key
    raise ModelError(f"The .env file has no usable {KEY_NAME}.")


class ClaudeModel:
    is_fake = False

    def __init__(self, key: str, transport: httpx2.AsyncBaseTransport | None = None):
        self._client = httpx2.AsyncClient(
            headers={"x-api-key": key, "anthropic-version": API_VERSION},
            timeout=httpx2.Timeout(120, connect=15),
            transport=transport,
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def send(self, request: dict) -> dict:
        for attempt in range(MAX_RETRIES + 1):
            wait = 2**attempt
            try:
                response = await self._client.post(URL, json=request)
            except (httpx2.ConnectError, httpx2.ConnectTimeout) as error:
                # Never reached the API, so trying again cannot cost twice.
                problem = ModelError(f"Could not connect to the API ({type(error).__name__}).")
            except httpx2.HTTPError as error:
                # The API may have done the work, so do not pay for it again.
                raise ModelError(
                    f"The connection was lost ({type(error).__name__}).", may_be_billed=True
                ) from None
            else:
                if response.status_code == 200:
                    return _read_json(response)
                problem = ModelError(_describe(response))
                if not _should_retry(response):
                    raise problem
                wait = _wait_asked_for(response) or wait
            if attempt == MAX_RETRIES or wait > LONGEST_WAIT:
                raise problem
            await asyncio.sleep(wait)
        raise AssertionError("unreachable")


def _read_json(response: httpx2.Response) -> dict:
    try:
        return response.json()
    except ValueError:
        raise ModelError("The API's reply was not valid JSON.", may_be_billed=True) from None


def _error_details(response: httpx2.Response) -> dict:
    try:
        error = response.json()["error"]
    except (ValueError, KeyError, TypeError):
        return {}
    return error if isinstance(error, dict) else {}


def _describe(response: httpx2.Response) -> str:
    error = _error_details(response)
    return (
        f"The API returned error {response.status_code} "
        f"({error.get('type', 'unknown')}): {error.get('message', 'no message')}"
    )


def _should_retry(response: httpx2.Response) -> bool:
    details = _error_details(response).get("details") or {}
    if details.get("error_code") == "enforced_spend_limit_reached":
        return False
    advice = response.headers.get("x-should-retry")
    if advice in ("true", "false"):
        return advice == "true"
    return response.status_code in (408, 409, 429) or response.status_code >= 500


def _wait_asked_for(response: httpx2.Response) -> float | None:
    try:
        return max(0.0, float(response.headers["retry-after"]))
    except (KeyError, ValueError):
        return None
