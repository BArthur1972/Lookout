from datetime import UTC, datetime
from decimal import Decimal

import pytest

from lookout.adapters.finnhub_stream import backoff_delay, parse_message
from lookout.core.models import PriceTick

TRADE_TIME = datetime(2019, 12, 5, 6, 18, 11, 134000, tzinfo=UTC)

SAMPLE_TRADE = (
    '{"type":"trade","data":'
    '[{"s":"BINANCE:BTCUSDT","p":7296.89,"t":1575526691134,"v":0.011467}]}'
)


def test_trade_message_becomes_one_tick_with_exact_decimals() -> None:
    assert parse_message(SAMPLE_TRADE) == [
        PriceTick(
            ticker="BINANCE:BTCUSDT",
            price=Decimal("7296.89"),
            volume=Decimal("0.011467"),
            time=TRADE_TIME,
        )
    ]


@pytest.mark.parametrize(
    ("milliseconds", "expected"),
    [
        (0, datetime(1970, 1, 1, tzinfo=UTC)),
        (1575526691001, datetime(2019, 12, 5, 6, 18, 11, 1000, tzinfo=UTC)),
        (1575526691134, TRADE_TIME),
        (1575526691999, datetime(2019, 12, 5, 6, 18, 11, 999000, tzinfo=UTC)),
    ],
    ids=["epoch", "one_millisecond", "sample", "last_millisecond"],
)
def test_time_is_converted_from_milliseconds_to_an_exact_utc_datetime(
    milliseconds: int, expected: datetime
) -> None:
    raw = f'{{"type":"trade","data":[{{"s":"ANT","p":1,"t":{milliseconds},"v":1}}]}}'

    (tick,) = parse_message(raw)

    assert tick.time == expected


def test_several_trades_become_several_ticks_in_order() -> None:
    raw = (
        '{"type":"trade","data":['
        '{"s":"ANT","p":10.5,"t":1575526691134,"v":1},'
        '{"s":"MSFT","p":20.25,"t":1575526691135,"v":2},'
        '{"s":"ANT","p":10.6,"t":1575526691136,"v":3}'
        "]}"
    )

    ticks = parse_message(raw)

    assert [(tick.ticker, tick.price) for tick in ticks] == [
        ("ANT", Decimal("10.5")),
        ("MSFT", Decimal("20.25")),
        ("ANT", Decimal("10.6")),
    ]


def test_integer_price_and_volume_become_decimals() -> None:
    raw = '{"type":"trade","data":[{"s":"ANT","p":100,"t":1575526691134,"v":2}]}'

    (tick,) = parse_message(raw)

    assert tick.price == Decimal(100)
    assert tick.volume == Decimal(2)


@pytest.mark.parametrize(
    "raw",
    ['{"type":"ping"}', '{"type":"something_new","data":[]}'],
    ids=["ping", "unknown_type"],
)
def test_message_that_is_not_a_trade_gives_no_ticks(raw: str) -> None:
    assert parse_message(raw) == []


def test_trade_with_empty_data_gives_no_ticks() -> None:
    assert parse_message('{"type":"trade","data":[]}') == []


@pytest.mark.parametrize(
    "raw",
    ["", "not json", "{", "[]", "null", "123", '"text"'],
    ids=[
        "empty",
        "not_json",
        "truncated",
        "list",
        "null",
        "number",
        "string",
    ],
)
def test_message_that_is_not_a_json_object_raises_value_error(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_message(raw)


@pytest.mark.parametrize(
    "raw",
    [
        '{"type":"trade"}',
        '{"type":"trade","data":[{"p":1,"t":1575526691134,"v":1}]}',
        '{"type":"trade","data":[{"s":"ANT","t":1575526691134,"v":1}]}',
        '{"type":"trade","data":[{"s":"ANT","p":1,"v":1}]}',
        '{"type":"trade","data":[{"s":"ANT","p":1,"t":1575526691134}]}',
    ],
    ids=["no_data", "no_symbol", "no_price", "no_time", "no_volume"],
)
def test_trade_with_a_missing_field_raises_value_error(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_message(raw)


@pytest.mark.parametrize(
    "raw",
    [
        '{"type":"trade","data":[{"s":"ANT","p":"abc","t":1575526691134,"v":1}]}',
        '{"type":"trade","data":[{"s":"ANT","p":null,"t":1575526691134,"v":1}]}',
        '{"type":"trade","data":[{"s":"ANT","p":1,"t":"soon","v":1}]}',
        '{"type":"trade","data":[{"s":"ANT","p":1,"t":null,"v":1}]}',
        '{"type":"trade","data":[{"s":"ANT","p":1,"t":1575526691134,"v":"lots"}]}',
    ],
    ids=["text_price", "null_price", "text_time", "null_time", "text_volume"],
)
def test_trade_with_an_invalid_value_raises_value_error(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_message(raw)


def test_one_bad_trade_in_a_message_rejects_the_whole_message() -> None:
    raw = (
        '{"type":"trade","data":['
        '{"s":"ANT","p":1,"t":1575526691134,"v":1},'
        '{"s":"ANT","t":1575526691134,"v":1}'
        "]}"
    )

    with pytest.raises(ValueError):
        parse_message(raw)


@pytest.mark.parametrize(
    ("attempt", "expected"),
    [(0, 1), (1, 2), (2, 4), (3, 8), (4, 16), (5, 32), (6, 60), (7, 60)],
    ids=[
        "first",
        "second",
        "third",
        "fourth",
        "fifth",
        "sixth",
        "capped",
        "stays_capped",
    ],
)
def test_backoff_doubles_from_one_second_and_stops_at_sixty(
    attempt: int, expected: int
) -> None:
    assert backoff_delay(attempt, jitter=0) == expected


@pytest.mark.parametrize(
    ("attempt", "jitter", "expected"),
    [(0, 0.5, 1.5), (2, 0.25, 4.25), (7, 0.5, 60.5), (3, 0.999, 8.999)],
    ids=["first", "third", "after_the_cap", "just_below_one"],
)
def test_backoff_adds_the_jitter_after_the_limit(
    attempt: int, jitter: float, expected: float
) -> None:
    assert backoff_delay(attempt, jitter) == pytest.approx(expected)


def test_backoff_does_not_overflow_after_many_attempts() -> None:
    assert backoff_delay(10_000, jitter=0) == 60
