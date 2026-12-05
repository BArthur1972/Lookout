# Lookout

Lookout watches stock prices and sends alerts to Telegram. It also sends a daily summary of brokerage positions after the market closes.

## Features

- Price alerts when a stock crosses a threshold or moves a set percentage from the previous close.
- Fast-move alerts, for example ±3% in 15 minutes.
- An end-of-day summary of positions: value, day P&L, and the biggest movers.
- Read-only brokerage holdings through SnapTrade.

## Requirements

- [uv](https://docs.astral.sh/uv/)
- Python >= 3.14. uv installs it for you.

## Setup

1. Clone the repository:
   ```bash
   git clone https://github.com/BArthur1972/Lookout.git
   cd Lookout
   ```
2. Install the dependencies:
   ```bash
   uv sync
   ```

## Usage

Run the app:

```bash
uv run lookout
```

## Development

Run the tests:

```bash
uv run pytest
```

Run the linter:

```bash
uv run ruff check
```

Format the code:

```bash
uv run ruff format
```

## Stack

- Python, uv, ruff, pytest
- Finnhub for quotes, SnapTrade for holdings, Telegram for notifications
- Azure Container Apps, Cosmos DB, Key Vault, Bicep, GitHub Actions
