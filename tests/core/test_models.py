from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from lookout.core.models import Alert, AlertState, PriceTick, Quote, Rule, RuleKind


def make_quote(
    *,
    ticker: str = "AAPL",
    price: Decimal = Decimal("150.00"),
    previous_close: Decimal = Decimal("145.00"),
    time: datetime = datetime(2026, 12, 4, 21, 0, tzinfo=UTC),
) -> Quote:
    return Quote(
        ticker=ticker,
        price=price,
        previous_close=previous_close,
        time=time,
    )


@pytest.mark.parametrize(
    ("price", "previous_close", "expected"),
    [
        ("126.00", "121.04", "4.0978"),
        ("90", "100", "-10"),
        ("100", "100", "0"),
    ],
    ids=["gain", "loss", "no_change"],
)
def test_percent_change(price: str, previous_close: str, expected: str) -> None:
    quote = make_quote(price=Decimal(price), previous_close=Decimal(previous_close))

    assert quote.percent_change == pytest.approx(
        Decimal(expected), abs=Decimal("0.0001")
    )


def test_naive_datetime_raises_value_error() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        make_quote(time=datetime(2026, 12, 4, 21, 0))


def test_timezone_aware_datetime_is_stored() -> None:
    timezone_aware_time = datetime(2026, 12, 4, 21, 0, tzinfo=UTC)
    quote = make_quote(time=timezone_aware_time)

    assert quote.time == timezone_aware_time


NAIVE_TIME = datetime(2026, 12, 4, 21, 0)
AWARE_TIME = datetime(2026, 12, 4, 21, 0, tzinfo=UTC)
RULE = Rule(RuleKind.PRICE_ABOVE, Decimal(130), timedelta(hours=1))


@pytest.mark.parametrize(
    ("factory", "field"),
    [
        (
            lambda time: PriceTick("ANT", Decimal(126), Decimal(10), time),
            "time",
        ),
        (
            lambda time: Alert("ANT", RULE, Decimal(131), None, time),
            "time",
        ),
        (
            lambda time: AlertState("ANT", "ANT:PRICE_ABOVE:130", time, None),
            "last_fired",
        ),
    ],
    ids=["price_tick", "alert", "alert_state"],
)
def test_models_reject_naive_datetime(
    factory: Callable[[datetime], object], field: str
) -> None:
    with pytest.raises(ValueError, match=field):
        factory(NAIVE_TIME)

    assert factory(AWARE_TIME) is not None
