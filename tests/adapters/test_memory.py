from datetime import UTC, datetime

import pytest

from lookout.adapters.memory import MemoryAlertState
from lookout.core.models import AlertState

pytestmark = pytest.mark.anyio

FIRST = datetime(2026, 12, 4, 21, 0, tzinfo=UTC)
SECOND = datetime(2026, 12, 4, 22, 0, tzinfo=UTC)


def make_state(rule_key: str = "ANT:PRICE_ABOVE:130", last_fired=FIRST) -> AlertState:
    return AlertState("ANT", rule_key, last_fired, None)


async def test_a_missing_key_gives_none() -> None:
    assert await MemoryAlertState().get("ANT:PRICE_ABOVE:130") is None


async def test_a_saved_state_is_returned_by_its_rule_key() -> None:
    states = MemoryAlertState()
    state = make_state()

    await states.save(state)

    assert await states.get("ANT:PRICE_ABOVE:130") == state


async def test_saving_again_replaces_the_state_with_the_same_key() -> None:
    states = MemoryAlertState()
    await states.save(make_state(last_fired=FIRST))

    await states.save(make_state(last_fired=SECOND))

    state = await states.get("ANT:PRICE_ABOVE:130")
    assert state is not None
    assert state.last_fired == SECOND


async def test_states_with_different_keys_do_not_affect_each_other() -> None:
    states = MemoryAlertState()
    await states.save(make_state("ANT:PRICE_ABOVE:130"))

    assert await states.get("ANT:PRICE_BELOW:100") is None
