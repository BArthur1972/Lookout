from os import environ
from zoneinfo import ZoneInfo

import httpx2

from lookout.adapters.finnhub_rest import get_quote


def main() -> None:
    """
    Fetch and print the latest quote for the ANT ticker from Finnhub.
    """
    api_key = environ.get("FINNHUB_API_KEY")
    if not api_key:
        raise SystemExit("FINNHUB_API_KEY environment variable is not set")

    with httpx2.Client(
        base_url="https://finnhub.io/api/v1",
        headers={"X-Finnhub-Token": api_key},
    ) as client:
        ticker = "ANT"
        quote = get_quote(client, ticker)
        if quote is None:
            raise SystemExit(f"No quote found for ticker {ticker}")

    quote_time = quote.time.astimezone(ZoneInfo("America/New_York")).strftime(
        "%Y-%m-%d %H:%M:%S %Z"
    )

    print(f"{ticker}: {quote.price:.2f} ({quote.percent_change:+.2f}%) at {quote_time}")
