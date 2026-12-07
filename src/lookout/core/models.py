from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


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
        """
        Ensure that the 'time' attribute is timezone-aware.

        datetime.utcoffset() to perform the check because it also checks if the tzinfo is set.

        Raises:
            ValueError: If 'time' is not timezone-aware.
        """
        if self.time.utcoffset() is None:
            raise ValueError("The 'time' attribute must be timezone-aware.")
