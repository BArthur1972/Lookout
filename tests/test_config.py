import pytest
from pydantic import ValidationError

from lookout.config import Settings, load_settings

SECRET_KEY = "finnhub-secret-123"
SECRET_TOKEN = "123456:telegram-secret-456"

ENV_NAMES = [
    "FINNHUB_API_KEY",
    "LOOKOUT_NOTIFIER",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
    "LOOKOUT_STALE_AFTER_SECONDS",
]


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove the real variables, so a developer's shell cannot change a test."""
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def build_settings() -> Settings:
    """Read the settings from the environment, as the app does."""
    return Settings()  # pyright: ignore[reportCallIssue]


def set_env(monkeypatch: pytest.MonkeyPatch, **values: str) -> None:
    for name, value in values.items():
        monkeypatch.setenv(name, value)


def test_settings_read_every_value_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_env(
        monkeypatch,
        FINNHUB_API_KEY=SECRET_KEY,
        LOOKOUT_NOTIFIER="telegram",
        TELEGRAM_BOT_TOKEN=SECRET_TOKEN,
        TELEGRAM_CHAT_ID="987654321",
        LOOKOUT_STALE_AFTER_SECONDS="90.5",
    )

    settings = build_settings()

    assert settings.finnhub_api_key.get_secret_value() == SECRET_KEY
    assert settings.notifier == "telegram"
    assert settings.telegram_bot_token is not None
    assert settings.telegram_bot_token.get_secret_value() == SECRET_TOKEN
    assert settings.telegram_chat_id == "987654321"
    assert settings.stale_after_seconds == 90.5


def test_settings_use_the_defaults_for_the_console_notifier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_env(monkeypatch, FINNHUB_API_KEY=SECRET_KEY, LOOKOUT_NOTIFIER="console")

    settings = build_settings()

    assert settings.notifier == "console"
    assert settings.telegram_bot_token is None
    assert settings.telegram_chat_id is None
    assert settings.stale_after_seconds == 150


def test_the_notifier_is_telegram_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(
        monkeypatch,
        FINNHUB_API_KEY=SECRET_KEY,
        TELEGRAM_BOT_TOKEN=SECRET_TOKEN,
        TELEGRAM_CHAT_ID="987654321",
    )

    assert build_settings().notifier == "telegram"


def test_the_finnhub_key_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(monkeypatch, LOOKOUT_NOTIFIER="console")

    with pytest.raises(ValidationError, match="FINNHUB_API_KEY"):
        build_settings()


@pytest.mark.parametrize(
    ("present", "missing"),
    [
        ({}, "TELEGRAM_BOT_TOKEN"),
        ({"TELEGRAM_CHAT_ID": "987654321"}, "TELEGRAM_BOT_TOKEN"),
        ({"TELEGRAM_BOT_TOKEN": SECRET_TOKEN}, "TELEGRAM_CHAT_ID"),
    ],
    ids=["neither", "no_token", "no_chat_id"],
)
def test_the_telegram_notifier_needs_the_token_and_the_chat_id(
    monkeypatch: pytest.MonkeyPatch, present: dict[str, str], missing: str
) -> None:
    set_env(monkeypatch, FINNHUB_API_KEY=SECRET_KEY, **present)

    with pytest.raises(ValidationError, match=missing):
        build_settings()


def test_an_empty_variable_counts_as_not_set(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(
        monkeypatch,
        FINNHUB_API_KEY=SECRET_KEY,
        TELEGRAM_BOT_TOKEN="",
        TELEGRAM_CHAT_ID="",
    )

    with pytest.raises(ValidationError, match="TELEGRAM_BOT_TOKEN"):
        build_settings()


def test_empty_telegram_variables_are_fine_for_the_console_notifier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_env(
        monkeypatch,
        FINNHUB_API_KEY=SECRET_KEY,
        LOOKOUT_NOTIFIER="console",
        TELEGRAM_BOT_TOKEN="",
        TELEGRAM_CHAT_ID="",
        LOOKOUT_STALE_AFTER_SECONDS="",
    )

    settings = build_settings()

    assert settings.telegram_bot_token is None
    assert settings.stale_after_seconds == 150


def test_an_empty_finnhub_key_counts_as_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_env(monkeypatch, FINNHUB_API_KEY="", LOOKOUT_NOTIFIER="console")

    with pytest.raises(ValidationError, match="FINNHUB_API_KEY"):
        build_settings()


def test_an_unknown_notifier_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(monkeypatch, FINNHUB_API_KEY=SECRET_KEY, LOOKOUT_NOTIFIER="pigeon")

    with pytest.raises(ValidationError, match="LOOKOUT_NOTIFIER"):
        build_settings()


@pytest.mark.parametrize("value", ["0", "-5", "soon"])
def test_the_stale_time_must_be_a_number_above_zero(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    set_env(
        monkeypatch,
        FINNHUB_API_KEY=SECRET_KEY,
        LOOKOUT_NOTIFIER="console",
        LOOKOUT_STALE_AFTER_SECONDS=value,
    )

    with pytest.raises(ValidationError, match="LOOKOUT_STALE_AFTER_SECONDS"):
        build_settings()


def test_the_secrets_are_hidden_in_the_text_of_the_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_env(
        monkeypatch,
        FINNHUB_API_KEY=SECRET_KEY,
        TELEGRAM_BOT_TOKEN=SECRET_TOKEN,
        TELEGRAM_CHAT_ID="987654321",
    )

    settings = build_settings()

    for text in (repr(settings), str(settings)):
        assert SECRET_KEY not in text
        assert SECRET_TOKEN not in text


def test_load_settings_returns_the_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    set_env(monkeypatch, FINNHUB_API_KEY=SECRET_KEY, LOOKOUT_NOTIFIER="console")

    settings = load_settings()

    assert settings.finnhub_api_key.get_secret_value() == SECRET_KEY


def test_load_settings_exits_with_the_name_of_each_bad_variable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_env(
        monkeypatch,
        LOOKOUT_NOTIFIER="console",
        LOOKOUT_STALE_AFTER_SECONDS="soon",
    )

    with pytest.raises(SystemExit) as exit_info:
        load_settings()

    message = str(exit_info.value)
    assert "FINNHUB_API_KEY" in message
    assert "LOOKOUT_STALE_AFTER_SECONDS" in message


def test_load_settings_never_prints_a_secret_or_an_input_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_env(
        monkeypatch,
        FINNHUB_API_KEY=SECRET_KEY,
        TELEGRAM_CHAT_ID="chat-value-789",
        LOOKOUT_STALE_AFTER_SECONDS="soon-value",
    )

    with pytest.raises(SystemExit) as exit_info:
        load_settings()

    message = str(exit_info.value)
    assert SECRET_KEY not in message
    assert "chat-value-789" not in message
    assert "soon-value" not in message


def test_load_settings_exits_when_the_telegram_values_are_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_env(monkeypatch, FINNHUB_API_KEY=SECRET_KEY)

    with pytest.raises(SystemExit, match="TELEGRAM_BOT_TOKEN"):
        load_settings()
