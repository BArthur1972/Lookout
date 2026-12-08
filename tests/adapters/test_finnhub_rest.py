from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal

import httpx2
import pytest

from lookout.adapters.finnhub_rest import get_quote

QUOTE_TIME = datetime(2026, 12, 4, 21, 0, tzinfo=UTC)

UNKNOWN_TICKER_PAYLOAD = {
    "c": 0,
    "d": None,
    "dp": None,
    "h": 0,
    "l": 0,
    "o": 0,
    "pc": 0,
    "t": 0,
}


def make_client(
    handler: Callable[[httpx2.Request], httpx2.Response],
) -> httpx2.Client:
    return httpx2.Client(
        base_url="https://finnhub.io/api/v1",
        transport=httpx2.MockTransport(handler),
    )


def respond_with(
    payload: dict, status_code: int = 200
) -> Callable[[httpx2.Request], httpx2.Response]:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status_code, json=payload)

    return handler


def test_get_quote_parses_response_into_quote() -> None:
    payload = {
        "c": 126,
        "d": 4.96,
        "dp": 4.0978,
        "h": 127,
        "l": 120.5,
        "o": 121,
        "pc": 121.04,
        "t": int(QUOTE_TIME.timestamp()),
    }

    with make_client(respond_with(payload)) as client:
        quote = get_quote(client, "ANT")

    assert quote is not None
    assert quote.ticker == "ANT"
    assert quote.price == Decimal(126)
    assert quote.previous_close == Decimal("121.04")
    assert quote.time == QUOTE_TIME


def test_get_quote_returns_none_for_unknown_ticker() -> None:
    with make_client(respond_with(UNKNOWN_TICKER_PAYLOAD)) as client:
        assert get_quote(client, "ZZZZ") is None


def test_get_quote_raises_on_http_error() -> None:
    handler = respond_with({"error": "Invalid API key"}, 401)

    with make_client(handler) as client, pytest.raises(httpx2.HTTPStatusError):
        get_quote(client, "ANT")


def test_get_quote_sends_symbol_to_quote_endpoint() -> None:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(200, json=UNKNOWN_TICKER_PAYLOAD)

    with make_client(handler) as client:
        get_quote(client, "ANT")

    assert len(requests) == 1
    assert requests[0].url.path == "/api/v1/quote"
    assert requests[0].url.params["symbol"] == "ANT"
