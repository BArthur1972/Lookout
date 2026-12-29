from collections.abc import Awaitable, Callable, Mapping, Sequence
from decimal import Decimal

from lookout.core.models import Alert, AlertState, PriceTick, WatchItem
from lookout.core.rules import evaluate, rule_key, should_fire
from lookout.ports import AlertStateRepository


class Engine:
    """
    Turn ticks into alerts.

    A tick runs the rules of its ticker. An alert that should fire goes to emit
    first, and then its state is saved. A crash between the two steps repeats an
    alert instead of losing it. The trade time is the clock for the cooldown.
    """

    def __init__(
        self,
        watchlist: Sequence[WatchItem],
        previous_closes: Mapping[str, Decimal],
        states: AlertStateRepository,
    ) -> None:
        self._items = {item.ticker: item for item in watchlist}
        self._previous_closes = previous_closes
        self._states = states

    async def process(
        self, tick: PriceTick, emit: Callable[[Alert], Awaitable[None]]
    ) -> None:
        watch_item = self._items.get(tick.ticker)
        if watch_item is None:
            return

        # Zero means unknown: price rules still run, and move rules are skipped.
        previous_close = self._previous_closes.get(tick.ticker, Decimal(0))

        for alert in evaluate(watch_item, previous_close, tick):
            state_key = rule_key(alert.ticker, alert.rule)
            state = await self._states.get(state_key)

            if not should_fire(alert, state, tick.time):
                continue

            # Emit first. A crash before the save then repeats the alert
            # instead of losing it.
            await emit(alert)
            await self._states.save(
                AlertState(alert.ticker, state_key, tick.time, alert.change_percent)
            )
