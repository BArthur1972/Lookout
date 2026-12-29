import asyncio
import contextlib
import logging
from collections.abc import Sequence
from datetime import timedelta
from decimal import Decimal
from os import environ

import httpx2

from lookout.adapters.console import ConsoleNotifier
from lookout.adapters.finnhub_rest import FINNHUB_BASE_URL, get_quote
from lookout.adapters.finnhub_stream import FinnhubStream
from lookout.adapters.memory import MemoryAlertState
from lookout.adapters.telegram import TELEGRAM_BASE_URL, TelegramNotifier
from lookout.app.engine import Engine
from lookout.app.pipeline import run_pipeline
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

    api_key = environ.get("FINNHUB_API_KEY")
    if not api_key:
        raise SystemExit("FINNHUB_API_KEY environment variable is not set")

    telegram_token = environ.get("TELEGRAM_BOT_TOKEN")
    telegram_chat_id = environ.get("TELEGRAM_CHAT_ID")
    if bool(telegram_token) != bool(telegram_chat_id):
        raise SystemExit(
            "Set both TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID, or set neither"
        )

    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run_with_api_key(api_key, telegram_token, telegram_chat_id))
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


async def run_with_api_key(
    api_key: str,
    telegram_token: str | None = None,
    telegram_chat_id: str | None = None,
) -> None:
    async with (
        httpx2.AsyncClient(
            base_url=FINNHUB_BASE_URL,
            headers={"X-Finnhub-Token": api_key},
        ) as finnhub_client,
        httpx2.AsyncClient(base_url=TELEGRAM_BASE_URL) as telegram_client,
    ):
        notifier = create_notifier(telegram_client, telegram_token, telegram_chat_id)
        await watch(finnhub_client, FinnhubStream(api_key), notifier, WATCHLIST)


def create_notifier(
    client: httpx2.AsyncClient, token: str | None, chat_id: str | None
) -> Notifier:
    """Return a Telegram notifier if both values are set, else the console one."""
    if token and chat_id:
        return TelegramNotifier(client, token, chat_id)
    logger.warning("Telegram is not set up, so alerts are printed to the console")
    return ConsoleNotifier()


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
