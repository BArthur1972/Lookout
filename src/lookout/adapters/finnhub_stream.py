import json
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from lookout.core.models import PriceTick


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
