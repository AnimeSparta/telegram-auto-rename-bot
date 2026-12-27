import os
import unittest
from unittest import mock

try:
    from rename_bot.config import ConfigError, load_settings
except ImportError:  # pragma: no cover - dotenv is not installed
    ConfigError = None
    load_settings = None

try:
    import pyrogram  # noqa: F401
except ImportError:  # pragma: no cover - unit tests run without pyrogram
    pyrogram = None


BASE_ENV = {
    "TELEGRAM_API_ID": "1",
    "TELEGRAM_API_HASH": "hash",
    "TELEGRAM_BOT_TOKEN": "1:token",
    "OWNER_ID": "10",
}


def _load(extra: dict[str, str]):
    env = {**BASE_ENV, **extra}
    with mock.patch.dict(os.environ, env, clear=True), mock.patch(
        "rename_bot.config.load_dotenv", return_value=None
    ):
        return load_settings()


@unittest.skipUnless(load_settings, "python-dotenv is not installed")
class DatabaseChannelSettingTests(unittest.TestCase):
    def test_empty_means_off(self):
        self.assertEqual(_load({}).database_channel_id, "")

    def test_numeric_channel_id(self):
        settings = _load({"DATABASE_CHANNEL_ID": "-1001234567890"})
        self.assertEqual(settings.database_channel_id, -1001234567890)

    def test_username_channel(self):
        settings = _load({"DATABASE_CHANNEL_ID": "@my_channel"})
        self.assertEqual(settings.database_channel_id, "@my_channel")

    def test_bad_channel_id_raises(self):
        for value in ("my_channel", "0", "@", " "):
            with self.subTest(value=value):
                if value.strip() == "":
                    self.assertEqual(
                        _load({"DATABASE_CHANNEL_ID": value}).database_channel_id, ""
                    )
                    continue
                with self.assertRaises(ConfigError):
                    _load({"DATABASE_CHANNEL_ID": value})


@unittest.skipUnless(pyrogram, "pyrogram is not installed")
class DatabaseCaptionTests(unittest.TestCase):
    def test_caption_shows_file_and_user_details(self):
        from rename_bot.ui import _database_caption

        class User:
            id = 77
            first_name = "Ichigo"
            last_name = "Kurosaki"
            username = "ichigo"

        text = _database_caption(
            "My Show S01E01.mkv",
            "Show - 01.mkv",
            User(),
            "video",
            size=2 * 1024 * 1024,
            now=0,
        )
        self.assertIn("New name: My Show S01E01.mkv", text)
        self.assertIn("Old name: Show - 01.mkv", text)
        self.assertIn("User: Ichigo Kurosaki (@ichigo)", text)
        self.assertIn("User ID: 77", text)
        self.assertIn("Type: video", text)
        self.assertIn("Size: 2.0 MB", text)
        self.assertIn("1970-01-01 00:00 UTC", text)

    def test_caption_without_user_and_username(self):
        from rename_bot.ui import _database_caption

        class User:
            id = 5
            first_name = ""
            last_name = ""
            username = "onlyname"

        self.assertIn("User: @onlyname", _database_caption("a.mkv", "b.mkv", User(), "document"))
        self.assertIn("User: Unknown", _database_caption("a.mkv", "b.mkv", None, "document"))


@unittest.skipUnless(pyrogram, "pyrogram is not installed")
class DatabaseLogTests(unittest.IsolatedAsyncioTestCase):
    async def test_log_copies_file_to_channel(self):
        from rename_bot.transfer import _log_to_database

        client = mock.MagicMock()
        client.copy_message = mock.AsyncMock()
        await _log_to_database(client, -100123, 42, 9, "log caption")
        client.copy_message.assert_awaited_once_with(
            chat_id=-100123,
            from_chat_id=42,
            message_id=9,
            caption="log caption",
        )
        client.forward_messages.assert_not_called()

    async def test_log_falls_back_to_forward(self):
        from rename_bot.transfer import _log_to_database

        client = mock.MagicMock()
        client.copy_message = mock.AsyncMock(side_effect=Exception("no copy"))
        client.forward_messages = mock.AsyncMock()
        client.send_message = mock.AsyncMock()
        await _log_to_database(client, "@channel", 42, 9, "log caption")
        client.forward_messages.assert_awaited_once_with("@channel", 42, 9)
        client.send_message.assert_awaited_once_with("@channel", "log caption")

    async def test_log_failure_does_not_raise(self):
        from rename_bot.transfer import _log_to_database

        client = mock.MagicMock()
        client.copy_message = mock.AsyncMock(side_effect=Exception("no copy"))
        client.forward_messages = mock.AsyncMock(side_effect=Exception("no fwd"))
        client.send_message = mock.AsyncMock()
        await _log_to_database(client, -100123, 42, 9, "log caption")


if __name__ == "__main__":
    unittest.main()
