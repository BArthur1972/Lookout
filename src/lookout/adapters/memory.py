from lookout.core.models import AlertState


class MemoryAlertState:
    """Keep the alert state in a dict. For tests and local runs."""

    def __init__(self) -> None:
        self._states: dict[str, AlertState] = {}

    async def get(self, rule_key: str) -> AlertState | None:
        return self._states.get(rule_key)

    async def save(self, state: AlertState) -> None:
        self._states[state.rule_key] = state
