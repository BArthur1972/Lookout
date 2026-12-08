import json
from datetime import UTC, datetime
from decimal import Decimal

from httpx2 import Client

from lookout.core.models import Quote


def get_quote(client: Client, ticker: str) -> Quote | None:
    """
    Fetch the latest quote for the given ticker from Finnhub.

    Args:
        client: The HTTP client to use for the request.
        ticker: The ticker symbol to fetch the quote for.

    Raises:
        httpx2.HTTPStatusError: If the HTTP request fails.

    Returns:
        The latest quote for the ticker, or None if not available.
    """
    response = client.get("/quote", params={"symbol": ticker})
    response.raise_for_status()
    data = json.loads(response.text, parse_float=Decimal)

    # Finnhub returns 0 for the timestamp if no quote is available.
    if data["t"] == 0:
        return None

    return Quote(
        ticker=ticker,
        price=Decimal(data["c"]),
        previous_close=Decimal(data["pc"]),
        time=datetime.fromtimestamp(data["t"], tz=UTC),
    )
