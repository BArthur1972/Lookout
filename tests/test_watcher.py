import asyncio
import logging
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx2
import pytest

from lookout.core.models import PriceTick, Rule, RuleKind, WatchItem
from lookout.watcher import fetch_previous_closes, watch

pytestmark = pytest.mark.anyio

QUOTE_TIME = int(datetime(2026, 12, 4, 21, 0, tzinfo=UTC).timestamp())
UNKNOWN = {"c": 0, "d": None, "dp": None, "h": 0, "l": 0, "o": 0, "pc": 0, "t": 0}


def make_client(previous_closes: dict[str, int | None]) -> httpx2.AsyncClient:
    def handler(request: httpx2.Request) -> httpx2.Response:
        close = previous_closes.get(request.url.params["symbol"])
        if close is None:
            return httpx2.Response(200, json=UNKNOWN)
        payload = {"c": close, "pc": close, "t": QUOTE_TIME}
        return httpx2.Response(200, json=payload)

    return httpx2.AsyncClient(
        base_url="https://finnhub.io/api/v1",
        transport=httpx2.MockTransport(handler),
    )


class FakeSource:
    def __init__(self, ticks: list[PriceTick]) -> None:
        self._ticks = ticks

    async def ticks(self, tickers: set[str]) -> AsyncGenerator[PriceTick]:
        for tick in self._ticks:
            yield tick


class RecordingNotifier:
    def __init__(self) -> None:
        self.texts: list[str] = []

    async def send(self, text: str) -> None:
        self.texts.append(text)


def tick(ticker: str, price: int) -> PriceTick:
    time = datetime(2026, 12, 4, 21, 0, tzinfo=UTC)
    return PriceTick(ticker, Decimal(price), Decimal(1), time)


def item(ticker: str, *rules: Rule) -> WatchItem:
    return WatchItem(ticker, rules)


def above(threshold: int) -> Rule:
    return Rule(RuleKind.PRICE_ABOVE, Decimal(threshold), timedelta(hours=1))


def move(threshold: int) -> Rule:
    return Rule(
        RuleKind.MOVE_FROM_PREVIOUS_CLOSE, Decimal(threshold), timedelta(hours=1)
    )


async def test_it_returns_the_previous_close_of_each_known_ticker() -> None:
    async with make_client({"ANT": 100, "MSFT": 400}) as client:
        closes = await fetch_previous_closes(client, {"ANT", "MSFT"})

    assert closes == {"ANT": Decimal(100), "MSFT": Decimal(400)}


async def test_it_skips_and_logs_a_ticker_that_finnhub_does_not_know(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async with make_client({"ANT": 100}) as client:
        with caplog.at_level(logging.WARNING):
            closes = await fetch_previous_closes(client, {"ANT", "ZZZZ"})

    assert closes == {"ANT": Decimal(100)}
    assert "ZZZZ" in caplog.text


async def test_the_engine_uses_the_fetched_previous_close() -> None:
    notifier = RecordingNotifier()
    watchlist = [item("ANT", move(7))]

    async with make_client({"ANT": 100}) as client:
        async with asyncio.timeout(3):
            await watch(client, FakeSource([tick("ANT", 108)]), notifier, watchlist)

    assert notifier.texts == ["ANT moved +8.00% from the previous close, to 108.00"]


async def test_a_ticker_without_a_previous_close_still_gets_its_price_rules() -> None:
    notifier = RecordingNotifier()
    watchlist = [item("ZZZZ", above(130), move(7))]

    async with make_client({}) as client:
        async with asyncio.timeout(3):
            await watch(client, FakeSource([tick("ZZZZ", 131)]), notifier, watchlist)

    assert notifier.texts == ["ZZZZ is 131.00, at or above 130"]
