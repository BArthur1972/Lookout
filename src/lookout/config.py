from typing import Literal, Self

from pydantic import Field, SecretStr, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    The settings of the watcher, read from the environment variables.

    FINNHUB_API_KEY is required. LOOKOUT_NOTIFIER is "telegram" or "console"
    and defaults to "telegram". With "telegram", TELEGRAM_BOT_TOKEN and
    TELEGRAM_CHAT_ID are also required. LOOKOUT_STALE_AFTER_SECONDS is a number
    above 0 and defaults to 150. An empty variable counts as not set.
    """

    model_config = SettingsConfigDict(env_ignore_empty=True)

    finnhub_api_key: SecretStr = Field(validation_alias="FINNHUB_API_KEY")
    notifier: Literal["telegram", "console"] = Field(
        default="telegram", validation_alias="LOOKOUT_NOTIFIER"
    )
    telegram_bot_token: SecretStr | None = Field(
        default=None, validation_alias="TELEGRAM_BOT_TOKEN"
    )
    telegram_chat_id: str | None = Field(
        default=None, validation_alias="TELEGRAM_CHAT_ID"
    )
    stale_after_seconds: float = Field(
        default=150, gt=0, validation_alias="LOOKOUT_STALE_AFTER_SECONDS"
    )

    @model_validator(mode="after")
    def _require_telegram_values(self) -> Self:
        """Check the Telegram values, which are required only for that notifier."""
        needs_telegram = self.notifier == "telegram"
        if needs_telegram and not (self.telegram_bot_token and self.telegram_chat_id):
            raise ValueError(
                "TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are required "
                "when LOOKOUT_NOTIFIER is telegram"
            )
        return self


def load_settings() -> Settings:
    """
    Return the settings from the environment, or exit with a message.

    The message names each variable that is missing or invalid. It never
    contains the value of a variable.
    """
    try:
        return Settings()  # pyright: ignore[reportCallIssue]
    except ValidationError as error:
        problems = [
            f"{'.'.join(str(part) for part in item['loc']) or 'settings'}: "
            f"{item['msg']}"
            for item in error.errors()
        ]
        raise SystemExit("Invalid settings:\n" + "\n".join(problems)) from None
