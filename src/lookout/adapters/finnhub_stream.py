import json
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from lookout.core.models import PriceTick

MAX_BACKOFF_SECONDS = 60


def parse_message(raw: str) -> list[PriceTick]:
    """
    Convert one raw Finnhub websocket message into price ticks.

    A trade message gives one tick for each trade in its data list. Any other
    message type, such as a ping, gives an empty list. Invalid JSON, or a trade
    with a missing or invalid field, raises ValueError.
    """
    try:
        message = json.loads(raw, parse_float=Decimal)
        if message["type"] != "trade":
            return []

        return [
            PriceTick(
                ticker=trade["s"],
                price=Decimal(trade["p"]),
                volume=Decimal(trade["v"]),
                time=datetime.fromtimestamp(
                    trade["t"] / 1000, tz=UTC
                ),  # Convert milliseconds to seconds
            )
            for trade in message["data"]
        ]
    except (KeyError, TypeError, InvalidOperation) as error:
        raise ValueError(f"Invalid Finnhub message: {error!r}") from error


# TODO: replace the own reconnect loop and this backoff with `async for ws in connect(url)`.
def backoff_delay(attempt: int, jitter: float) -> float:
    """
    Return the seconds to wait before reconnect number attempt, counted from 0.

    The wait doubles from 1 second and stops at MAX_BACKOFF_SECONDS. The jitter,
    from 0 to 1 second, is added after the limit, so the longest wait is 61 seconds.
    """
    return min(MAX_BACKOFF_SECONDS, 2**attempt) + jitter
