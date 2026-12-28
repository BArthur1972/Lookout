from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from lookout.core.messages import format_alert
from lookout.core.models import Alert, Rule, RuleKind

NOW = datetime(2026, 12, 4, 21, 0, tzinfo=UTC)


def make_alert(
    kind: RuleKind,
    threshold: str,
    price: str,
    change_percent: str | None,
) -> Alert:
    rule = Rule(kind, Decimal(threshold), timedelta(hours=1))
    change = None if change_percent is None else Decimal(change_percent)
    return Alert("ANT", rule, Decimal(price), change, NOW)


@pytest.mark.parametrize(
    ("alert", "expected"),
    [
        (
            make_alert(RuleKind.PRICE_ABOVE, "130", "131.2", "4.0978"),
            "ANT is 131.20, at or above 130 (+4.10% from the previous close)",
        ),
        (
            make_alert(RuleKind.PRICE_ABOVE, "130", "131.2", None),
            "ANT is 131.20, at or above 130",
        ),
        (
            make_alert(RuleKind.PRICE_BELOW, "100", "98.5", "-1.5"),
            "ANT is 98.50, at or below 100 (-1.50% from the previous close)",
        ),
        (
            make_alert(RuleKind.PRICE_BELOW, "100", "98.5", None),
            "ANT is 98.50, at or below 100",
        ),
        (
            make_alert(RuleKind.MOVE_FROM_PREVIOUS_CLOSE, "7", "131.2", "7.2"),
            "ANT moved +7.20% from the previous close, to 131.20",
        ),
        (
            make_alert(RuleKind.MOVE_FROM_PREVIOUS_CLOSE, "7", "93", "-7.1"),
            "ANT moved -7.10% from the previous close, to 93.00",
        ),
    ],
    ids=[
        "above_with_change",
        "above_without_change",
        "below_with_change",
        "below_without_change",
        "move_up",
        "move_down",
    ],
)
def test_format_alert(alert: Alert, expected: str) -> None:
    assert format_alert(alert) == expected


@pytest.mark.parametrize(
    ("threshold", "expected"),
    [("130", "130"), ("130.00", "130"), ("100", "100"), ("7.5", "7.5")],
    ids=["integer", "trailing_zeros", "round_hundred", "fraction"],
)
def test_the_limit_has_no_trailing_zeros_or_exponent(
    threshold: str, expected: str
) -> None:
    alert = make_alert(RuleKind.PRICE_ABOVE, threshold, "200", None)

    assert format_alert(alert) == f"ANT is 200.00, at or above {expected}"


def test_a_move_alert_without_a_change_raises_value_error() -> None:
    alert = make_alert(RuleKind.MOVE_FROM_PREVIOUS_CLOSE, "7", "131.2", None)

    with pytest.raises(ValueError):
        format_alert(alert)
