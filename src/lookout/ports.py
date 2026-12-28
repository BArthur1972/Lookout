from collections.abc import AsyncGenerator
from typing import Protocol

from lookout.core.models import AlertState, PriceTick


class TradeSource(Protocol):
    def ticks(self, tickers: set[str]) -> AsyncGenerator[PriceTick]:
        """
        Yield a tick for each trade of the tickers, until the caller cancels.

        An implementation handles its own reconnects. The caller never sees a
        dropped connection. The caller closes the generator with aclosing.
        """
        ...


class Notifier(Protocol):
    async def send(self, text: str) -> None:
        """Deliver one message to the user."""
        ...


class AlertStateRepository(Protocol):
    async def get(self, rule_key: str) -> AlertState | None:
        """Return the state saved for the rule key, or None if there is none."""
        ...

    async def save(self, state: AlertState) -> None:
        """Save the state. A state with the same rule key replaces the old one."""
        ...
