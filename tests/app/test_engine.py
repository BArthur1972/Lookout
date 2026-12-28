from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from lookout.adapters.memory import MemoryAlertState
from lookout.app.engine import Engine
from lookout.core.models import (
    Alert,
    AlertState,
    PriceTick,
    Rule,
    RuleKind,
    WatchItem,
)

pytestmark = pytest.mark.anyio

START = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)
COOLDOWN = timedelta(hours=1)
ABOVE_KEY = "ANT:PRICE_ABOVE:130"
MOVE_KEY = "ANT:MOVE_FROM_PREVIOUS_CLOSE:7"


def above(threshold: int = 130) -> Rule:
    return Rule(RuleKind.PRICE_ABOVE, Decimal(threshold), COOLDOWN)


def move(threshold: int = 7) -> Rule:
    return Rule(RuleKind.MOVE_FROM_PREVIOUS_CLOSE, Decimal(threshold), COOLDOWN)


def tick(price: int, minutes: int = 0, ticker: str = "ANT") -> PriceTick:
    time = START + timedelta(minutes=minutes)
    return PriceTick(ticker, Decimal(price), Decimal(1), time)


class QueueClosedError(Exception):
    pass


class Emitted:
    def __init__(self) -> None:
        self.alerts: list[Alert] = []

    async def __call__(self, alert: Alert) -> None:
        self.alerts.append(alert)


def make_engine(
    *rules: Rule,
    previous_closes: dict[str, Decimal] | None = None,
    states: MemoryAlertState | None = None,
) -> Engine:
    closes = {"ANT": Decimal(100)} if previous_closes is None else previous_closes
    return Engine(
        watchlist=[WatchItem("ANT", rules)],
        previous_closes=closes,
        states=states or MemoryAlertState(),
    )


async def test_a_tick_below_every_limit_emits_nothing_and_saves_nothing() -> None:
    states = MemoryAlertState()
    emitted = Emitted()

    await make_engine(above(), states=states).process(tick(129), emitted)

    assert emitted.alerts == []
    assert await states.get(ABOVE_KEY) is None


async def test_a_tick_above_a_limit_emits_one_alert_and_saves_the_state() -> None:
    states = MemoryAlertState()
    emitted = Emitted()
    trade = tick(131)

    await make_engine(above(), states=states).process(trade, emitted)

    (alert,) = emitted.alerts
    assert alert.rule == above()
    assert alert.price == Decimal(131)
    assert await states.get(ABOVE_KEY) == AlertState(
        ticker="ANT",
        rule_key=ABOVE_KEY,
        last_fired=trade.time,
        last_change_percent=alert.change_percent,
    )


async def test_a_second_tick_inside_the_cooldown_emits_nothing() -> None:
    engine = make_engine(above())
    emitted = Emitted()

    await engine.process(tick(131, minutes=0), emitted)
    await engine.process(tick(132, minutes=30), emitted)

    assert len(emitted.alerts) == 1


async def test_a_tick_after_the_cooldown_emits_again_and_updates_the_state() -> None:
    states = MemoryAlertState()
    engine = make_engine(above(), states=states)
    emitted = Emitted()

    await engine.process(tick(131, minutes=0), emitted)
    await engine.process(tick(132, minutes=60), emitted)

    assert len(emitted.alerts) == 2
    state = await states.get(ABOVE_KEY)
    assert state is not None
    assert state.last_fired == START + timedelta(minutes=60)


async def test_a_move_that_doubles_inside_the_cooldown_emits_again() -> None:
    engine = make_engine(move())
    emitted = Emitted()

    await engine.process(tick(107, minutes=0), emitted)
    await engine.process(tick(110, minutes=10), emitted)
    await engine.process(tick(114, minutes=20), emitted)

    assert [a.price for a in emitted.alerts] == [Decimal(107), Decimal(114)]


async def test_a_ticker_that_is_not_watched_is_ignored() -> None:
    states = MemoryAlertState()
    emitted = Emitted()

    await make_engine(above(), states=states).process(tick(500, ticker="MSFT"), emitted)

    assert emitted.alerts == []
    assert await states.get("MSFT:PRICE_ABOVE:130") is None


async def test_without_a_previous_close_price_rules_run_and_move_rules_do_not() -> None:
    engine = make_engine(above(), move(), previous_closes={})
    emitted = Emitted()

    await engine.process(tick(131), emitted)

    (alert,) = emitted.alerts
    assert alert.rule == above()
    assert alert.change_percent is None


async def test_two_true_rules_give_two_alerts_and_two_states() -> None:
    states = MemoryAlertState()
    engine = make_engine(above(), move(), states=states)
    emitted = Emitted()

    await engine.process(tick(131), emitted)

    assert [a.rule for a in emitted.alerts] == [above(), move()]
    assert await states.get(ABOVE_KEY) is not None
    assert await states.get(MOVE_KEY) is not None


async def test_the_alert_is_emitted_before_the_state_is_saved() -> None:
    events: list[str] = []

    class RecordingStates(MemoryAlertState):
        async def save(self, state: AlertState) -> None:
            events.append("save")
            await super().save(state)

    async def emit(alert: Alert) -> None:
        events.append("emit")

    await make_engine(above(), states=RecordingStates()).process(tick(131), emit)

    assert events == ["emit", "save"]


async def test_a_failing_emit_leaves_the_state_unsaved_and_raises() -> None:
    states = MemoryAlertState()

    async def failing_emit(alert: Alert) -> None:
        raise QueueClosedError

    with pytest.raises(QueueClosedError):
        await make_engine(above(), states=states).process(tick(131), failing_emit)

    assert await states.get(ABOVE_KEY) is None
