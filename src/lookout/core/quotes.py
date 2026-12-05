from os import environ

import httpx2


def get_quote(ticker: str) -> dict:
    """Fetch the latest quote for a ticker from the Finnhub API."""
    api_key = environ.get("FINNHUB_API_KEY")

    if not api_key:
        raise ValueError("FINNHUB_API_KEY environment variable is not set")

    base_url = "https://finnhub.io/api/v1/quote"
    response = httpx2.get(
        base_url, params={"symbol": ticker}, headers={"X-Finnhub-Token": api_key}
    )
    response.raise_for_status()
    return response.json()
