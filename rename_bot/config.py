from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

MAX_TELEGRAM_BOT_FILE_MB = 2000


class ConfigError(ValueError):
    """Raised when the environment configuration is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    api_id: int
    api_hash: str
    bot_token: str
    max_file_size_mb: int = 2000
    allowed_user_ids: frozenset[int] = frozenset()

    @property
    def max_file_size_bytes(self) -> int:
        return self.max_file_size_mb * 1024 * 1024


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ConfigError(
            f"Missing required setting: {name}. "
            "Copy .env.example to .env and fill in the values."
        )
    return value


def load_settings() -> Settings:
    """Read settings from the environment, loading .env first if present."""
    load_dotenv()

    raw_api_id = _required("TELEGRAM_API_ID")
    try:
        api_id = int(raw_api_id)
    except ValueError as exc:
        raise ConfigError("TELEGRAM_API_ID must be a number.") from exc
    if api_id <= 0:
        raise ConfigError("TELEGRAM_API_ID must be a positive number.")

    api_hash = _required("TELEGRAM_API_HASH")
    bot_token = _required("TELEGRAM_BOT_TOKEN")

    raw_max_mb = os.getenv("MAX_FILE_SIZE_MB", str(MAX_TELEGRAM_BOT_FILE_MB)).strip()
    try:
        max_file_size_mb = int(raw_max_mb)
    except ValueError as exc:
        raise ConfigError("MAX_FILE_SIZE_MB must be a number.") from exc
    if not 1 <= max_file_size_mb <= MAX_TELEGRAM_BOT_FILE_MB:
        raise ConfigError(
            f"MAX_FILE_SIZE_MB must be between 1 and {MAX_TELEGRAM_BOT_FILE_MB}."
        )

    allowed_user_ids: set[int] = set()
    raw_allowed = os.getenv("ALLOWED_USER_IDS", "").strip()
    if raw_allowed:
        for part in raw_allowed.split(","):
            value = part.strip()
            if not value:
                continue
            try:
                user_id = int(value)
            except ValueError as exc:
                raise ConfigError(
                    "ALLOWED_USER_IDS must be a comma-separated list of numbers."
                ) from exc
            if user_id <= 0:
                raise ConfigError("Each ID in ALLOWED_USER_IDS must be a positive number.")
            allowed_user_ids.add(user_id)

    return Settings(
        api_id=api_id,
        api_hash=api_hash,
        bot_token=bot_token,
        max_file_size_mb=max_file_size_mb,
        allowed_user_ids=frozenset(allowed_user_ids),
    )
