import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rename_bot.shortener import (
    AccessPassStore,
    ShortenerSettings,
    ShortenerStore,
    VerifyTokenStore,
    access_granted_text,
    access_prompt_text,
    build_shorten_url,
    deep_link,
    extract_short_url,
    load_shortener_settings,
    parse_verify_payload,
    shorten_url,
)

try:
    import pyrogram  # noqa: F401
except ImportError:  # pragma: no cover - unit tests run without pyrogram
    pyrogram = None


class LoadShortenerSettingsTests(unittest.TestCase):
    def _load(self, env: dict[str, str]) -> ShortenerSettings:
        with mock.patch.dict(os.environ, env, clear=True):
            return load_shortener_settings()

    def test_defaults(self):
        settings = self._load({})
        self.assertTrue(settings.enabled)
        self.assertEqual(settings.hours, 12)
        self.assertEqual(settings.token_minutes, 15)
        self.assertEqual(
            settings.api_url,
            "https://vplink.in/api?api={key}&url={url}",
        )
        self.assertEqual(settings.bot_username, "")

    def test_can_be_turned_off(self):
        self.assertFalse(
            self._load({"SHORTENER_ENABLED": "false"}).enabled
        )
        self.assertFalse(
            self._load({"SHORTENER_API_URL": "off"}).enabled
        )
        custom = self._load({"SHORTENER_API_URL": "https://ex.com/?url={url}"})
        self.assertTrue(custom.enabled)
        self.assertEqual(custom.api_url, "https://ex.com/?url={url}")

    def test_env_overrides(self):
        settings = self._load(
            {
                "SHORTENER_API_URL": "https://gplinks.in/api?api={key}&url={url}",
                "SHORTENER_API_KEY": "secret",
                "SHORTENER_HOURS": "6",
                "SHORTENER_TOKEN_MINUTES": "10",
                "BOT_USERNAME": "@MyRenameBot",
                "ACCESS_PASS_FILE": "data/passes.json",
            }
        )
        self.assertTrue(settings.enabled)
        self.assertEqual(settings.api_key, "secret")
        self.assertEqual(settings.hours, 6)
        self.assertEqual(settings.token_minutes, 10)
        self.assertEqual(settings.bot_username, "@MyRenameBot")
        self.assertEqual(settings.pass_file, "data/passes.json")

    def test_bad_numbers_fall_back_to_defaults(self):
        settings = self._load(
            {
                "SHORTENER_API_URL": "https://example.com/api?url={url}",
                "SHORTENER_HOURS": "many",
                "SHORTENER_TOKEN_MINUTES": "-3",
            }
        )
        self.assertEqual(settings.hours, 12)
        self.assertEqual(settings.token_minutes, 15)


class ShortenerLinkTests(unittest.TestCase):
    def test_build_shorten_url_fills_key_and_url(self):
        url = build_shorten_url(
            "https://gplinks.in/api?api={key}&url={url}",
            "abc123",
            "https://t.me/MyBot?start=verify_tok",
        )
        self.assertEqual(
            url,
            "https://gplinks.in/api?api=abc123"
            "&url=https%3A%2F%2Ft.me%2FMyBot%3Fstart%3Dverify_tok",
        )

    def test_build_shorten_url_adds_url_when_missing(self):
        url = build_shorten_url(
            "https://tinyurl.com/api-create.php", "", "https://t.me/MyBot"
        )
        self.assertEqual(
            url,
            "https://tinyurl.com/api-create.php?url=https%3A%2F%2Ft.me%2FMyBot",
        )

    def test_extract_short_url_from_plain_text_and_json(self):
        self.assertEqual(
            extract_short_url("https://short.example/abc\n"),
            "https://short.example/abc",
        )
        body = json.dumps({"status": "success", "shortenedUrl": "https://short.example/x"})
        self.assertEqual(extract_short_url(body), "https://short.example/x")
        nested = json.dumps({"data": {"url": "https://short.example/y"}})
        self.assertEqual(extract_short_url(nested), "https://short.example/y")
        self.assertEqual(extract_short_url("error: no link"), "")
        self.assertEqual(extract_short_url(""), "")

    def test_deep_link_and_payload(self):
        link = deep_link("@MyRenameBot", "tok123")
        self.assertEqual(link, "https://t.me/MyRenameBot?start=verify_tok123")
        self.assertEqual(parse_verify_payload("verify_tok123"), "tok123")
        self.assertEqual(parse_verify_payload("other"), "")
        self.assertEqual(parse_verify_payload("verify_"), "")

    def test_texts_show_hours(self):
        prompt = access_prompt_text(ShortenerSettings(hours=12))
        self.assertIn("12 Hours", prompt)
        one = access_granted_text(ShortenerSettings(hours=1), 0)
        self.assertIn("1 Hour", one)
        self.assertIn("UTC", one)

    def test_status_text_hides_key(self):
        from rename_bot.shortener import shortener_status_text

        text = shortener_status_text(
            ShortenerSettings(
                api_url="https://vplink.in/api?api={key}&url={url}",
                api_key="secret1234",
            )
        )
        self.assertIn("Shortener access is on.", text)
        self.assertIn("******1234", text)
        self.assertNotIn("secret1234", text)


