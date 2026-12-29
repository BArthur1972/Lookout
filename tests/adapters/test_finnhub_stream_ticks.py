import asyncio
import json
import logging
from contextlib import aclosing
from decimal import Decimal
from typing import NoReturn

import pytest
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosedError, InvalidStatus
from websockets.http11 import Response

from lookout.adapters.finnhub_stream import FinnhubStream
from lookout.core.models import PriceTick

pytestmark = pytest.mark.anyio

API_KEY = "secret-token"
URL = f"wss://ws.finnhub.io?token={API_KEY}"
JITTER = 0.5
PING = '{"type":"ping"}'


class Hang:
    pass


HANG = Hang()
ScriptItem = str | bytes | Exception | Hang


async def hang_forever() -> NoReturn:
    await asyncio.Event().wait()
    raise AssertionError("A hung connection must not return")


class FakeConnection:
    def __init__(self, *script: ScriptItem) -> None:
        self.script = list(script)
        self.sent: list[dict[str, str]] = []
        self.exited = False

    async def send(self, message: str) -> None:
        self.sent.append(json.loads(message))

    async def recv(self) -> str | bytes:
        if not self.script:
            raise AssertionError("The stream read more messages than the test gives")
        item = self.script.pop(0)
        if isinstance(item, Hang):
            await hang_forever()
        if isinstance(item, Exception):
            raise item
        return item


class FakeAttempt:
    def __init__(self, outcome: FakeConnection | Exception) -> None:
        self.outcome = outcome

    async def __aenter__(self) -> FakeConnection:
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome

    async def __aexit__(self, *exc_info: object) -> None:
        if isinstance(self.outcome, FakeConnection):
            self.outcome.exited = True


class FakeConnect:
    def __init__(self, *outcomes: FakeConnection | Exception) -> None:
        self.outcomes = list(outcomes)
        self.urls: list[str] = []

    def __call__(self, url: str) -> FakeAttempt:
        self.urls.append(url)
        if not self.outcomes:
            raise AssertionError("The stream connected more often than the test gives")
        return FakeAttempt(self.outcomes.pop(0))


class FakeSleep:
    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)


def trade(ticker: str = "ANT", price: int = 100) -> str:
    item = {"s": ticker, "p": price, "t": 1575526691134, "v": 1}
    return json.dumps({"type": "trade", "data": [item]})


def closed() -> ConnectionClosedError:
    return ConnectionClosedError(None, None)


def http_error(status_code: int) -> InvalidStatus:
    response = Response(status_code, "Error", Headers(), b"")
    return InvalidStatus(response)


def make_stream(
    connect: FakeConnect, sleep: FakeSleep, stale_after: float = 300.0
) -> FinnhubStream:
    return FinnhubStream(
        API_KEY,
        connect=connect,
        sleep=sleep,
        jitter=lambda: JITTER,
        stale_after=stale_after,
    )


async def take(
    stream: FinnhubStream, count: int, tickers: set[str] | None = None
) -> list[PriceTick]:
    ticks: list[PriceTick] = []
    async with asyncio.timeout(3), aclosing(stream.ticks(tickers or {"ANT"})) as source:
        async for tick in source:
            ticks.append(tick)
            if len(ticks) == count:
                break
    return ticks


async def test_it_connects_with_the_api_key_in_the_url() -> None:
    connect = FakeConnect(FakeConnection(trade(), HANG))

    await take(make_stream(connect, FakeSleep()), 1)

    assert connect.urls == [URL]


async def test_it_subscribes_to_each_ticker() -> None:
    connection = FakeConnection(trade(), HANG)
    stream = make_stream(FakeConnect(connection), FakeSleep())

    await take(stream, 1, tickers={"ANT", "MSFT"})

    assert sorted(connection.sent, key=lambda m: m["symbol"]) == [
        {"type": "subscribe", "symbol": "ANT"},
        {"type": "subscribe", "symbol": "MSFT"},
    ]


async def test_it_yields_ticks_in_the_order_they_arrive() -> None:
    connection = FakeConnection(trade(price=100), trade(price=101), HANG)
    stream = make_stream(FakeConnect(connection), FakeSleep())

    ticks = await take(stream, 2)

    assert [tick.price for tick in ticks] == [Decimal(100), Decimal(101)]


async def test_it_skips_a_ping() -> None:
    connection = FakeConnection(PING, trade(price=100), HANG)
    stream = make_stream(FakeConnect(connection), FakeSleep())

    ticks = await take(stream, 1)

    assert [tick.price for tick in ticks] == [Decimal(100)]


async def test_it_reads_a_message_that_arrives_as_bytes() -> None:
    connection = FakeConnection(trade(price=100).encode(), HANG)
    stream = make_stream(FakeConnect(connection), FakeSleep())

    ticks = await take(stream, 1)

    assert [tick.price for tick in ticks] == [Decimal(100)]


