"""Shortener access: a 12-hour pass for users who finish a short link.

The owner and the users the owner allows always have access. Other users must
open a short link. The link goes to the bot with a one-time token. When the
user arrives with that token, the bot gives a pass for a limited time.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, replace
from pathlib import Path

log = logging.getLogger(__name__)

DEFAULT_ACCESS_PASS_FILE = "data/access_passes.json"
DEFAULT_SETTINGS_FILE = "data/shortener.json"
DEFAULT_HOURS = 12
DEFAULT_TOKEN_MINUTES = 15
VERIFY_PREFIX = "verify_"
# Default shortener: Vplink. Used when SHORTENER_API_URL is empty.
# It needs SHORTENER_API_KEY.
VPLINK_API_URL = "https://vplink.in/api?api={key}&url={url}"
DEFAULT_API_URL = VPLINK_API_URL
_OFF_VALUES = {"0", "false", "no", "off", "none", "disabled"}

_URL_PATTERN = re.compile(r"https?://[^\s\"'<>\\]+")


@dataclass(frozen=True)
class ShortenerSettings:
    """Shortener settings. The feature is on when an API URL is set."""

    api_url: str = ""
    api_key: str = ""
    hours: int = DEFAULT_HOURS
    token_minutes: int = DEFAULT_TOKEN_MINUTES
    bot_username: str = ""
    pass_file: str = DEFAULT_ACCESS_PASS_FILE
    settings_file: str = DEFAULT_SETTINGS_FILE

    @property
    def enabled(self) -> bool:
        return bool(self.api_url)


def _env(name: str) -> str:
    return os.getenv(name, "").strip()


def _positive_int(name: str, default: int) -> int:
    raw = _env(name)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        log.warning("%s is not a number: %r. Using %s.", name, raw, default)
        return default
    if value <= 0:
        log.warning("%s must be positive: %r. Using %s.", name, raw, default)
        return default
    return value


def load_shortener_settings() -> ShortenerSettings:
    """Read the shortener settings from the environment."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        pass
    else:
        load_dotenv()

    pass_file = _env("ACCESS_PASS_FILE") or DEFAULT_ACCESS_PASS_FILE
    raw_api_url = _env("SHORTENER_API_URL")
    enabled_raw = _env("SHORTENER_ENABLED").lower()
    if enabled_raw in _OFF_VALUES or raw_api_url.lower() in _OFF_VALUES:
        api_url = ""
    else:
        api_url = raw_api_url or DEFAULT_API_URL
    return ShortenerSettings(
        api_url=api_url,
        api_key=_env("SHORTENER_API_KEY"),
        hours=_positive_int("SHORTENER_HOURS", DEFAULT_HOURS),
        token_minutes=_positive_int(
            "SHORTENER_TOKEN_MINUTES", DEFAULT_TOKEN_MINUTES
        ),
        bot_username=_env("BOT_USERNAME"),
        pass_file=pass_file,
        settings_file=_env("SHORTENER_SETTINGS_FILE") or DEFAULT_SETTINGS_FILE,
    )


def build_shorten_url(template: str, api_key: str, long_url: str) -> str:
    """Fill a shortener API URL template with the key and the target URL.

    The template needs ``{url}``. It can also have ``{key}`` for the API key.
    Example: ``https://gplinks.in/api?api={key}&url={url}``
    """
    target = urllib.parse.quote(long_url, safe="")
    key = urllib.parse.quote(api_key, safe="")
    url = template.strip()
    if "{url}" in url:
        url = url.replace("{url}", target)
    else:
        separator = "&" if "?" in url else "?"
        url = f"{url}{separator}url={target}"
    if "{key}" in url:
        url = url.replace("{key}", key)
    return url


def _find_url(value) -> str:
    if isinstance(value, str):
        text = value.strip()
        if text.startswith(("http://", "https://")):
            return text
    elif isinstance(value, dict):
        for item in value.values():
            found = _find_url(item)
            if found:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _find_url(item)
            if found:
                return found
    return ""


def extract_short_url(body: str) -> str:
    """Find the short link in a shortener API reply."""
    text = (body or "").strip()
    if not text:
        return ""
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if data is not None:
        found = _find_url(data)
        if found:
            return found.rstrip(".,)")
    match = _URL_PATTERN.search(text)
    if match:
        return match.group(0).rstrip(".,)")
    return ""


