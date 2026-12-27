from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import Enum, auto


def _require_aware(value: datetime, name: str) -> None:
    """
    Ensure that a datetime is timezone-aware.

    datetime.utcoffset() performs the check because it also checks if the tzinfo is set.

    Raises:
        ValueError: If the datetime is not timezone-aware.
    """
    if value.utcoffset() is None:
        raise ValueError(f"The '{name}' attribute must be timezone-aware.")


@dataclass(frozen=True)
class Quote:
    ticker: str
    price: Decimal
    previous_close: Decimal
    time: datetime

    @property
    def percent_change(self) -> Decimal:
        """
        Calculate the percentage change between the current price and the previous closing price.

        Returns:
            Decimal: The percentage change.
        """
        return (self.price - self.previous_close) / self.previous_close * 100

    def __post_init__(self) -> None:
        _require_aware(self.time, "time")


@dataclass(frozen=True)
class PriceTick:
    """
    One trade from the stream. The volume is a Decimal because crypto volumes are fractional.
    """

    ticker: str
    price: Decimal
    volume: Decimal
    time: datetime

    def __post_init__(self) -> None:
        _require_aware(self.time, "time")


class RuleKind(Enum):
    PRICE_ABOVE = auto()
    PRICE_BELOW = auto()
    MOVE_FROM_PREVIOUS_CLOSE = auto()


@dataclass(frozen=True)
class Rule:
    """
    A condition to watch. For a move rule, the threshold is a plain percent: 7 means 7%.
    """

    kind: RuleKind
    threshold: Decimal
    cooldown: timedelta


@dataclass(frozen=True)
class WatchItem:
    ticker: str
    rules: tuple[Rule, ...]


@dataclass(frozen=True)
class Alert:
    """
    What the rules produce when a condition is true. The message text is built elsewhere.
    """

    ticker: str
    rule: Rule
    price: Decimal
    change_percent: Decimal | None
    time: datetime

    def __post_init__(self) -> None:
        _require_aware(self.time, "time")


@dataclass(frozen=True)
class AlertState:
    """
    The last time a rule fired for a ticker. It drives the cooldown.
    """

    ticker: str
    rule_key: str
    last_fired: datetime
    last_change_percent: Decimal | None

    def __post_init__(self) -> None:
        _require_aware(self.last_fired, "last_fired")
