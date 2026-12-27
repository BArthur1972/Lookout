from collections.abc import AsyncIterator
from typing import Protocol

from lookout.core.models import PriceTick


class TradeSource(Protocol):
    def ticks(self, tickers: set[str]) -> AsyncIterator[PriceTick]:
        """
        Yield a tick for each trade of the tickers, until the caller cancels.

        An implementation handles its own reconnects. The caller never sees a
        dropped connection.
        """
        ...
