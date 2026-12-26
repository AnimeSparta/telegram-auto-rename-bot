import tempfile
import unittest
from pathlib import Path

from rename_bot.access import AccessStore


class AccessStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.path = Path(self.temp_dir.name) / "allowed_users.json"

    def test_owner_always_has_access_and_new_users_do_not(self):
        store = AccessStore(owner_id=100, path=self.path)
        self.assertTrue(store.is_owner(100))
        self.assertTrue(store.is_allowed(100))
        self.assertFalse(store.is_allowed(200))
        self.assertEqual(store.users(), ())

    def test_allow_and_deny_change_access(self):
        store = AccessStore(owner_id=100, path=self.path)
        self.assertTrue(store.allow(200))
        self.assertFalse(store.allow(200))
        self.assertFalse(store.allow(100))
        self.assertTrue(store.is_allowed(200))
        self.assertEqual(store.users(), (200,))

        self.assertTrue(store.deny(200))
        self.assertFalse(store.deny(200))
        self.assertFalse(store.is_allowed(200))

    def test_owner_cannot_be_denied_and_bad_ids_do_not_work(self):
        store = AccessStore(owner_id=100, path=self.path)
        self.assertFalse(store.deny(100))
        self.assertFalse(store.allow(0))
        self.assertFalse(store.allow(-5))
        self.assertFalse(store.allow(100))

    def test_access_list_is_saved_and_loaded(self):
        store = AccessStore(owner_id=100, path=self.path)
        store.allow(300)
        store.allow(200)
        self.assertEqual(store.users(), (200, 300))

        loaded = AccessStore(owner_id=100, path=self.path)
        self.assertEqual(loaded.users(), (200, 300))
        self.assertTrue(loaded.is_allowed(300))

    def test_bad_or_missing_file_is_ignored(self):
        missing = AccessStore(owner_id=100, path=self.path)
        self.assertEqual(missing.users(), ())

        self.path.write_text("not json", encoding="utf-8")
        broken = AccessStore(owner_id=100, path=self.path)
        self.assertTrue(broken.is_allowed(100))
        self.assertEqual(broken.users(), ())

        self.path.write_text('{"a": 1}', encoding="utf-8")
        wrong = AccessStore(owner_id=100, path=self.path)
        self.assertEqual(wrong.users(), ())

        self.path.write_text('[200, "x", -1, 100, 0]', encoding="utf-8")
        mixed = AccessStore(owner_id=100, path=self.path)
        self.assertEqual(mixed.users(), (200,))

    def test_no_path_keeps_access_in_memory(self):
        store = AccessStore(owner_id=100, path=None)
        self.assertTrue(store.allow(200))
        self.assertTrue(store.is_allowed(200))


if __name__ == "__main__":
    unittest.main()
