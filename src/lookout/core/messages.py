from decimal import Decimal

from lookout.core.models import Alert, RuleKind


def format_alert(alert: Alert) -> str:
    """
    Build the text of one alert.

    A price rule names the price and the limit. A move rule names the change
    from the previous close. The percent is left out when it is not known.
    A move alert without a percent raises ValueError.
    """
    change_percent = alert.change_percent
    limit = _plain(alert.rule.threshold)
    change_suffix = _change_suffix(change_percent)

    match alert.rule.kind:
        case RuleKind.PRICE_ABOVE:
            return (
                f"{alert.ticker} is {alert.price:.2f}, "
                f"at or above {limit}{change_suffix}"
            )
        case RuleKind.PRICE_BELOW:
            return (
                f"{alert.ticker} is {alert.price:.2f}, "
                f"at or below {limit}{change_suffix}"
            )
        case RuleKind.MOVE_FROM_PREVIOUS_CLOSE:
            if change_percent is None:
                raise ValueError("A move alert needs a change percent.")
            return (
                f"{alert.ticker} moved {change_percent:+.2f}% from the previous close, "
                f"to {alert.price:.2f}"
            )


def _change_suffix(change_percent: Decimal | None) -> str:
    if change_percent is None:
        return ""
    return f" ({change_percent:+.2f}% from the previous close)"


def _plain(value: Decimal) -> str:
    """Print a Decimal with no trailing zeros and no exponent."""
    return format(value.normalize(), "f")
