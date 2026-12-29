import asyncio
import logging
from collections.abc import Awaitable, Callable

from httpx2 import AsyncClient, Response, TransportError

logger = logging.getLogger(__name__)

TELEGRAM_BASE_URL = "https://api.telegram.org"

Sleep = Callable[[float], Awaitable[None]]


class TelegramNotifier:
    """Send each message to one Telegram chat through the Bot API."""

    def __init__(
        self,
        client: AsyncClient,
        token: str,
        chat_id: str,
        *,
        sleep: Sleep = asyncio.sleep,
        attempts: int = 3,
        retry_delay: float = 1.0,
    ) -> None:
        self._client = client
        self._token = token
        self._chat_id = chat_id
        self._sleep = sleep
        self._attempts = attempts
        self._retry_delay = retry_delay

    async def send(self, text: str) -> None:
        """
        Send the text to the chat, with up to `attempts` tries.

        A failed try is a non-200 response or a network error. After a failure,
        wait `retry_delay` seconds, or the `retry_after` seconds that Telegram
        gives with a 429 response. After the last failure, log the status code
        and return. The error never contains the URL, because the URL holds the
        token.
        """
        reason = ""
        for attempt in range(1, self._attempts + 1):
            delay = self._retry_delay
            try:
                response = await self._client.post(
                    f"/bot{self._token}/sendMessage",
                    json={"chat_id": self._chat_id, "text": text},
                )
            except TransportError as error:
                reason = type(error).__name__
            else:
                if response.status_code == 200:
                    return
                reason = f"status {response.status_code}"
                if response.status_code == 429:
                    delay = _retry_after(response) or delay

            if attempt < self._attempts:
                await self._sleep(delay)

        logger.error(
            "Telegram send failed after %d attempts (%s)", self._attempts, reason
        )


def _retry_after(response: Response) -> float | None:
    """Return the wait time that Telegram asks for, or None if it gives none."""
    try:
        return response.json()["parameters"]["retry_after"]
    except ValueError, KeyError, TypeError:
        return None
