from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from lookout.core.models import (
    Alert,
    AlertState,
    PriceTick,
    Rule,
    RuleKind,
    WatchItem,
)
from lookout.core.rules import evaluate, rule_key, should_fire

NOW = datetime(2026, 12, 4, 21, 0, tzinfo=UTC)
COOLDOWN = timedelta(hours=1)


def make_rule(
    kind: RuleKind = RuleKind.PRICE_ABOVE,
    threshold: Decimal = Decimal(130),
    cooldown: timedelta = COOLDOWN,
) -> Rule:
    return Rule(kind=kind, threshold=threshold, cooldown=cooldown)


def make_item(*rules: Rule, ticker: str = "ANT") -> WatchItem:
    return WatchItem(ticker=ticker, rules=rules)


def make_tick(price: Decimal, ticker: str = "ANT") -> PriceTick:
    return PriceTick(ticker=ticker, price=price, volume=Decimal(1), time=NOW)


@pytest.mark.parametrize(
    ("price", "fires"),
    [("129.99", False), ("130", True), ("130.01", True)],
    ids=["below_threshold", "at_threshold", "above_threshold"],
)
def test_price_above_fires_at_or_above_threshold(price: str, fires: bool) -> None:
    item = make_item(make_rule(RuleKind.PRICE_ABOVE, Decimal(130)))

    alerts = evaluate(item, Decimal(100), make_tick(Decimal(price)))

    assert bool(alerts) is fires


@pytest.mark.parametrize(
    ("price", "fires"),
    [("130.01", False), ("130", True), ("129.99", True)],
    ids=["above_threshold", "at_threshold", "below_threshold"],
)
def test_price_below_fires_at_or_below_threshold(price: str, fires: bool) -> None:
    item = make_item(make_rule(RuleKind.PRICE_BELOW, Decimal(130)))

    alerts = evaluate(item, Decimal(100), make_tick(Decimal(price)))

    assert bool(alerts) is fires


@pytest.mark.parametrize(
    ("price", "fires"),
    [
        ("100", False),
        ("106.9", False),
        ("107", True),
        ("93.1", False),
        ("93", True),
    ],
    ids=["no_change", "up_below", "up_at", "down_below", "down_at"],
)
def test_move_rule_fires_at_or_beyond_threshold_in_both_directions(
    price: str, fires: bool
) -> None:
    item = make_item(make_rule(RuleKind.MOVE_FROM_PREVIOUS_CLOSE, Decimal(7)))

    alerts = evaluate(item, Decimal(100), make_tick(Decimal(price)))

    assert bool(alerts) is fires


def test_alert_carries_tick_data_and_change_percent() -> None:
    rule = make_rule(RuleKind.PRICE_ABOVE, Decimal(125))
    tick = make_tick(Decimal(126))

    (alert,) = evaluate(make_item(rule), Decimal(120), tick)

    assert alert.ticker == "ANT"
    assert alert.rule == rule
    assert alert.price == Decimal(126)
    assert alert.change_percent == Decimal(5)
    assert alert.time == NOW


def test_price_rules_set_change_percent_even_when_the_move_rule_is_not_used() -> None:
    item = make_item(make_rule(RuleKind.PRICE_BELOW, Decimal(130)))

    (alert,) = evaluate(item, Decimal(100), make_tick(Decimal(90)))

    assert alert.change_percent == Decimal(-10)


def test_zero_previous_close_skips_move_rule_and_keeps_price_rules() -> None:
    item = make_item(
        make_rule(RuleKind.PRICE_ABOVE, Decimal(130)),
        make_rule(RuleKind.MOVE_FROM_PREVIOUS_CLOSE, Decimal(7)),
    )

    (alert,) = evaluate(item, Decimal(0), make_tick(Decimal(131)))

    assert alert.rule.kind == RuleKind.PRICE_ABOVE
    assert alert.change_percent is None


def test_several_rules_give_one_alert_for_each_true_rule_in_rule_order() -> None:
    item = make_item(
        make_rule(RuleKind.PRICE_ABOVE, Decimal(130)),
        make_rule(RuleKind.PRICE_BELOW, Decimal(125)),
        make_rule(RuleKind.MOVE_FROM_PREVIOUS_CLOSE, Decimal(7)),
    )

    alerts = evaluate(item, Decimal(100), make_tick(Decimal(131)))

    assert [a.rule.kind for a in alerts] == [
        RuleKind.PRICE_ABOVE,
        RuleKind.MOVE_FROM_PREVIOUS_CLOSE,
    ]


