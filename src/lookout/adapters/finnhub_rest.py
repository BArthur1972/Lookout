import json
from datetime import UTC, datetime
from decimal import Decimal

from httpx2 import AsyncClient

from lookout.core.models import Quote

FINNHUB_BASE_URL = "https://finnhub.io/api/v1"


async def get_quote(client: AsyncClient, ticker: str) -> Quote | None:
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
    response = await client.get("/quote", params={"symbol": ticker})
    response.raise_for_status()
    # Whole numbers skip parse_float, so each field is wrapped in Decimal below.
    payload = json.loads(response.text, parse_float=Decimal)

    # Finnhub returns 0 for the timestamp if no quote is available.
    if payload["t"] == 0:
        return None

    return Quote(
        ticker=ticker,
        price=Decimal(payload["c"]),
        previous_close=Decimal(payload["pc"]),
        time=datetime.fromtimestamp(
            payload["t"], tz=UTC
        ),  # Finnhub returns the timestamp in seconds
    )
