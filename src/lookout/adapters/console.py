class ConsoleNotifier:
    """Print each message instead of sending it. For local runs."""

    async def send(self, text: str) -> None:
        print(text)