def test_item_without_rules_gives_no_alerts() -> None:
    assert evaluate(make_item(), Decimal(100), make_tick(Decimal(131))) == []


def make_alert(
    kind: RuleKind = RuleKind.PRICE_ABOVE,
    change_percent: Decimal | None = Decimal(8),
) -> Alert:
    rule = make_rule(kind, Decimal(7))
    return Alert("ANT", rule, Decimal(130), change_percent, NOW)


def make_state(
    elapsed: timedelta = timedelta(minutes=10),
    last_change_percent: Decimal | None = Decimal(7),
) -> AlertState:
    return AlertState("ANT", "ANT:PRICE_ABOVE:7", NOW - elapsed, last_change_percent)


@pytest.mark.parametrize(
    ("threshold", "expected"),
    [
        ("7", "ANT:PRICE_ABOVE:7"),
        ("7.00", "ANT:PRICE_ABOVE:7"),
        ("7.5", "ANT:PRICE_ABOVE:7.5"),
        ("130", "ANT:PRICE_ABOVE:130"),
        ("100", "ANT:PRICE_ABOVE:100"),
    ],
    ids=["integer", "trailing_zeros", "fraction", "hundreds", "round_hundred"],
)
def test_rule_key_formats_threshold_without_zeros_or_exponent(
    threshold: str, expected: str
) -> None:
    rule = make_rule(RuleKind.PRICE_ABOVE, Decimal(threshold))

    assert rule_key("ANT", rule) == expected


def test_rule_key_uses_the_kind_name() -> None:
    rule = make_rule(RuleKind.MOVE_FROM_PREVIOUS_CLOSE, Decimal(7))

    assert rule_key("ANT", rule) == "ANT:MOVE_FROM_PREVIOUS_CLOSE:7"


@pytest.mark.parametrize("kind", list(RuleKind), ids=lambda kind: kind.name)
def test_fires_when_there_is_no_saved_state(kind: RuleKind) -> None:
    assert should_fire(make_alert(kind), None, NOW) is True


@pytest.mark.parametrize(
    ("elapsed_minutes", "fires"),
    [(59, False), (60, True), (61, True)],
    ids=["inside_cooldown", "at_cooldown", "after_cooldown"],
)
def test_price_rule_fires_only_after_the_cooldown(
    elapsed_minutes: int, fires: bool
) -> None:
    state = make_state(elapsed=timedelta(minutes=elapsed_minutes))

    assert should_fire(make_alert(RuleKind.PRICE_ABOVE), state, NOW) is fires


def test_price_rule_ignores_a_bigger_move_inside_the_cooldown() -> None:
    alert = make_alert(RuleKind.PRICE_ABOVE, change_percent=Decimal(30))
    state = make_state(last_change_percent=Decimal(5))

    assert should_fire(alert, state, NOW) is False


@pytest.mark.parametrize(
    ("last_change", "change", "fires"),
    [
        ("7", "10", False),
        ("7", "13.9", False),
        ("7", "14", True),
        ("-7", "-13.9", False),
        ("-7", "-14", True),
        ("7", "-7", True),
        ("-7", "7", True),
    ],
    ids=[
        "up_small_growth",
        "up_just_below_double",
        "up_at_double",
        "down_just_below_double",
        "down_at_double",
        "flip_up_to_down",
        "flip_down_to_up",
    ],
)
def test_move_rule_fires_inside_the_cooldown_on_double_or_sign_flip(
    last_change: str, change: str, fires: bool
) -> None:
    alert = make_alert(RuleKind.MOVE_FROM_PREVIOUS_CLOSE, Decimal(change))
    state = make_state(last_change_percent=Decimal(last_change))

    assert should_fire(alert, state, NOW) is fires


@pytest.mark.parametrize(
    ("elapsed_minutes", "fires"),
    [(10, False), (60, True)],
    ids=["inside_cooldown", "at_cooldown"],
)
def test_move_rule_without_last_change_uses_only_the_cooldown(
    elapsed_minutes: int, fires: bool
) -> None:
    alert = make_alert(RuleKind.MOVE_FROM_PREVIOUS_CLOSE, Decimal(20))
    state = make_state(
        elapsed=timedelta(minutes=elapsed_minutes), last_change_percent=None
    )

    assert should_fire(alert, state, NOW) is fires


def test_move_rule_without_current_change_uses_only_the_cooldown() -> None:
    alert = make_alert(RuleKind.MOVE_FROM_PREVIOUS_CLOSE, change_percent=None)

    assert should_fire(alert, make_state(), NOW) is False
