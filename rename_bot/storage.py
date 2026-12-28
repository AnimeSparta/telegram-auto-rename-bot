"""Settings storage for the bot.

By default each setting is saved in a small JSON file on disk. When
MONGODB_URI is set, the same JSON data is saved in a MongoDB collection
instead. That keeps the settings after a restart when the host disk is
temporary.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Protocol

from .config import ConfigError

log = logging.getLogger(__name__)

DEFAULT_MONGO_DB = "telegram_auto_rename_bot"
MONGO_COLLECTION = "settings"
MONGO_TIMEOUT_MS = 5000


class JsonStore(Protocol):
    """Saves one setting as JSON data."""

    def load(self) -> Any | None:
        ...

    def save(self, data: Any) -> bool:
        ...

    def delete(self) -> bool:
        ...


class FileJsonStore:
    """One JSON file for one setting. This is the default storage."""

    def __init__(self, path: str | os.PathLike[str] | None, label: str) -> None:
        self._path = Path(path) if path else None
        self._label = label

    @property
    def path(self) -> Path | None:
        return self._path

    def load(self) -> Any | None:
        if self._path is None or not self._path.is_file():
            return None
        try:
            return json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.warning("Could not read the %s: %s", self._label, self._path)
            return None

    def save(self, data: Any) -> bool:
        if self._path is None:
            return True
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
            temp_path = self._path.with_name(self._path.name + ".tmp")
            temp_path.write_text(text, encoding="utf-8")
            os.replace(temp_path, self._path)
            return True
        except OSError:
            log.warning(
                "Could not save the %s: %s. The new setting is in memory "
                "only and will be lost on restart.",
                self._label,
                self._path,
            )
            return False

    def delete(self) -> bool:
        if self._path is None:
            return False
        try:
            self._path.unlink()
            return True
        except FileNotFoundError:
            return False
        except OSError:
            log.warning("Could not remove the %s: %s", self._label, self._path)
            return False


class MongoJsonStore:
    """One document in a MongoDB collection for one setting."""

    def __init__(self, collection: Any, key: str, label: str) -> None:
        self._collection = collection
        self._key = key
        self._label = label

    def load(self) -> Any | None:
        try:
            doc = self._collection.find_one({"_id": self._key})
        except Exception as exc:
            log.warning("Could not read the %s from MongoDB: %s", self._label, exc)
            return None
        if not isinstance(doc, dict):
            return None
        return doc.get("data")

    def save(self, data: Any) -> bool:
        try:
            self._collection.replace_one(
                {"_id": self._key},
                {"_id": self._key, "data": data},
                upsert=True,
            )
            return True
        except Exception as exc:
            log.warning(
                "Could not save the %s to MongoDB: %s. The new setting is in "
                "memory only and will be lost on restart.",
                self._label,
                exc,
            )
            return False

    def delete(self) -> bool:
        try:
            result = self._collection.delete_one({"_id": self._key})
        except Exception as exc:
            log.warning("Could not remove the %s from MongoDB: %s", self._label, exc)
            return False
        return bool(getattr(result, "deleted_count", 0))


class Storage:
    """Makes a JSON store for each setting.

    Without MONGODB_URI the bot uses JSON files. With MONGODB_URI the bot
    connects to MongoDB and keeps every setting in one collection.
    """

    def __init__(self, mongo_uri: str = "", mongo_db: str = "") -> None:
        self._client: Any | None = None
        self._collection: Any | None = None
        uri = (mongo_uri or "").strip()
        if not uri:
            return
        try:
            from pymongo import MongoClient
        except ImportError as exc:
            raise ConfigError(
                "MONGODB_URI is set but pymongo is not installed. "
                "Run: pip install -r requirements.txt"
            ) from exc
        db_name = (mongo_db or "").strip() or DEFAULT_MONGO_DB
        client = None
        try:
            client = MongoClient(uri, serverSelectionTimeoutMS=MONGO_TIMEOUT_MS)
            client.admin.command("ping")
        except Exception as exc:
            if client is not None:
                try:
                    client.close()
                except Exception:
                    pass
            raise ConfigError(f"Could not connect to MongoDB: {exc}") from exc
        self._client = client
        self._collection = client[db_name][MONGO_COLLECTION]

    @property
    def is_mongo(self) -> bool:
        return self._collection is not None

    def store(
        self,
        key: str,
        path: str | os.PathLike[str] | None = None,
        label: str = "setting",
    ) -> JsonStore:
        """Return the store for one setting. Files are used without MongoDB."""
        if self._collection is not None:
            return MongoJsonStore(self._collection, key, label)
        return FileJsonStore(path, label)

    def close(self) -> None:
        client = self._client
        self._client = None
        self._collection = None
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
