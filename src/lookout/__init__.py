from datetime import datetime
from zoneinfo import ZoneInfo

from lookout.core.quotes import get_quote


def main() -> None:
    """Print the latest ANT quote."""
    ticker = "ANT"
    quote = get_quote(ticker)

    timestamp = quote["t"]
    current_price = quote["c"]
    previous_close = quote["pc"]
    percent_change = ((current_price - previous_close) / previous_close) * 100

    quote_time_str = datetime.fromtimestamp(
        timestamp, tz=ZoneInfo("America/New_York")
    ).strftime("%Y-%m-%d %H:%M:%S %Z")

    print(f"{ticker}: {current_price:.2f} ({percent_change:+.2f}%) at {quote_time_str}")
