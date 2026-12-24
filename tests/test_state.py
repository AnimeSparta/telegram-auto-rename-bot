import unittest

from rename_bot.state import PendingFile, PendingStore


class PendingStoreTests(unittest.TestCase):
    def setUp(self):
        self.store = PendingStore()
        self.pending = PendingFile(
            chat_id=10, message_id=20, prompt_message_id=30, original_name="old.txt"
        )

    def test_set_get_and_pop(self):
        self.store.set(1, self.pending)
        self.assertEqual(self.store.get(1), self.pending)
        self.assertEqual(self.store.pop(1), self.pending)
        self.assertIsNone(self.store.get(1))

    def test_pop_if_keeps_a_newer_file(self):
        self.store.set(1, self.pending)
        newer = PendingFile(
            chat_id=10, message_id=21, prompt_message_id=31, original_name="new.txt"
        )
        self.store.set(1, newer)
        self.assertIsNone(self.store.pop_if(1, self.pending))
        self.assertEqual(self.store.get(1), newer)

    def test_pop_if_removes_matching_file(self):
        self.store.set(1, self.pending)
        self.assertEqual(self.store.pop_if(1, self.pending), self.pending)
        self.assertIsNone(self.store.get(1))


if __name__ == "__main__":
    unittest.main()
