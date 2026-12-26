from __future__ import annotations

import json
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)


class AccessStore:
    """Who may use the bot: the owner and the users the owner allows.

    The owner always has access. Other users start with no access. The
    allowed user IDs are saved to a JSON file so they survive restarts.
    """

    def __init__(self, owner_id: int, path: str | os.PathLike[str] | None) -> None:
        self._owner_id = owner_id
        self._path = Path(path) if path else None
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
        if self._path is None or not self._path.is_file():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.warning("Could not read the access file: %s", self._path)
            return
        if not isinstance(raw, list):
            log.warning("The access file has a wrong format: %s", self._path)
            return
        for value in raw:
            if isinstance(value, int) and value > 0 and value != self._owner_id:
                self._users.add(value)

    def _save(self) -> None:
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            text = json.dumps(sorted(self._users), indent=2) + "\n"
            temp_path = self._path.with_name(self._path.name + ".tmp")
            temp_path.write_text(text, encoding="utf-8")
            os.replace(temp_path, self._path)
        except OSError:
            log.warning(
                "Could not save the access file: %s. The new access list is in "
                "memory only and will be lost on restart.",
                self._path,
            )
