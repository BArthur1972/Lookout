import asyncio
import contextlib
import logging
from collections.abc import Sequence
from datetime import timedelta
from decimal import Decimal

import httpx2

from lookout.adapters.console import ConsoleNotifier
from lookout.adapters.finnhub_rest import FINNHUB_BASE_URL, get_quote
from lookout.adapters.finnhub_stream import FinnhubStream
from lookout.adapters.memory import MemoryAlertState
from lookout.adapters.telegram import TELEGRAM_BASE_URL, TelegramNotifier
from lookout.app.engine import Engine
from lookout.app.pipeline import run_pipeline
from lookout.config import Settings, load_settings
from lookout.core.models import Rule, RuleKind, WatchItem
from lookout.ports import Notifier, TradeSource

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
    """Watch the tickers and send an alert when a rule fires. Stop with Ctrl+C."""
    configure_logging()
    settings = load_settings()

    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run_watcher(settings))
    logger.info("Stopped")


def configure_logging() -> None:
    """Log at INFO level, but keep the HTTP libraries quiet."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # httpx2 logs each request URL, and the Telegram URL contains the bot token.
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    logging.getLogger("websockets").setLevel(logging.WARNING)


async def run_watcher(settings: Settings) -> None:
    api_key = settings.finnhub_api_key.get_secret_value()
    source = FinnhubStream(api_key, stale_after=settings.stale_after_seconds)

    async with (
        httpx2.AsyncClient(
            base_url=FINNHUB_BASE_URL,
            headers={"X-Finnhub-Token": api_key},
        ) as finnhub_client,
        httpx2.AsyncClient(base_url=TELEGRAM_BASE_URL) as telegram_client,
    ):
        notifier = create_notifier(telegram_client, settings)
        await watch(finnhub_client, source, notifier, WATCHLIST)


def create_notifier(client: httpx2.AsyncClient, settings: Settings) -> Notifier:
    """Return the notifier that the settings choose."""
    if settings.notifier == "console":
        return ConsoleNotifier()

    token = settings.telegram_bot_token
    chat_id = settings.telegram_chat_id
    if token is None or chat_id is None:
        raise ValueError("The Telegram notifier needs a bot token and a chat ID")
    return TelegramNotifier(client, token.get_secret_value(), chat_id)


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
