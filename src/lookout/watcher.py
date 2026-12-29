import asyncio
import contextlib
import logging
from collections.abc import Sequence
from datetime import timedelta
from decimal import Decimal
from os import environ

import httpx2

from lookout.adapters.console import ConsoleNotifier
from lookout.adapters.finnhub_rest import get_quote
from lookout.adapters.finnhub_stream import FinnhubStream
from lookout.adapters.memory import MemoryAlertState
from lookout.app.engine import Engine
from lookout.app.pipeline import run_pipeline
from lookout.core.models import Rule, RuleKind, WatchItem
from lookout.ports import Notifier, TradeSource

FINNHUB_BASE_URL = "https://finnhub.io/api/v1"

WATCHLIST = [
    WatchItem(
        ticker="BINANCE:BTCUSDT",
        rules=(
            Rule(RuleKind.PRICE_BELOW, Decimal(1_000_000), timedelta(minutes=1)),
            Rule(
                RuleKind.MOVE_FROM_PREVIOUS_CLOSE, Decimal("0.1"), timedelta(minutes=1)
            ),
        ),
    ),
]

logger = logging.getLogger(__name__)


def main() -> None:
    """Watch the tickers and print an alert when a rule fires. Stop with Ctrl+C."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("websockets").setLevel(logging.WARNING)

    api_key = environ.get("FINNHUB_API_KEY")
    if not api_key:
        raise SystemExit("FINNHUB_API_KEY environment variable is not set")

    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run_with_api_key(api_key))
    logger.info("Stopped")


async def run_with_api_key(api_key: str) -> None:
    async with httpx2.AsyncClient(
        base_url=FINNHUB_BASE_URL,
        headers={"X-Finnhub-Token": api_key},
    ) as client:
        await watch(client, FinnhubStream(api_key), ConsoleNotifier(), WATCHLIST)


async def watch(
    client: httpx2.AsyncClient,
    source: TradeSource,
    notifier: Notifier,
    watchlist: Sequence[WatchItem],
) -> None:
    """Fetch the previous closes, then run the pipeline until it ends or fails."""
    tickers = {item.ticker for item in watchlist}
    previous_closes = await fetch_previous_closes(client, tickers)
    engine = Engine(watchlist, previous_closes, MemoryAlertState())
    logger.info("Watching %s", ", ".join(sorted(tickers)))
    await run_pipeline(source, engine, notifier, tickers)


async def fetch_previous_closes(
    client: httpx2.AsyncClient, tickers: set[str]
) -> dict[str, Decimal]:
    """Return the previous close of each ticker that Finnhub knows."""
    sorted_tickers = sorted(tickers)
    quotes = await asyncio.gather(
        *(get_quote(client, ticker) for ticker in sorted_tickers)
    )

    closes: dict[str, Decimal] = {}
    for ticker, quote in zip(sorted_tickers, quotes, strict=True):
        if quote is None:
            logger.warning(
                "No previous close for %s, so its move rules are skipped", ticker
            )
            continue
        closes[ticker] = quote.previous_close
    return closes


if __name__ == "__main__":
    main()
