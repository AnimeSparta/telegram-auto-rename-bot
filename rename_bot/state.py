from __future__ import annotations

from dataclasses import dataclass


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