class ShortenUrlTests(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_returns_empty(self):
        result = await shorten_url(ShortenerSettings(), "https://t.me/MyBot")
        self.assertEqual(result, "")

    async def test_uses_api_reply(self):
        settings = ShortenerSettings(
            api_url="https://short.example/api?url={url}",
            api_key="k",
        )
        with mock.patch(
            "rename_bot.shortener._fetch_text",
            return_value="https://short.example/abc",
        ) as fetch:
            result = await shorten_url(settings, "https://t.me/MyBot?start=verify_t")
        self.assertEqual(result, "https://short.example/abc")
        self.assertEqual(fetch.call_args.args[1], 10.0)

    async def test_api_error_returns_empty(self):
        settings = ShortenerSettings(api_url="https://short.example/api?url={url}")
        with mock.patch(
            "rename_bot.shortener._fetch_text", side_effect=OSError("down")
        ):
            result = await shorten_url(settings, "https://t.me/MyBot")
        self.assertEqual(result, "")


class AccessPassStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.path = Path(self.temp_dir.name) / "passes.json"

    def test_grant_ends_after_hours(self):
        store = AccessPassStore(self.path)
        expires = store.grant(200, 12, now=1000.0)
        self.assertEqual(expires, 1000.0 + 12 * 3600)
        self.assertTrue(store.active(200, now=1000.0))
        self.assertTrue(store.active(200, now=expires - 1))
        self.assertEqual(store.remaining_seconds(200, now=1000.0), 12 * 3600)
        self.assertEqual(store.remaining_seconds(300, now=1000.0), 0)
        self.assertFalse(store.active(200, now=expires))

    def test_passes_are_saved_and_loaded(self):
        store = AccessPassStore(self.path)
        store.grant(200, 12, now=1000.0)
        loaded = AccessPassStore(self.path)
        self.assertTrue(loaded.active(200, now=1000.0))
        self.assertFalse(loaded.active(200, now=1000.0 + 13 * 3600))

    def test_bad_file_is_ignored_and_no_path_stays_in_memory(self):
        self.path.write_text("not json", encoding="utf-8")
        broken = AccessPassStore(self.path)
        self.assertFalse(broken.active(200, now=1000.0))

        self.path.write_text(
            json.dumps({"200": 9999.0, "bad": 5, "-1": 5, "0": 5, "300": "x"}),
            encoding="utf-8",
        )
        mixed = AccessPassStore(self.path)
        self.assertTrue(mixed.active(200, now=1000.0))
        self.assertFalse(mixed.active(300, now=1000.0))

        memory = AccessPassStore(None)
        memory.grant(400, 1, now=1000.0)
        self.assertTrue(memory.active(400, now=1000.0))

    def test_clear_removes_pass(self):
        store = AccessPassStore(self.path)
        store.grant(200, 12, now=1000.0)
        self.assertTrue(store.clear(200))
        self.assertFalse(store.clear(200))
        self.assertFalse(store.active(200, now=1000.0))


class VerifyTokenStoreTests(unittest.TestCase):
    def test_token_is_one_time_and_bound_to_user(self):
        store = VerifyTokenStore()
        token = store.create(200, 15, now=1000.0)
        self.assertEqual(store.peek(200, now=1000.0), token)
        self.assertIsNone(store.peek(300, now=1000.0))
        self.assertFalse(store.consume(token, 300, now=1000.0))
        self.assertTrue(store.consume(token, 200, now=1000.0))
        self.assertFalse(store.consume(token, 200, now=1000.0))
        self.assertIsNone(store.peek(200, now=1000.0))

    def test_token_expires(self):
        store = VerifyTokenStore()
        token = store.create(200, 15, now=1000.0)
        self.assertFalse(store.consume(token, 200, now=1000.0 + 16 * 60))
        self.assertIsNone(store.peek(200, now=1000.0 + 16 * 60))

    def test_link_is_stored_for_token(self):
        store = VerifyTokenStore()
        token = store.create(200, 15, now=1000.0)
        store.set_link(token, "https://short.example/abc")
        self.assertEqual(store.link(token), "https://short.example/abc")
        self.assertEqual(store.link("missing"), "")

    def test_clear_links_drops_cached_links(self):
        store = VerifyTokenStore()
        token = store.create(200, 15, now=1000.0)
        store.set_link(token, "https://short.example/abc")
        store.clear_links()
        self.assertEqual(store.link(token), "")
        self.assertEqual(store.peek(200, now=1000.0), token)


class ShortenerStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.path = Path(self.temp_dir.name) / "shortener.json"
        self.env = ShortenerSettings(
            api_url="https://env.example/api?url={url}", api_key="envy"
        )

    def test_uses_host_settings_without_saved_change(self):
        store = ShortenerStore(self.env, str(self.path))
        self.assertFalse(store.is_saved)
        self.assertEqual(
            store.current().api_url, "https://env.example/api?url={url}"
        )
        self.assertTrue(store.current().enabled)

    def test_set_saves_and_overrides(self):
        store = ShortenerStore(self.env, str(self.path))
        store.set("https://vplink.in/api?api={key}&url={url}", "key123")
        loaded = ShortenerStore(self.env, str(self.path))
        self.assertTrue(loaded.is_saved)
        self.assertEqual(
            loaded.current().api_url,
            "https://vplink.in/api?api={key}&url={url}",
        )
        self.assertEqual(loaded.current().api_key, "key123")
        self.assertEqual(loaded.current().hours, self.env.hours)
        self.assertTrue(loaded.current().enabled)

    def test_disable_turns_off_and_stays_off(self):
        store = ShortenerStore(self.env, str(self.path))
        store.disable()
        loaded = ShortenerStore(self.env, str(self.path))
        self.assertFalse(loaded.current().enabled)

    def test_reset_goes_back_to_host_settings(self):
        store = ShortenerStore(self.env, str(self.path))
        store.disable()
        store.reset()
        self.assertFalse(store.is_saved)
        self.assertFalse(self.path.exists())
        self.assertEqual(store.current().api_url, self.env.api_url)

    def test_bad_file_is_ignored(self):
        self.path.write_text("not json", encoding="utf-8")
        store = ShortenerStore(self.env, str(self.path))
        self.assertFalse(store.is_saved)
        self.assertEqual(store.current().api_url, self.env.api_url)


@unittest.skipUnless(pyrogram, "pyrogram is not installed")
class AccessKeyboardTests(unittest.TestCase):
    def test_access_keyboard_has_url_button(self):
        from rename_bot.shortener import access_keyboard

        rows = access_keyboard(
            ShortenerSettings(hours=12), "https://short.example/abc"
        ).inline_keyboard
        flat = [button for row in rows for button in row]
        self.assertEqual(len(flat), 1)
        self.assertEqual(flat[0].text, "Get 12 Hours Access")
        self.assertEqual(flat[0].url, "https://short.example/abc")


if __name__ == "__main__":
    unittest.main()
