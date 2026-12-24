import unittest

from rename_bot.state import (
    COLLECTING,
    WAITING_FORMAT,
    BatchFile,
    BatchStore,
    PendingFile,
    PendingStore,
)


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


class BatchStoreTests(unittest.TestCase):
    def setUp(self):
        self.store = BatchStore()

    def test_collects_files_and_moves_to_format_step(self):
        session = self.store.start(1, 10)
        self.assertEqual(session.stage, COLLECTING)
        self.assertIsNone(self.store.begin_format(1, 99))

        first = BatchFile(message_id=21, original_name="Show - 01.mkv")
        second = BatchFile(message_id=22, original_name="Show - 02.mkv")
        updated = self.store.add_file(1, first)
        updated = self.store.add_file(1, second)
        self.assertEqual(updated.files, (first, second))

        updated = self.store.begin_format(1, 99)
        self.assertEqual(updated.stage, WAITING_FORMAT)
        self.assertEqual(updated.prompt_message_id, 99)
        self.assertIsNone(self.store.add_file(1, first))

    def test_pop_if_keeps_a_newer_batch(self):
        old = self.store.start(1, 10)
        newer = self.store.start(1, 10)
        self.assertIsNone(self.store.pop_if(1, old))
        self.assertEqual(self.store.get(1), newer)

    def test_pop_if_removes_matching_batch(self):
        session = self.store.start(1, 10)
        self.assertEqual(self.store.pop_if(1, session), session)
        self.assertIsNone(self.store.get(1))

    def test_add_file_without_batch_returns_none(self):
        self.assertIsNone(
            self.store.add_file(1, BatchFile(message_id=1, original_name="a.mkv"))
        )


if __name__ == "__main__":
    unittest.main()
