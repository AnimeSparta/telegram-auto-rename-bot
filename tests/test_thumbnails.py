import os
import tempfile
import unittest
from pathlib import Path

from rename_bot.thumbnails import ThumbnailStore


class ThumbnailStoreTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.store = ThumbnailStore(self._temp.name)

    def _source(self, data: bytes = b"image-data") -> str:
        path = os.path.join(self._temp.name, "source.jpg")
        Path(path).write_bytes(data)
        return path

    def test_no_thumbnail_by_default(self):
        self.assertFalse(self.store.has(1))
        self.assertIsNone(self.store.path_for(1))

    def test_save_and_get_thumbnail(self):
        source = self._source(b"jpeg-bytes")
        self.assertTrue(self.store.save(1, source))
        path = self.store.path_for(1)
        self.assertIsNotNone(path)
        self.assertTrue(path.endswith("1.jpg"))
        self.assertEqual(Path(path).read_bytes(), b"jpeg-bytes")
        self.assertTrue(self.store.has(1))
        self.assertIsNone(self.store.path_for(2))

    def test_save_replaces_old_thumbnail(self):
        self.store.save(1, self._source(b"first"))
        self.store.save(1, self._source(b"second"))
        self.assertEqual(Path(self.store.path_for(1)).read_bytes(), b"second")

    def test_remove_thumbnail(self):
        self.store.save(1, self._source())
        self.assertTrue(self.store.remove(1))
        self.assertFalse(self.store.remove(1))
        self.assertIsNone(self.store.path_for(1))

    def test_store_without_directory(self):
        store = ThumbnailStore(None)
        self.assertFalse(store.save(1, self._source()))
        self.assertFalse(store.remove(1))
        self.assertIsNone(store.path_for(1))

    def test_empty_thumbnail_file_is_ignored(self):
        self.store.save(1, self._source(b""))
        self.assertIsNone(self.store.path_for(1))


if __name__ == "__main__":
    unittest.main()
