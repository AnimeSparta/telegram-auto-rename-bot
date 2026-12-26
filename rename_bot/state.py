from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

BatchStage = Literal["collecting", "waiting_format"]
COLLECTING: BatchStage = "collecting"
WAITING_FORMAT: BatchStage = "waiting_format"

# How many files the bot works on at the same time for one user.
MAX_ACTIVE_FILES = 2


@dataclass(frozen=True)
class PendingFile:
    """A file that waits for the user to send a new name."""

    chat_id: int
    message_id: int
    prompt_message_id: int | None
    original_name: str


class PendingQueue:
    """In-memory queue of files for each user.

    A file is active when it has a name prompt. At most ``limit`` files are
    active at the same time. The other files wait in the queue.
    """

    def __init__(self, limit: int = MAX_ACTIVE_FILES) -> None:
        self._limit = limit
        self._items: dict[int, list[PendingFile]] = {}

    def items(self, user_id: int) -> tuple[PendingFile, ...]:
        return tuple(self._items.get(user_id, ()))

    def has_files(self, user_id: int) -> bool:
        return bool(self._items.get(user_id))

    def add(self, user_id: int, pending: PendingFile) -> None:
        self._items.setdefault(user_id, []).append(pending)

    def next_for_prompt(self, user_id: int) -> PendingFile | None:
        """Return the first waiting file if a prompt slot is free."""
        items = self._items.get(user_id, ())
        active = sum(1 for item in items if item.prompt_message_id is not None)
        if active >= self._limit:
            return None
        for item in items:
            if item.prompt_message_id is None:
                return item
        return None

    def set_prompt(
        self, user_id: int, pending: PendingFile, prompt_message_id: int
    ) -> PendingFile | None:
        """Attach a prompt to a waiting file. Return None if it is not waiting."""
        items = self._items.get(user_id)
        if not items:
            return None
        for index, item in enumerate(items):
            if item.message_id == pending.message_id and item.prompt_message_id is None:
                updated = replace(item, prompt_message_id=prompt_message_id)
                items[index] = updated
                return updated
        return None

    def oldest_active(self, user_id: int) -> PendingFile | None:
        for item in self._items.get(user_id, ()):
            if item.prompt_message_id is not None:
                return item
        return None

    def find_by_prompt(
        self, user_id: int, prompt_message_id: int | None
    ) -> PendingFile | None:
        if prompt_message_id is None:
            return None
        for item in self._items.get(user_id, ()):
            if item.prompt_message_id == prompt_message_id:
                return item
        return None

    def pop_if(self, user_id: int, expected: PendingFile) -> PendingFile | None:
        """Remove the file only if it is still in the queue."""
        items = self._items.get(user_id)
        if not items:
            return None
        for index, item in enumerate(items):
            if item.message_id == expected.message_id:
                removed = items.pop(index)
                if not items:
                    self._items.pop(user_id, None)
                return removed
        return None

    def clear(self, user_id: int) -> tuple[PendingFile, ...]:
        return tuple(self._items.pop(user_id, ()))


@dataclass(frozen=True)
class BatchFile:
    """One file in a batch."""

    message_id: int
    original_name: str


@dataclass(frozen=True)
class BatchSession:
    """Files collected for one user and the current step of the batch."""

    chat_id: int
    stage: BatchStage = COLLECTING
    files: tuple[BatchFile, ...] = ()
    prompt_message_id: int | None = None


class BatchStore:
    """In-memory map of Telegram user ID to an open batch."""

    def __init__(self) -> None:
        self._items: dict[int, BatchSession] = {}

    def get(self, user_id: int) -> BatchSession | None:
        return self._items.get(user_id)

    def start(self, user_id: int, chat_id: int) -> BatchSession:
        session = BatchSession(chat_id=chat_id)
        self._items[user_id] = session
        return session

    def add_file(self, user_id: int, batch_file: BatchFile) -> BatchSession | None:
        """Add a file only while the batch is collecting files."""
        session = self._items.get(user_id)
        if session is None or session.stage != COLLECTING:
            return None
        updated = replace(session, files=session.files + (batch_file,))
        self._items[user_id] = updated
        return updated

    def begin_format(self, user_id: int, prompt_message_id: int) -> BatchSession | None:
        """Move a non-empty batch to the format step."""
        session = self._items.get(user_id)
        if session is None or session.stage != COLLECTING or not session.files:
            return None
        updated = replace(
            session, stage=WAITING_FORMAT, prompt_message_id=prompt_message_id
        )
        self._items[user_id] = updated
        return updated

    def pop(self, user_id: int) -> BatchSession | None:
        return self._items.pop(user_id, None)

    def pop_if(self, user_id: int, expected: BatchSession) -> BatchSession | None:
        """Remove the batch only if it is still the expected one."""
        current = self._items.get(user_id)
        if current is expected:
            return self._items.pop(user_id, None)
        return None
