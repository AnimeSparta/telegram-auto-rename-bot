from __future__ import annotations

import asyncio
import logging
import os
import threading
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from pyrogram import Client, filters
from pyrogram.types import Message

from .access import AccessStore
from .batch import InvalidFormat, build_batch_names
from .commands import register_command_handlers
from .config import ConfigError, Settings, load_settings
from .flows import register_rename_flows
from .menu import load_menu_settings, register_menu_handlers
from .metadata import MetadataStore
from .state import (
    COLLECTING,
    MAX_ACTIVE_FILES,
    WAITING_FORMAT,
    BatchFile,
    BatchSession,
    BatchStore,
    PendingFile,
    PendingQueue,
)
from .thumbnails import ThumbnailStore
from .ui import _help_text

log = logging.getLogger(__name__)


NETWORK_TIMEOUT_SECONDS = 60
NETWORK_RETRIES = 3


def _use_longer_network_timeouts() -> None:
    """Give slow networks more time before a Telegram request fails."""
    from pyrogram.session import Session

    original_invoke = Session.invoke
    if getattr(original_invoke, "_rename_bot_patch", False):
        return

    async def invoke(
        self,
        query,
        retries: int = NETWORK_RETRIES,
        timeout: float = NETWORK_TIMEOUT_SECONDS,
        sleep_threshold: float = Session.SLEEP_THRESHOLD,
    ):
        return await original_invoke(
            self, query, retries, timeout, sleep_threshold
        )

    invoke._rename_bot_patch = True
    Session.invoke = invoke


class _UserLocks:
    def __init__(self) -> None:
        self._locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)

    def for_user(self, user_id: int) -> asyncio.Lock:
        return self._locks[user_id]


class _ActiveRenames:
    def __init__(self) -> None:
        self._counts: dict[int, int] = defaultdict(int)

    def add(self, user_id: int) -> None:
        self._counts[user_id] += 1

    def remove(self, user_id: int) -> None:
        count = self._counts.get(user_id, 0) - 1
        if count > 0:
            self._counts[user_id] = count
        else:
            self._counts.pop(user_id, None)

    def any(self, user_id: int) -> bool:
        return self._counts.get(user_id, 0) > 0


def create_app(settings: Settings) -> Client:
    app = Client(
        "auto_rename_bot",
        api_id=settings.api_id,
        api_hash=settings.api_hash,
        bot_token=settings.bot_token,
        in_memory=True,
    )
    queue = PendingQueue()
    batches = BatchStore()
    locks = _UserLocks()
    active_renames = _ActiveRenames()
    access = AccessStore(settings.owner_id, settings.access_file)
    thumbs = ThumbnailStore(settings.thumbnail_dir)
    metadata = MetadataStore(settings.metadata_file)
    menu = load_menu_settings()
    help_text = _help_text(settings.max_file_size_mb)
    owner_help_text = _help_text(settings.max_file_size_mb, is_owner=True)

    async def is_allowed(message: Message) -> bool:
        user = message.from_user
        if user is not None and access.is_allowed(user.id):
            return True
        user_line = f"Your ID: {user.id}" if user is not None else ""
        await message.reply_text(
            "This bot is private. Send this ID to the owner to ask for access.\n"
            + user_line
        )
        return False


    rename_batch_and_send = register_rename_flows(
        app,
        settings=settings,
        access=access,
        thumbs=thumbs,
        metadata=metadata,
        queue=queue,
        batches=batches,
        locks=locks,
        active_renames=active_renames,
        is_allowed=is_allowed,
    )

    register_command_handlers(
        app,
        access=access,
        thumbs=thumbs,
        metadata=metadata,
        queue=queue,
        batches=batches,
        active_renames=active_renames,
        locks=locks,
        settings=settings,
        menu=menu,
        help_text=help_text,
        owner_help_text=owner_help_text,
        is_allowed=is_allowed,
        rename_batch_and_send=rename_batch_and_send,
    )

    register_menu_handlers(
        app,
        menu=menu,
        access=access,
        thumbs=thumbs,
        metadata=metadata,
        max_mb=settings.max_file_size_mb,
    )

    return app


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = b"ok"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self) -> None:
        self.send_response(200)
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        log.debug("Health check: " + format, *args)


def _start_health_server() -> ThreadingHTTPServer | None:
    """Listen on PORT for web hosts that need an open HTTP port."""
    raw_port = os.getenv("PORT", "").strip()
    if not raw_port:
        return None
    try:
        port = int(raw_port)
    except ValueError:
        log.warning("PORT is not a number: %r. Health server is off.", raw_port)
        return None
    if not 1 <= port <= 65535:
        log.warning("PORT is out of range: %s. Health server is off.", port)
        return None

    server = ThreadingHTTPServer(("0.0.0.0", port), _HealthHandler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, name="health", daemon=True)
    thread.start()
    log.info("Health check server is on port %s.", port)
    return server


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("pyrogram").setLevel(logging.WARNING)

    try:
        settings = load_settings()
    except ConfigError as exc:
        raise SystemExit(f"Configuration error: {exc}") from exc

    _use_longer_network_timeouts()
    _start_health_server()
    app = create_app(settings)
    log.info("Starting Telegram auto rename bot...")
    app.run()
