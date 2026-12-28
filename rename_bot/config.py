from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

MAX_TELEGRAM_BOT_FILE_MB = 2000


class ConfigError(ValueError):
    """Raised when the environment configuration is missing or invalid."""


DEFAULT_ACCESS_FILE = "data/allowed_users.json"
DEFAULT_THUMBNAIL_DIR = "data/thumbnails"
DEFAULT_METADATA_FILE = "data/metadata.json"
DEFAULT_OUTPUT_FILE = "data/output_modes.json"


@dataclass(frozen=True)
class Settings:
    api_id: int
    api_hash: str
    bot_token: str
    owner_id: int
    max_file_size_mb: int = 2000
    access_file: str = DEFAULT_ACCESS_FILE
    thumbnail_dir: str = DEFAULT_THUMBNAIL_DIR
    metadata_file: str = DEFAULT_METADATA_FILE
    output_file: str = DEFAULT_OUTPUT_FILE
    database_channel_id: int | str = ""
    mongodb_uri: str = ""
    mongodb_db: str = ""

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

    raw_owner_id = _required("OWNER_ID")
    try:
        owner_id = int(raw_owner_id)
    except ValueError as exc:
        raise ConfigError("OWNER_ID must be a number.") from exc
    if owner_id <= 0:
        raise ConfigError("OWNER_ID must be a positive number.")

    raw_max_mb = os.getenv("MAX_FILE_SIZE_MB", str(MAX_TELEGRAM_BOT_FILE_MB)).strip()
    try:
        max_file_size_mb = int(raw_max_mb)
    except ValueError as exc:
        raise ConfigError("MAX_FILE_SIZE_MB must be a number.") from exc
    if not 1 <= max_file_size_mb <= MAX_TELEGRAM_BOT_FILE_MB:
        raise ConfigError(
            f"MAX_FILE_SIZE_MB must be between 1 and {MAX_TELEGRAM_BOT_FILE_MB}."
        )

    access_file = os.getenv("ACCESS_FILE", DEFAULT_ACCESS_FILE).strip()
    if not access_file:
        access_file = DEFAULT_ACCESS_FILE

    thumbnail_dir = os.getenv("THUMBNAIL_DIR", DEFAULT_THUMBNAIL_DIR).strip()
    if not thumbnail_dir:
        thumbnail_dir = DEFAULT_THUMBNAIL_DIR

    metadata_file = os.getenv("METADATA_FILE", DEFAULT_METADATA_FILE).strip()
    if not metadata_file:
        metadata_file = DEFAULT_METADATA_FILE

    output_file = os.getenv("OUTPUT_FILE", DEFAULT_OUTPUT_FILE).strip()
    if not output_file:
        output_file = DEFAULT_OUTPUT_FILE

    database_channel_id = _database_channel_id()
    mongodb_uri = os.getenv("MONGODB_URI", "").strip()
    mongodb_db = os.getenv("MONGODB_DB", "").strip()

    return Settings(
        api_id=api_id,
        api_hash=api_hash,
        bot_token=bot_token,
        owner_id=owner_id,
        max_file_size_mb=max_file_size_mb,
        access_file=access_file,
        thumbnail_dir=thumbnail_dir,
        metadata_file=metadata_file,
        output_file=output_file,
        database_channel_id=database_channel_id,
        mongodb_uri=mongodb_uri,
        mongodb_db=mongodb_db,
    )


def _database_channel_id() -> int | str:
    """Read the optional database channel ID or @username. Empty means off."""
    raw = os.getenv("DATABASE_CHANNEL_ID", "").strip()
    if not raw:
        return ""
    if raw.startswith("@"):
        if len(raw) < 2:
            raise ConfigError(
                "DATABASE_CHANNEL_ID must be a channel ID number "
                "(like -1001234567890) or @channelusername."
            )
        return raw
    try:
        channel_id = int(raw)
    except ValueError as exc:
        raise ConfigError(
            "DATABASE_CHANNEL_ID must be a channel ID number "
            "(like -1001234567890) or @channelusername."
        ) from exc
    if channel_id == 0:
        raise ConfigError(
            "DATABASE_CHANNEL_ID must be a channel ID number "
            "(like -1001234567890) or @channelusername."
        )
    return channel_id
