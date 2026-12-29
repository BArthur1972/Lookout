import asyncio
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from decimal import Decimal

import httpx2
import pytest

from lookout.adapters.finnhub_rest import FINNHUB_BASE_URL, get_quote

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


SyncHandler = Callable[[httpx2.Request], httpx2.Response]
AsyncHandler = Callable[[httpx2.Request], Coroutine[None, None, httpx2.Response]]


def make_client(handler: SyncHandler | AsyncHandler) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(
        base_url=FINNHUB_BASE_URL,
        transport=httpx2.MockTransport(handler),
    )


def respond_with(
    payload: dict, status_code: int = 200
) -> Callable[[httpx2.Request], httpx2.Response]:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status_code, json=payload)

    return handler


@pytest.mark.anyio
async def test_get_quote_parses_response_into_quote() -> None:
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

    async with make_client(respond_with(payload)) as client:
        quote = await get_quote(client, "ANT")

    assert quote is not None
    assert quote.ticker == "ANT"
    assert quote.price == Decimal(126)
    assert quote.previous_close == Decimal("121.04")
    assert quote.time == QUOTE_TIME


@pytest.mark.anyio
async def test_get_quote_returns_none_for_unknown_ticker() -> None:
    async with make_client(respond_with(UNKNOWN_TICKER_PAYLOAD)) as client:
        assert await get_quote(client, "ZZZZ") is None


@pytest.mark.anyio
async def test_get_quote_raises_on_http_error() -> None:
    handler = respond_with({"error": "Invalid API key"}, 401)

    async with make_client(handler) as client:
        with pytest.raises(httpx2.HTTPStatusError):
            await get_quote(client, "ANT")


@pytest.mark.anyio
async def test_get_quote_with_gather_keeps_input_order() -> None:
    prices = {"ANT": 100, "AAPL": 200, "MSFT": 300}
    delays = {"ANT": 0.03, "AAPL": 0.01, "MSFT": 0.02}

    async def handler(request: httpx2.Request) -> httpx2.Response:
        symbol = request.url.params["symbol"]
        await asyncio.sleep(delays[symbol])
        payload = {"c": prices[symbol], "pc": 90, "t": int(QUOTE_TIME.timestamp())}
        return httpx2.Response(200, json=payload)

    async with make_client(handler) as client:
        quotes = await asyncio.gather(*(get_quote(client, ticker) for ticker in prices))

    assert all(q is not None for q in quotes)
    assert [q.ticker for q in quotes if q] == ["ANT", "AAPL", "MSFT"]
    assert [q.price for q in quotes if q] == [Decimal(100), Decimal(200), Decimal(300)]


@pytest.mark.anyio
async def test_get_quote_sends_symbol_to_quote_endpoint() -> None:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(200, json=UNKNOWN_TICKER_PAYLOAD)

    async with make_client(handler) as client:
        await get_quote(client, "ANT")

    assert len(requests) == 1
    assert requests[0].url.path == "/api/v1/quote"
    assert requests[0].url.params["symbol"] == "ANT"
