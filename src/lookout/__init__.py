import asyncio
from collections.abc import Sequence
from os import environ
from zoneinfo import ZoneInfo

import httpx2

from lookout.adapters.finnhub_rest import FINNHUB_BASE_URL, get_quote
from lookout.core.models import Quote

TICKERS = ["ANT", "AAPL", "MSFT"]


def main() -> None:
    """
    Entry point for the Lookout application.
    """
    api_key = environ.get("FINNHUB_API_KEY")
    if not api_key:
        raise SystemExit("FINNHUB_API_KEY environment variable is not set")

    asyncio.run(run_with_api_key(api_key))


async def run_with_api_key(api_key: str) -> None:
    """
    Create the Finnhub client and run the application with it.
    """
    async with httpx2.AsyncClient(
        base_url=FINNHUB_BASE_URL,
        headers={"X-Finnhub-Token": api_key},
    ) as client:
        await run(client, TICKERS)


async def run(client: httpx2.AsyncClient, tickers: Sequence[str]) -> None:
    """
    Fetch the latest quotes for the tickers and print one line for each.
    """
    quotes = await asyncio.gather(*(get_quote(client, ticker) for ticker in tickers))
    for ticker, quote in zip(tickers, quotes, strict=True):
        if quote is None:
            print(f"No quote found for ticker {ticker}")
            continue
        print(format_quote(quote))


def format_quote(quote: Quote) -> str:
    """
    Format the quote for display.
    """
    quote_time = quote.time.astimezone(ZoneInfo("America/New_York")).strftime(
        "%Y-%m-%d %H:%M:%S %Z"
    )
    return f"{quote.ticker}: {quote.price:.2f} ({quote.percent_change:+.2f}%) at {quote_time}"
