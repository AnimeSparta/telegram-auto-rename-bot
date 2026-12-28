import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from rename_bot.access import AccessStore
from rename_bot.config import ConfigError, load_settings
from rename_bot.metadata import MetadataStore
from rename_bot.output import OutputModeStore
from rename_bot.shortener import AccessPassStore, ShortenerSettings, ShortenerStore
from rename_bot.storage import FileJsonStore, MongoJsonStore, Storage
from rename_bot.thumbnails import ThumbnailStore


class _DeleteResult:
    def __init__(self, deleted_count: int) -> None:
        self.deleted_count = deleted_count


class FakeCollection:
    def __init__(self) -> None:
        self.docs: dict[str, dict] = {}

    def find_one(self, query):
        return self.docs.get(query["_id"])

    def replace_one(self, query, doc, upsert=False):
        self.docs[query["_id"]] = dict(doc)

    def delete_one(self, query):
        existed = self.docs.pop(query["_id"], None) is not None
        return _DeleteResult(1 if existed else 0)


class FakeStorage:
    is_mongo = True

    def __init__(self) -> None:
        self.collection = FakeCollection()

    def store(self, key, path=None, label="setting"):
        return MongoJsonStore(self.collection, key, label)


class FileStorageTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.path = Path(self._temp.name) / "setting.json"

    def test_without_uri_the_bot_uses_files(self):
        storage = Storage()
        self.assertFalse(storage.is_mongo)
        store = storage.store("access", self.path, "access list")
        self.assertIsInstance(store, FileJsonStore)
        store.save([1, 2])
        self.assertEqual(store.load(), [1, 2])
        self.assertTrue(store.delete())
        self.assertIsNone(store.load())

    def test_file_store_handles_missing_path_and_bad_json(self):
        empty = FileJsonStore(None, "access list")
        self.assertIsNone(empty.load())
        self.assertTrue(empty.save([1]))
        self.assertFalse(empty.delete())

        self.path.write_text("not json", encoding="utf-8")
        store = FileJsonStore(self.path, "access list")
        self.assertIsNone(store.load())


class MongoStorageTests(unittest.TestCase):
    def test_mongo_store_saves_loads_and_deletes(self):
        store = MongoJsonStore(FakeCollection(), "metadata", "metadata tags")
        self.assertIsNone(store.load())
        self.assertTrue(store.save({"1": {"title": "Show"}}))
        self.assertEqual(store.load(), {"1": {"title": "Show"}})
        self.assertTrue(store.delete())
        self.assertFalse(store.delete())
        self.assertIsNone(store.load())

    def test_mongo_store_failure_keeps_bot_running(self):
        collection = mock.MagicMock()
        collection.find_one.side_effect = RuntimeError("down")
        collection.replace_one.side_effect = RuntimeError("down")
        collection.delete_one.side_effect = RuntimeError("down")
        store = MongoJsonStore(collection, "metadata", "metadata tags")
        self.assertIsNone(store.load())
        self.assertFalse(store.save({}))
        self.assertFalse(store.delete())

    def test_storage_with_uri_connects_to_mongo(self):
        collection = FakeCollection()

        class FakeClient:
            def __init__(self, uri, **kwargs):
                self.uri = uri
                self.admin = mock.MagicMock()

            def __getitem__(self, name):
                self.db = name
                return {"settings": collection}

            def close(self):
                pass

        fake_pymongo = types.ModuleType("pymongo")
        fake_pymongo.MongoClient = FakeClient
        with mock.patch.dict(sys.modules, {"pymongo": fake_pymongo}):
            storage = Storage("mongodb://example", "my_bot")
        self.assertTrue(storage.is_mongo)
        store = storage.store("allowed_users", None, "access list")
        self.assertIsInstance(store, MongoJsonStore)
        store.save([200])
        self.assertEqual(store.load(), [200])
        storage.close()

    def test_bad_uri_raises_config_error(self):
        class BadClient:
            def __init__(self, uri, **kwargs):
                raise ValueError("bad uri")

        fake_pymongo = types.ModuleType("pymongo")
        fake_pymongo.MongoClient = BadClient
        with mock.patch.dict(sys.modules, {"pymongo": fake_pymongo}):
            with self.assertRaises(ConfigError):
                Storage("mongodb://bad")

    def test_stores_keep_settings_across_restarts(self):
        collection = FakeCollection()

        def mongo(key, label):
            return MongoJsonStore(collection, key, label)

        access = AccessStore(100, None, store=mongo("allowed_users", "access list"))
        access.allow(200)
        loaded_access = AccessStore(
            100, None, store=mongo("allowed_users", "access list")
        )
        self.assertEqual(loaded_access.users(), (200,))

        metadata = MetadataStore(None, store=mongo("metadata", "metadata tags"))
        metadata.update(1, {"title": "{name}", "artist": "Sparta"})
        loaded_metadata = MetadataStore(
            None, store=mongo("metadata", "metadata tags")
        )
        self.assertEqual(loaded_metadata.tags_for(1)["artist"], "Sparta")

        outputs = OutputModeStore(None, store=mongo("output_modes", "file types"))
        outputs.set(1, "document")
        loaded_outputs = OutputModeStore(
            None, store=mongo("output_modes", "file types")
        )
        self.assertEqual(loaded_outputs.mode_for(1), "document")

        passes = AccessPassStore(None, store=mongo("access_passes", "passes"))
        passes.grant(5, 1, now=1000)
        loaded_passes = AccessPassStore(None, store=mongo("access_passes", "passes"))
        self.assertTrue(loaded_passes.active(5, now=2000))

        store = ShortenerStore(
            ShortenerSettings(), None, store=mongo("shortener", "shortener")
        )
        store.set("https://vplink.in/api?api={key}&url={url}", "key")
        loaded_shortener = ShortenerStore(
            ShortenerSettings(), None, store=mongo("shortener", "shortener")
        )
        self.assertTrue(loaded_shortener.current().enabled)
        loaded_shortener.reset()
        after_reset = ShortenerStore(
            ShortenerSettings(), None, store=mongo("shortener", "shortener")
        )
        self.assertFalse(after_reset.is_saved)


class ThumbnailMongoTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.dir = Path(self._temp.name)
        self.storage = FakeStorage()

    def _write(self, data: bytes) -> str:
        source = self.dir / "source.jpg"
        source.write_bytes(data)
        return str(source)

    def test_thumbnail_comes_back_after_restart(self):
        store = ThumbnailStore(self.dir / "thumbs", storage=self.storage)
        self.assertTrue(store.save(1, self._write(b"jpeg-bytes")))
        for item in (self.dir / "thumbs").iterdir():
            item.unlink()

        again = ThumbnailStore(self.dir / "thumbs", storage=self.storage)
        path = again.path_for(1)
        self.assertIsNotNone(path)
        self.assertEqual(Path(path).read_bytes(), b"jpeg-bytes")

    def test_remove_deletes_thumbnail_from_mongo(self):
        store = ThumbnailStore(self.dir / "thumbs", storage=self.storage)
        store.save(1, self._write(b"jpeg-bytes"))
        for item in (self.dir / "thumbs").iterdir():
            item.unlink()
        self.assertTrue(store.remove(1))
        self.assertFalse(store.remove(1))
        self.assertIsNone(store.path_for(1))


class MongoSettingTests(unittest.TestCase):
    BASE_ENV = {
        "TELEGRAM_API_ID": "1",
        "TELEGRAM_API_HASH": "hash",
        "TELEGRAM_BOT_TOKEN": "1:token",
        "OWNER_ID": "10",
    }

    def _load(self, extra: dict[str, str]):
        env = {**self.BASE_ENV, **extra}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch(
            "rename_bot.config.load_dotenv", return_value=None
        ):
            return load_settings()

    def test_empty_uri_means_files(self):
        settings = self._load({})
        self.assertEqual(settings.mongodb_uri, "")
        self.assertEqual(settings.mongodb_db, "")

    def test_uri_and_database_are_read(self):
        settings = self._load(
            {"MONGODB_URI": "mongodb+srv://host/", "MONGODB_DB": "bot"}
        )
        self.assertEqual(settings.mongodb_uri, "mongodb+srv://host/")
        self.assertEqual(settings.mongodb_db, "bot")


if __name__ == "__main__":
    unittest.main()
