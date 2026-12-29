from datetime import UTC, datetime
from decimal import Decimal

import httpx2
import pytest

from lookout import format_quote, main, run
from lookout.adapters.finnhub_rest import FINNHUB_BASE_URL
from lookout.core.models import Quote

QUOTE_TIME = datetime(2026, 12, 4, 21, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("price", "previous_close", "time", "expected"),
    [
        (
            "126.00",
            "121.04",
            datetime(2026, 12, 4, 21, 0, tzinfo=UTC),
            "ANT: 126.00 (+4.10%) at 2026-12-04 16:00:00 EST",
        ),
        (
            "126.00",
            "121.04",
            datetime(2026, 7, 6, 20, 0, tzinfo=UTC),
            "ANT: 126.00 (+4.10%) at 2026-07-06 16:00:00 EDT",
        ),
        (
            "90",
            "100",
            datetime(2026, 12, 4, 21, 0, tzinfo=UTC),
            "ANT: 90.00 (-10.00%) at 2026-12-04 16:00:00 EST",
        ),
    ],
    ids=["gain_winter", "gain_summer", "loss"],
)
def test_format_quote(
    price: str, previous_close: str, time: datetime, expected: str
) -> None:
    quote = Quote(
        ticker="ANT",
        price=Decimal(price),
        previous_close=Decimal(previous_close),
        time=time,
    )

    assert format_quote(quote) == expected


@pytest.mark.anyio
async def test_run_prints_one_line_per_ticker_in_order(
    capsys: pytest.CaptureFixture[str],
) -> None:
    known = {"c": 126, "pc": 121.04, "t": int(QUOTE_TIME.timestamp())}
    unknown = {"c": 0, "pc": 0, "t": 0}

    def handler(request: httpx2.Request) -> httpx2.Response:
        payload = known if request.url.params["symbol"] == "ANT" else unknown
        return httpx2.Response(200, json=payload)

    async with httpx2.AsyncClient(
        base_url=FINNHUB_BASE_URL,
        transport=httpx2.MockTransport(handler),
    ) as client:
        await run(client, ["ANT", "ZZZZ"])

    assert capsys.readouterr().out.splitlines() == [
        "ANT: 126.00 (+4.10%) at 2026-12-04 16:00:00 EST",
        "No quote found for ticker ZZZZ",
    ]


def test_main_exits_when_api_key_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FINNHUB_API_KEY", raising=False)

    with pytest.raises(SystemExit, match="FINNHUB_API_KEY"):
        main()