def _fetch_text(url: str, timeout: float) -> str:
    request = urllib.request.Request(
        url, headers={"User-Agent": "telegram-auto-rename-bot/1.0"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = response.read(65536)
    return data.decode("utf-8", errors="replace")


async def shorten_url(
    settings: ShortenerSettings, long_url: str, timeout: float = 10.0
) -> str:
    """Ask the shortener API for a short link. Return "" on failure."""
    if not settings.enabled:
        return ""
    request_url = build_shorten_url(settings.api_url, settings.api_key, long_url)
    try:
        body = await asyncio.to_thread(_fetch_text, request_url, timeout)
    except Exception as exc:
        log.warning("The URL shortener request failed: %s", exc)
        return ""
    short = extract_short_url(body)
    if not short:
        log.warning(
            "The URL shortener gave no link. Reply: %r", body[:200]
        )
    return short


def deep_link(bot_username: str, token: str) -> str:
    """Build a Telegram start link that sends the token to the bot."""
    name = bot_username.strip().lstrip("@")
    return f"https://t.me/{name}?start={VERIFY_PREFIX}{token}"


def parse_verify_payload(payload: str) -> str:
    """Return the token from a /start payload, or "" if it is not a token."""
    text = (payload or "").strip()
    if not text.startswith(VERIFY_PREFIX):
        return ""
    token = text[len(VERIFY_PREFIX):]
    return token if token else ""


def _hours_title(hours: int) -> str:
    unit = "Hour" if hours == 1 else "Hours"
    return f"{hours} {unit}"


def access_prompt_text(settings: ShortenerSettings) -> str:
    hours = _hours_title(settings.hours)
    return (
        "You need a pass to use this bot.\n\n"
        f"Tap the button below and finish the short link to get {hours} "
        "of access.\n"
        "The link starts your pass and opens the bot again.\n"
        "The pass works only for your account.\n\n"
        "When your pass ends, open the link again for a new pass."
    )


def access_granted_text(settings: ShortenerSettings, expires_at: float) -> str:
    hours = _hours_title(settings.hours)
    end = time.strftime("%H:%M UTC", time.gmtime(expires_at))
    return (
        f"Your access is active for {hours}.\n"
        f"It ends at {end}.\n\n"
        "Send a file to rename it, or use the menu below."
    )


def access_keyboard(settings: ShortenerSettings, link: str):
    from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    label = f"Get {_hours_title(settings.hours)} Access"
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(label, url=link)]]
    )


def _mask_key(key: str) -> str:
    if not key:
        return "not set"
    if len(key) <= 4:
        return "*" * len(key)
    return "*" * (len(key) - 4) + key[-4:]


def shortener_status_text(
    settings: ShortenerSettings, saved: bool = False
) -> str:
    state = "on" if settings.enabled else "off"
    lines: list[str] = []
    if saved:
        lines.extend(["Shortener saved.", ""])
    lines.extend(
        [
            f"Shortener access is {state}.",
            "",
            f"Link template: {settings.api_url or 'not set'}",
            f"API key: {_mask_key(settings.api_key)}",
            f"Pass time: {_hours_title(settings.hours)}",
            "",
            "Owner commands:",
            "/setshortener vplink YOUR_API_KEY - use Vplink",
            "/setshortener LINK_TEMPLATE YOUR_API_KEY - use your own shortener",
            "Put {url} where the target link goes. Put {key} where the key goes.",
            "/delshortener - turn the short link off. "
            "Then only the owner and granted users have access.",
            "",
            "On hosts with a temporary disk, set it again after a redeploy.",
        ]
    )
    return "\n".join(lines)


class ShortenerStore:
    """Shortener settings that the owner can change from the bot.

    Without a saved change, the bot uses the host settings. A saved change
    is stored in a small JSON file and overrides the host settings.
    """

    def __init__(
        self, env_settings: ShortenerSettings, path: str | None = None
    ) -> None:
        self._env = env_settings
        chosen = path if path is not None else env_settings.settings_file
        self._path = Path(chosen) if chosen else None
        self._override: dict[str, str] | None = None
        self._load()

    @property
    def is_saved(self) -> bool:
        return self._override is not None

    def current(self) -> ShortenerSettings:
        if self._override is None:
            return self._env
        return replace(
            self._env,
            api_url=self._override["api_url"],
            api_key=self._override["api_key"],
        )

    def set(self, api_url: str, api_key: str) -> ShortenerSettings:
        self._override = {
            "api_url": api_url.strip(),
            "api_key": api_key.strip(),
        }
        self._save()
        return self.current()

    def disable(self) -> ShortenerSettings:
        return self.set("", "")

    def reset(self) -> ShortenerSettings:
        self._override = None
        if self._path is not None:
            try:
                self._path.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                log.warning(
                    "Could not remove the shortener settings file: %s",
                    self._path,
                )
        return self.current()

    def _load(self) -> None:
        if self._path is None or not self._path.is_file():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.warning("Could not read the shortener settings file: %s", self._path)
            return
        if not isinstance(raw, dict):
            log.warning(
                "The shortener settings file has a wrong format: %s", self._path
            )
            return
        api_url = raw.get("api_url")
        api_key = raw.get("api_key", "")
        if isinstance(api_url, str) and isinstance(api_key, str):
            self._override = {
                "api_url": api_url.strip(),
                "api_key": api_key.strip(),
            }

    def _save(self) -> None:
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            text = json.dumps(self._override or {}, indent=2) + "\n"
            temp_path = self._path.with_name(self._path.name + ".tmp")
            temp_path.write_text(text, encoding="utf-8")
            os.replace(temp_path, self._path)
        except OSError:
            log.warning(
                "Could not save the shortener settings file: %s. "
                "The change is in memory only and will be lost on restart.",
                self._path,
            )


