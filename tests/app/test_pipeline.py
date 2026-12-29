import asyncio
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from lookout.adapters.memory import MemoryAlertState
from lookout.app.engine import Engine
from lookout.app.pipeline import run_pipeline
from lookout.core.models import AlertState, PriceTick, Rule, RuleKind, WatchItem

pytestmark = pytest.mark.anyio

START = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)
COOLDOWN = timedelta(hours=1)


class FeedError(Exception):
    pass


class NotifierError(Exception):
    pass


class FakeSource:
    def __init__(
        self,
        ticks: list[PriceTick],
        *,
        then_raise: Exception | None = None,
        then_hang: bool = False,
    ) -> None:
        self._ticks = ticks
        self._then_raise = then_raise
        self._then_hang = then_hang
        self.requested: set[str] | None = None
        self.started = asyncio.Event()
        self.yielded = 0
        self.closed = False

    def ticks(self, tickers: set[str]) -> AsyncGenerator[PriceTick]:
        # Keep a reference, so only an explicit aclose can close the generator.
        self._generator = self._generate(tickers)
        return self._generator

    async def _generate(self, tickers: set[str]) -> AsyncGenerator[PriceTick]:
        self.requested = tickers
        self.started.set()
        try:
            for tick in self._ticks:
                self.yielded += 1
                yield tick
            if self._then_raise is not None:
                raise self._then_raise
            if self._then_hang:
                await asyncio.Event().wait()
        finally:
            self.closed = True


class StuckStates(MemoryAlertState):
    async def get(self, rule_key: str) -> AlertState | None:
        await asyncio.Event().wait()


class RecordingNotifier:
    def __init__(self, error: Exception | None = None) -> None:
        self.texts: list[str] = []
        self._error = error

    async def send(self, text: str) -> None:
        if self._error is not None:
            raise self._error
        self.texts.append(text)


def tick(ticker: str, price: int, minutes: int = 0) -> PriceTick:
    time = START + timedelta(minutes=minutes)
    return PriceTick(ticker, Decimal(price), Decimal(1), time)


def make_engine(
    cooldown: timedelta = COOLDOWN, states: MemoryAlertState | None = None
) -> Engine:
    watchlist = [
        WatchItem("ANT", (Rule(RuleKind.PRICE_ABOVE, Decimal(130), cooldown),)),
        WatchItem("MSFT", (Rule(RuleKind.PRICE_BELOW, Decimal(50), cooldown),)),
    ]
    closes = {"ANT": Decimal(100), "MSFT": Decimal(60)}
    return Engine(watchlist, closes, states or MemoryAlertState())


async def run(
    source: FakeSource, notifier: RecordingNotifier, engine: Engine | None = None
) -> None:
    async with asyncio.timeout(3):
        await run_pipeline(source, engine or make_engine(), notifier, {"ANT", "MSFT"})


async def test_a_tick_above_a_limit_reaches_the_notifier_as_text() -> None:
    notifier = RecordingNotifier()

    await run(FakeSource([tick("ANT", 131)]), notifier)

    assert notifier.texts == [
        "ANT is 131.00, at or above 130 (+31.00% from the previous close)"
    ]


async def test_the_source_is_asked_for_the_watched_tickers() -> None:
    source = FakeSource([])

    await run(source, RecordingNotifier())

    assert source.requested == {"ANT", "MSFT"}


async def test_alerts_arrive_in_order_and_the_cooldown_removes_duplicates() -> None:
    source = FakeSource(
        [
            tick("ANT", 131, minutes=0),
            tick("MSFT", 49, minutes=1),
            tick("ANT", 132, minutes=2),
        ]
    )
    notifier = RecordingNotifier()

    await run(source, notifier)

    assert [text.split(" is ")[0] for text in notifier.texts] == ["ANT", "MSFT"]


async def test_it_returns_after_it_delivers_every_queued_alert() -> None:
    source = FakeSource([tick("ANT", 131 + n, minutes=n) for n in range(200)])
    notifier = RecordingNotifier()

    await run(source, notifier, make_engine(cooldown=timedelta(0)))

    assert len(notifier.texts) == 200
    assert source.closed


async def test_a_failing_source_stops_the_pipeline() -> None:
    source = FakeSource([tick("ANT", 131)], then_raise=FeedError())
    notifier = RecordingNotifier()

    with pytest.RaisesGroup(FeedError):
        await run(source, notifier)

    assert source.closed


async def test_a_failing_notifier_stops_the_pipeline_and_closes_the_source() -> None:
    source = FakeSource([tick("ANT", 131)], then_hang=True)
    notifier = RecordingNotifier(error=NotifierError())

    with pytest.RaisesGroup(NotifierError):
        await run(source, notifier)

    assert source.closed


async def test_cancelling_the_pipeline_closes_the_source() -> None:
    source = FakeSource([], then_hang=True)
    task = asyncio.create_task(run(source, RecordingNotifier()))
    async with asyncio.timeout(3):
        await source.started.wait()

    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task
    assert source.closed


async def test_cancelling_while_the_reader_waits_on_a_full_queue_closes_the_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("lookout.app.pipeline.TICK_QUEUE_SIZE", 1)
    source = FakeSource([tick("ANT", 131, minutes=n) for n in range(10)])
    engine = make_engine(states=StuckStates())
    task = asyncio.create_task(run(source, RecordingNotifier(), engine))
    async with asyncio.timeout(3):
        while source.yielded < 3:
            await asyncio.sleep(0)

    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task
    assert source.closed
