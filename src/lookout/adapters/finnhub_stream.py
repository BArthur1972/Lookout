import asyncio
import json
import logging
import random
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Protocol

import websockets
from websockets.exceptions import ConnectionClosed, InvalidStatus

from lookout.core.models import PriceTick

MAX_BACKOFF_SECONDS = 60
REFUSED_STATUS_CODES = frozenset({401, 403})

logger = logging.getLogger(__name__)


def parse_message(raw: str | bytes) -> list[PriceTick]:
    """
    Convert one raw Finnhub websocket message into price ticks.

    A trade message gives one tick for each trade in its data list. Any other
    message type, such as a ping, gives an empty list. Invalid JSON, or a trade
    with a missing or invalid field, raises ValueError.
    """
    try:
        # Whole numbers skip parse_float, so each field is wrapped in Decimal below.
        message = json.loads(raw, parse_float=Decimal)
        if message["type"] != "trade":
            return []

        return [
            PriceTick(
                ticker=trade["s"],
                price=Decimal(trade["p"]),
                volume=Decimal(trade["v"]),
                time=datetime.fromtimestamp(
                    trade["t"] / 1000, tz=UTC
                ),  # Convert milliseconds to seconds
            )
            for trade in message["data"]
        ]
    except (KeyError, TypeError, InvalidOperation) as error:
        raise ValueError(f"Invalid Finnhub message: {error!r}") from error


# TODO: replace the own reconnect loop and this backoff with `async for ws in connect(url)`.
def backoff_delay(attempt: int, jitter: float) -> float:
    """
    Return the seconds to wait before reconnect number attempt, counted from 0.

    The wait doubles from 1 second and stops at MAX_BACKOFF_SECONDS. The jitter,
    from 0 to 1 second, is added after the limit, so the longest wait is 61 seconds.
    """
    return min(MAX_BACKOFF_SECONDS, 2**attempt) + jitter


class Connection(Protocol):
    async def send(self, message: str) -> None: ...

    async def recv(self) -> str | bytes: ...


Connect = Callable[[str], AbstractAsyncContextManager[Connection]]


class FinnhubStream:
    """
    Stream trades from the Finnhub websocket, and reconnect when the feed stops.

    The connect, sleep and jitter arguments let a test replace the network and
    the clock. The jitter returns a number from 0 to 1. The URL holds the API
    key, so it is never logged.

    Finnhub sends a ping every 60 seconds on an idle connection. The stream
    reconnects when no message of any kind arrives for stale_after seconds.
    """

    def __init__(
        self,
        api_key: str,
        *,
        connect: Connect = websockets.connect,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        jitter: Callable[[], float] = random.random,
        stale_after: float = 150.0,
    ) -> None:
        self._url = f"wss://ws.finnhub.io?token={api_key}"
        self._connect = connect
        self._sleep = sleep
        self._jitter = jitter
        self._stale_after = stale_after

    async def ticks(self, tickers: set[str]) -> AsyncGenerator[PriceTick]:
        """
        Yield a tick for each trade of the tickers, and reconnect when needed.

        A dropped or silent connection waits with backoff, then connects and
        subscribes again. A refused API key raises InvalidStatus.
        """
        attempt = 0
        while True:
            try:
                async with self._connect(self._url) as connection:
                    await self._subscribe(connection, tickers)
                    while True:
                        raw = await self._receive(connection)
                        # Any message, even a ping, shows the connection works.
                        attempt = 0
                        for tick in _parse_or_skip(raw):
                            yield tick
            except InvalidStatus as error:
                status_code = error.response.status_code
                if status_code in REFUSED_STATUS_CODES:
                    raise
                logger.warning("Finnhub refused the connection: HTTP %s", status_code)
            # TimeoutError means no message arrived for stale_after seconds.
            except (ConnectionClosed, OSError, TimeoutError) as error:
                logger.warning("Lost the Finnhub connection: %s", type(error).__name__)

            delay = backoff_delay(attempt, self._jitter())
            attempt += 1
            logger.info("Reconnecting to Finnhub in %.1f seconds", delay)
            await self._sleep(delay)

    async def _subscribe(self, connection: Connection, tickers: set[str]) -> None:
        for ticker in sorted(tickers):
            await connection.send(json.dumps({"type": "subscribe", "symbol": ticker}))

    async def _receive(self, connection: Connection) -> str | bytes:
        async with asyncio.timeout(self._stale_after):
            return await connection.recv()


def _parse_or_skip(raw: str | bytes) -> list[PriceTick]:
    try:
        return parse_message(raw)
    except ValueError as error:
        logger.warning("Skipped an invalid Finnhub message: %s", error)
        return []
