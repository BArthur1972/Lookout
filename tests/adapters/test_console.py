import pytest

from lookout.adapters.console import ConsoleNotifier

pytestmark = pytest.mark.anyio


async def test_it_prints_the_text(capsys: pytest.CaptureFixture[str]) -> None:
    await ConsoleNotifier().send("ANT is 131.00, at or above 130")

    assert capsys.readouterr().out == "ANT is 131.00, at or above 130\n"


async def test_it_prints_each_message_on_its_own_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    notifier = ConsoleNotifier()

    await notifier.send("first")
    await notifier.send("second")

    assert capsys.readouterr().out.splitlines() == ["first", "second"]