async def test_it_logs_a_warning_and_skips_a_bad_message(
    caplog: pytest.LogCaptureFixture,
) -> None:
    connection = FakeConnection("not json", trade(price=100), HANG)
    stream = make_stream(FakeConnect(connection), FakeSleep())

    with caplog.at_level(logging.WARNING):
        ticks = await take(stream, 1)

    assert [tick.price for tick in ticks] == [Decimal(100)]
    assert any(r.levelno == logging.WARNING for r in caplog.records)


async def test_it_reconnects_and_subscribes_again_after_the_connection_closes() -> None:
    first = FakeConnection(trade(price=100), closed())
    second = FakeConnection(trade(price=101), HANG)
    connect = FakeConnect(first, second)
    sleep = FakeSleep()

    ticks = await take(make_stream(connect, sleep), 2)

    assert [tick.price for tick in ticks] == [Decimal(100), Decimal(101)]
    assert connect.urls == [URL, URL]
    assert sleep.delays == [1 + JITTER]
    assert first.exited
    assert second.sent == [{"type": "subscribe", "symbol": "ANT"}]


@pytest.mark.parametrize(
    "error",
    [OSError("down"), TimeoutError(), http_error(503), http_error(429)],
    ids=["os_error", "timeout", "http_503", "http_429"],
)
async def test_it_waits_and_retries_after_a_connect_error(error: Exception) -> None:
    connect = FakeConnect(error, FakeConnection(trade(), HANG))
    sleep = FakeSleep()

    ticks = await take(make_stream(connect, sleep), 1)

    assert len(ticks) == 1
    assert connect.urls == [URL, URL]
    assert sleep.delays == [1 + JITTER]


@pytest.mark.parametrize("status_code", [401, 403], ids=["http_401", "http_403"])
async def test_it_raises_when_the_server_refuses_the_key(status_code: int) -> None:
    connect = FakeConnect(http_error(status_code), FakeConnection(trade(), HANG))
    sleep = FakeSleep()

    with pytest.raises(InvalidStatus):
        await take(make_stream(connect, sleep), 1)

    assert connect.urls == [URL]
    assert sleep.delays == []


async def test_the_wait_grows_while_attempts_fail_and_resets_after_a_message() -> None:
    connect = FakeConnect(
        OSError("down"),
        OSError("down"),
        FakeConnection(trade(), closed()),
        FakeConnection(trade(), HANG),
    )
    sleep = FakeSleep()

    await take(make_stream(connect, sleep), 2)

    assert sleep.delays == [1 + JITTER, 2 + JITTER, 1 + JITTER]


async def test_a_connection_that_closes_without_a_message_counts_as_a_failure() -> None:
    connect = FakeConnect(
        FakeConnection(closed()),
        FakeConnection(closed()),
        FakeConnection(trade(), HANG),
    )
    sleep = FakeSleep()

    await take(make_stream(connect, sleep), 1)

    assert sleep.delays == [1 + JITTER, 2 + JITTER]


async def test_a_silent_feed_triggers_a_reconnect() -> None:
    silent = FakeConnection(HANG)
    connect = FakeConnect(silent, FakeConnection(trade(), HANG))
    sleep = FakeSleep()

    ticks = await take(make_stream(connect, sleep, stale_after=0.01), 1)

    assert len(ticks) == 1
    assert connect.urls == [URL, URL]
    assert sleep.delays == [1 + JITTER]
    assert silent.exited


async def test_closing_the_stream_closes_the_connection() -> None:
    connection = FakeConnection(trade(), HANG)
    connect = FakeConnect(connection)
    sleep = FakeSleep()

    await take(make_stream(connect, sleep), 1)

    assert connection.exited
    assert connect.urls == [URL]
    assert sleep.delays == []


async def test_cancelling_the_stream_closes_the_connection() -> None:
    connection = FakeConnection(HANG)
    connect = FakeConnect(connection)
    sleep = FakeSleep()
    task = asyncio.create_task(take(make_stream(connect, sleep), 1))

    async with asyncio.timeout(3):
        while not connection.sent:
            await asyncio.sleep(0)
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task
    assert connection.exited
    assert connect.urls == [URL]
    assert sleep.delays == []


async def test_the_logs_never_contain_the_api_key(
    caplog: pytest.LogCaptureFixture,
) -> None:
    connect = FakeConnect(
        OSError("down"),
        FakeConnection("not json", trade(), closed()),
        FakeConnection(trade(), HANG),
    )

    with caplog.at_level(logging.DEBUG):
        await take(make_stream(connect, FakeSleep()), 2)

    assert caplog.records
    assert API_KEY not in caplog.text