class AccessPassStore:
    """Temporary access passes saved to a JSON file.

    The file maps a Telegram user ID to the end time of the pass in seconds.
    """

    def __init__(self, path: str | os.PathLike[str] | None) -> None:
        self._path = Path(path) if path else None
        self._passes: dict[int, float] = {}
        self._load()

    def expires_at(
        self, user_id: int, now: float | None = None
    ) -> float | None:
        current = time.time() if now is None else now
        expires = self._passes.get(user_id)
        if expires is None:
            return None
        if expires <= current:
            self._passes.pop(user_id, None)
            return None
        return expires

    def active(self, user_id: int, now: float | None = None) -> bool:
        return self.expires_at(user_id, now) is not None

    def remaining_seconds(
        self, user_id: int, now: float | None = None
    ) -> int:
        current = time.time() if now is None else now
        expires = self.expires_at(user_id, current)
        if expires is None:
            return 0
        return max(0, int(expires - current))

    def grant(
        self, user_id: int, hours: float, now: float | None = None
    ) -> float:
        current = time.time() if now is None else now
        expires = current + hours * 3600
        self._passes[user_id] = expires
        self._save()
        return expires

    def clear(self, user_id: int) -> bool:
        if user_id not in self._passes:
            return False
        self._passes.pop(user_id, None)
        self._save()
        return True

    def _load(self) -> None:
        if self._path is None or not self._path.is_file():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.warning("Could not read the access pass file: %s", self._path)
            return
        if not isinstance(raw, dict):
            log.warning(
                "The access pass file has a wrong format: %s", self._path
            )
            return
        for key, value in raw.items():
            try:
                user_id = int(key)
            except (TypeError, ValueError):
                continue
            if (
                user_id > 0
                and isinstance(value, (int, float))
                and not isinstance(value, bool)
                and value > 0
            ):
                self._passes[user_id] = float(value)

    def _save(self) -> None:
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            data = {
                str(user_id): int(expires)
                for user_id, expires in sorted(self._passes.items())
            }
            text = json.dumps(data, indent=2) + "\n"
            temp_path = self._path.with_name(self._path.name + ".tmp")
            temp_path.write_text(text, encoding="utf-8")
            os.replace(temp_path, self._path)
        except OSError:
            log.warning(
                "Could not save the access pass file: %s. The new passes are "
                "in memory only and will be lost on restart.",
                self._path,
            )


class VerifyTokenStore:
    """One-time tokens that link a short link click to a Telegram user."""

    def __init__(self) -> None:
        self._items: dict[str, tuple[int, float, str]] = {}

    def _prune(self, now: float) -> None:
        expired = [
            token
            for token, (_, expires, _) in self._items.items()
            if expires <= now
        ]
        for token in expired:
            self._items.pop(token, None)

    def create(
        self, user_id: int, minutes: int, now: float | None = None
    ) -> str:
        current = time.time() if now is None else now
        self._prune(current)
        token = secrets.token_urlsafe(9)
        expires = current + max(1, minutes) * 60
        self._items[token] = (user_id, expires, "")
        return token

    def peek(self, user_id: int, now: float | None = None) -> str | None:
        """Return an open token for the user, so the link can be reused."""
        current = time.time() if now is None else now
        self._prune(current)
        for token, (owner, _, _) in self._items.items():
            if owner == user_id:
                return token
        return None

    def set_link(self, token: str, link: str) -> None:
        item = self._items.get(token)
        if item is not None:
            self._items[token] = (item[0], item[1], link)

    def clear_links(self) -> None:
        """Drop cached links so new ones use the current shortener."""
        for token, (owner, expires, _) in list(self._items.items()):
            self._items[token] = (owner, expires, "")

    def link(self, token: str) -> str:
        item = self._items.get(token)
        return item[2] if item is not None else ""

    def consume(
        self, token: str, user_id: int, now: float | None = None
    ) -> bool:
        """Use a token once. It must be open and belong to this user."""
        current = time.time() if now is None else now
        item = self._items.get(token)
        if item is None:
            return False
        owner, expires, _ = item
        if expires <= current or owner != user_id:
            return False
        self._items.pop(token, None)
        return True
