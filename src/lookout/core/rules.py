from datetime import datetime
from decimal import Decimal

from lookout.core.models import (
    Alert,
    AlertState,
    PriceTick,
    Rule,
    RuleKind,
    WatchItem,
)


def rule_key(ticker: str, rule: Rule) -> str:
    """
    Return the stable ID of a rule for a ticker, for example ANT:PRICE_ABOVE:130.

    The threshold has no trailing zeros and no exponent.
    """
    threshold = format(rule.threshold.normalize(), "f")
    return f"{ticker}:{rule.kind.name}:{threshold}"


def should_fire(alert: Alert, state: AlertState | None, now: datetime) -> bool:
    """
    Decide if a true rule sends an alert, based on the last alert for the rule.

    Fire if there is no state, or if the cooldown has passed. For the move rule,
    also fire if the move at least doubled or changed sign since the last alert.
    """
    if state is None:
        return True

    if now - state.last_fired >= alert.rule.cooldown:
        return True

    if alert.rule.kind is not RuleKind.MOVE_FROM_PREVIOUS_CLOSE:
        return False

    return _move_grew_since_last_alert(state.last_change_percent, alert.change_percent)


def evaluate(item: WatchItem, previous_close: Decimal, tick: PriceTick) -> list[Alert]:
    """
    Return one alert for each rule of the item that is true for the tick.

    Boundaries are inclusive. The move rule uses the absolute change from the
    previous close. A zero previous close skips the move rule and leaves
    change_percent as None.
    """
    change_percent = _change_percent(tick.price, previous_close)
    return [
        Alert(item.ticker, rule, tick.price, change_percent, tick.time)
        for rule in item.rules
        if _is_triggered(rule, tick.price, change_percent)
    ]


def _change_percent(price: Decimal, previous_close: Decimal) -> Decimal | None:
    """Return the percent change from the previous close, or None if it is zero."""
    if previous_close == 0:
        return None
    return (price - previous_close) / previous_close * 100


def _is_triggered(rule: Rule, price: Decimal, change_percent: Decimal | None) -> bool:
    match rule.kind:
        case RuleKind.PRICE_ABOVE:
            return price >= rule.threshold
        case RuleKind.PRICE_BELOW:
            return price <= rule.threshold
        case RuleKind.MOVE_FROM_PREVIOUS_CLOSE:
            return change_percent is not None and abs(change_percent) >= rule.threshold


def _move_grew_since_last_alert(
    last_change: Decimal | None, current_change: Decimal | None
) -> bool:
    """Return True if the move at least doubled or changed sign since the last alert."""
    if last_change is None or current_change is None:
        return False

    changed_sign = last_change * current_change < 0
    doubled = abs(current_change) >= 2 * abs(last_change)
    return changed_sign or doubled
