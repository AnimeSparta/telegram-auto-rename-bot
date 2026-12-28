from __future__ import annotations

import logging
import os
from typing import Any

from .storage import FileJsonStore, JsonStore

log = logging.getLogger(__name__)


class AccessStore:
    """Who may use the bot: the owner and the users the owner allows.

    The owner always has access. Other users start with no access. The
    allowed user IDs are saved to a JSON file or to MongoDB so they survive
    restarts.
    """

    def __init__(
        self,
        owner_id: int,
        path: str | os.PathLike[str] | None,
        store: JsonStore | None = None,
    ) -> None:
        self._owner_id = owner_id
        self._store = store or FileJsonStore(path, "access file")
        self._users: set[int] = set()
        self._load()

    @property
    def owner_id(self) -> int:
        return self._owner_id

    def is_owner(self, user_id: int) -> bool:
        return user_id == self._owner_id

    def is_allowed(self, user_id: int) -> bool:
        return self.is_owner(user_id) or user_id in self._users

    def users(self) -> tuple[int, ...]:
        return tuple(sorted(self._users))

    def allow(self, user_id: int) -> bool:
        """Give access to a user. Return False if nothing changed."""
        if user_id <= 0 or self.is_allowed(user_id):
            return False
        self._users.add(user_id)
        self._save()
        return True

    def deny(self, user_id: int) -> bool:
        """Remove access from a user. Return False if nothing changed."""
        if user_id not in self._users:
            return False
        self._users.remove(user_id)
        self._save()
        return True

    def _load(self) -> None:
        raw: Any = self._store.load()
        if raw is None:
            return
        if not isinstance(raw, list):
            log.warning("The access list has a wrong format.")
            return
        for value in raw:
            if isinstance(value, int) and value > 0 and value != self._owner_id:
                self._users.add(value)

    def _save(self) -> None:
        self._store.save(sorted(self._users))
