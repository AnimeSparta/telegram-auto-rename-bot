import unittest

from rename_bot.state import (
    COLLECTING,
    MAX_ACTIVE_FILES,
    WAITING_FORMAT,
    BatchFile,
    BatchStore,
    PendingFile,
    PendingQueue,
)


def _waiting(message_id: int, name: str = "old.txt") -> PendingFile:
    return PendingFile(
        chat_id=10, message_id=message_id, prompt_message_id=None, original_name=name
    )


class PendingQueueTests(unittest.TestCase):
    def setUp(self):
        self.queue = PendingQueue()

    def _fill_active(self):
        first = _waiting(20)
        second = _waiting(21)
        self.queue.add(1, first)
        self.queue.add(1, second)
        first = self.queue.set_prompt(1, first, 30)
        second = self.queue.set_prompt(1, second, 31)
        return first, second

    def test_prompts_only_two_files_at_a_time(self):
        first = _waiting(20)
        second = _waiting(21)
        third = _waiting(22)
        for item in (first, second, third):
            self.queue.add(1, item)

        self.assertEqual(self.queue.next_for_prompt(1), first)
        self.assertEqual(self.queue.set_prompt(1, first, 30).prompt_message_id, 30)
        self.assertEqual(self.queue.next_for_prompt(1), second)
        self.assertEqual(self.queue.set_prompt(1, second, 31).prompt_message_id, 31)
        self.assertIsNone(self.queue.next_for_prompt(1))
        self.assertEqual(len(self.queue.items(1)), 3)

    def test_next_file_gets_a_prompt_after_one_finishes(self):
        first, second = self._fill_active()
        third = _waiting(22)
        self.queue.add(1, third)
        self.assertEqual(self.queue.pop_if(1, first), first)
        self.assertEqual(self.queue.next_for_prompt(1), third)

    def test_find_by_prompt_and_oldest_active(self):
        first, second = self._fill_active()
        self.assertEqual(self.queue.find_by_prompt(1, 31), second)
        self.assertIsNone(self.queue.find_by_prompt(1, 99))
        self.assertIsNone(self.queue.find_by_prompt(1, None))
        self.assertEqual(self.queue.oldest_active(1), first)

    def test_pop_if_removes_matching_file_only(self):
        first, second = self._fill_active()
        self.assertIsNone(self.queue.pop_if(1, _waiting(99)))
        self.assertEqual(self.queue.items(1), (first, second))
        self.assertEqual(self.queue.pop_if(1, first), first)
        self.assertEqual(self.queue.items(1), (second,))

    def test_clear_removes_all_files(self):
        first, second = self._fill_active()
        self.assertEqual(self.queue.clear(1), (first, second))
        self.assertFalse(self.queue.has_files(1))
        self.assertIsNone(self.queue.oldest_active(1))

    def test_limit_can_be_changed(self):
        queue = PendingQueue(limit=1)
        first = _waiting(20)
        second = _waiting(21)
        queue.add(1, first)
        queue.add(1, second)
        queue.set_prompt(1, first, 30)
        self.assertIsNone(queue.next_for_prompt(1))

    def test_default_limit_is_two(self):
        self.assertEqual(MAX_ACTIVE_FILES, 2)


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
