from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

BatchStage = Literal["collecting", "waiting_format"]
COLLECTING: BatchStage = "collecting"
WAITING_FORMAT: BatchStage = "waiting_format"


@dataclass(frozen=True)
class PendingFile:
    """A file that waits for the user to send a new name."""

    chat_id: int
    message_id: int
    prompt_message_id: int | None
    original_name: str


class PendingStore:
    """In-memory map of Telegram user ID to the file they want to rename."""

    def __init__(self) -> None:
        self._items: dict[int, PendingFile] = {}

    def get(self, user_id: int) -> PendingFile | None:
        return self._items.get(user_id)

    def set(self, user_id: int, pending: PendingFile) -> None:
        self._items[user_id] = pending

    def pop(self, user_id: int) -> PendingFile | None:
        return self._items.pop(user_id, None)

    def pop_if(self, user_id: int, expected: PendingFile) -> PendingFile | None:
        """Remove the entry only if it is still the expected file."""
        current = self._items.get(user_id)
        if current == expected:
            return self._items.pop(user_id, None)
        return None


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
