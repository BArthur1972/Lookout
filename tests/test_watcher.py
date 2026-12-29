import asyncio
import logging
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx2
import pytest

from lookout.adapters.console import ConsoleNotifier
from lookout.adapters.finnhub_rest import FINNHUB_BASE_URL
from lookout.adapters.telegram import TelegramNotifier
from lookout.core.models import PriceTick, Rule, RuleKind, WatchItem
from lookout.watcher import (
    configure_logging,
    create_notifier,
    fetch_previous_closes,
    main,
    watch,
)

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
        base_url=FINNHUB_BASE_URL,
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


def test_create_notifier_uses_telegram_when_both_values_are_set() -> None:
    client = httpx2.AsyncClient()

    notifier = create_notifier(client, "token", "chat")

    assert isinstance(notifier, TelegramNotifier)


@pytest.mark.parametrize(
    ("token", "chat_id"), [(None, None), ("token", None), (None, "chat"), ("", "")]
)
def test_create_notifier_uses_the_console_otherwise(
    token: str | None, chat_id: str | None
) -> None:
    notifier = create_notifier(httpx2.AsyncClient(), token, chat_id)

    assert isinstance(notifier, ConsoleNotifier)


@pytest.mark.parametrize("name", ["httpx2", "websockets"])
def test_configure_logging_silences_the_http_libraries(name: str) -> None:
    logger = logging.getLogger(name)
    original_level = logger.level
    try:
        logger.setLevel(logging.NOTSET)

        configure_logging()

        assert logger.level == logging.WARNING
    finally:
        logger.setLevel(original_level)


def test_main_exits_when_the_finnhub_key_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FINNHUB_API_KEY", raising=False)

    with pytest.raises(SystemExit, match="FINNHUB_API_KEY"):
        main()


@pytest.mark.parametrize(("token", "chat_id"), [("token", None), (None, "chat")])
def test_main_exits_when_only_one_telegram_value_is_set(
    monkeypatch: pytest.MonkeyPatch, token: str | None, chat_id: str | None
) -> None:
    monkeypatch.setenv("FINNHUB_API_KEY", "key")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    if token:
        monkeypatch.setenv("TELEGRAM_BOT_TOKEN", token)
    if chat_id:
        monkeypatch.setenv("TELEGRAM_CHAT_ID", chat_id)

    with pytest.raises(SystemExit, match="TELEGRAM"):
        main()
