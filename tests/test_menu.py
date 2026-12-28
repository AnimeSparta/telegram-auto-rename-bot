import os
import unittest
from unittest import mock

from rename_bot.menu import (
    DEFAULT_DESCRIPTION,
    DEFAULT_FEATURES,
    DEFAULT_TITLE,
    MenuSettings,
    about_text,
    caption_text,
    donate_text,
    filetype_text,
    format_text,
    home_text,
    link_missing_text,
    load_menu_settings,
    meta_text,
    sequence_text,
    settings_text,
    thumb_text,
)

try:
    import pyrogram  # noqa: F401
except ImportError:  # pragma: no cover - unit tests run without pyrogram
    pyrogram = None


class _User:
    def __init__(self, user_id: int = 7, first_name: str = "Ichigo"):
        self.id = user_id
        self.first_name = first_name


class LoadMenuSettingsTests(unittest.TestCase):
    def _load(self, env: dict[str, str]) -> MenuSettings:
        with mock.patch.dict(os.environ, env, clear=True):
            return load_menu_settings()

    def test_defaults(self):
        menu = self._load({})
        self.assertEqual(menu.title, DEFAULT_TITLE)
        self.assertEqual(menu.description, DEFAULT_DESCRIPTION)
        self.assertEqual(menu.features, DEFAULT_FEATURES)
        self.assertEqual(menu.photo, "")
        self.assertEqual(menu.updates_url, "")

    def test_env_overrides(self):
        menu = self._load(
            {
                "BOT_PHOTO": "https://example.com/a.jpg",
                "BOT_TITLE": "My Rename Bot",
                "BOT_DESCRIPTION": "Short text.",
                "MAINTAINER": "@Sparta",
                "UPDATES_URL": "@my_channel",
                "SUPPORT_URL": "https://t.me/support",
                "ABOUT_URL": "https://t.me/about",
                "DEVELOPER_URL": "https://t.me/dev",
                "SEQUENCE_URL": "@SequenceProBot",
                "DONATE_URL": "https://t.me/donate",
            }
        )
        self.assertEqual(menu.photo, "https://example.com/a.jpg")
        self.assertEqual(menu.title, "My Rename Bot")
        self.assertEqual(menu.description, "Short text.")
        self.assertEqual(menu.maintainer, "@Sparta")
        self.assertEqual(menu.updates_url, "@my_channel")
        self.assertEqual(menu.sequence_url, "@SequenceProBot")

    def test_features_split_on_pipe_and_newline(self):
        menu = self._load({"BOT_FEATURES": "Fast | Safe\n- Easy to use"})
        self.assertEqual(menu.features, ("Fast", "Safe", "Easy to use"))

    def test_blank_features_use_defaults(self):
        menu = self._load({"BOT_FEATURES": " | "})
        self.assertEqual(menu.features, DEFAULT_FEATURES)


class MenuTextTests(unittest.TestCase):
    def test_home_text_shows_title_features_user_and_maintainer(self):
        menu = MenuSettings(
            title="My Bot",
            description="Rename files fast.",
            features=("Feature A", "Feature B"),
            maintainer="@Sparta",
        )
        text = home_text(menu, _User(), 2000)
        self.assertIn("<b>My Bot</b>", text)
        self.assertIn("Rename files fast.", text)
        self.assertIn("• Feature A", text)
        self.assertIn("• Feature B", text)
        self.assertIn("User: Ichigo", text)
        self.assertIn("ID: 7", text)
        self.assertIn("Max file size: 2000 MB", text)
        self.assertIn("MAINTAINED BY", text)
        self.assertIn("@Sparta", text)
        self.assertIn("USER INFO", text)

    def test_home_text_escapes_html(self):
        menu = MenuSettings(title="<b>Bad</b>", description="a & b")
        text = home_text(menu, _User(first_name="<i>x</i>"), 50)
        self.assertIn("&lt;b&gt;Bad&lt;/b&gt;", text)
        self.assertIn("a &amp; b", text)
        self.assertIn("&lt;i&gt;x&lt;/i&gt;", text)

    def test_home_text_hides_empty_maintainer(self):
        text = home_text(MenuSettings(maintainer=""), _User(), 2000)
        self.assertNotIn("MAINTAINED BY", text)

    def test_settings_text_lists_commands_and_sequence(self):
        text = settings_text(MenuSettings())
        for command in (
            "/batch", "/done", "/thumb", "/filetype", "/metadata", "/help"
        ):
            self.assertIn(command, text)
        self.assertIn("{episode:02}", text)
        self.assertIn("HELP &amp; COMMANDS", text)

    def test_about_text(self):
        menu = MenuSettings(title="My Bot", features=("Fast",), maintainer="Me")
        text = about_text(menu, 2000)
        self.assertIn("My Bot", text)
        self.assertIn("• Fast", text)
        self.assertIn("Max file size: 2000 MB", text)
        self.assertIn("Maintained by: Me", text)

    def test_format_text(self):
        text = format_text()
        self.assertIn("/batch", text)
        self.assertIn("/done", text)
        self.assertIn("{episode:02}", text)

    def test_thumb_text_shows_status(self):
        self.assertIn("Your thumbnail is set.", thumb_text(True))
        self.assertIn("You have no thumbnail set.", thumb_text(False))
        self.assertIn("/delthumb", thumb_text(False))

    def test_caption_text(self):
        self.assertIn("caption", caption_text().lower())

    def test_filetype_text_shows_modes(self):
        self.assertIn("Auto", filetype_text("auto"))
        self.assertIn("File (document)", filetype_text("document"))
        self.assertIn("Media (video or audio)", filetype_text("media"))

    def test_meta_text_shows_tags_or_empty_state(self):
        empty = meta_text({})
        self.assertIn("You have no metadata tags set.", empty)
        self.assertIn("/meta", empty)
        filled = meta_text({"title": "Show", "artist": "<Sparta>"})
        self.assertIn("title: Show", filled)
        self.assertIn("artist: &lt;Sparta&gt;", filled)
        self.assertNotIn("no metadata tags", filled)

    def test_sequence_and_donate_and_missing_link(self):
        self.assertIn("{episode:02}", sequence_text())
        self.assertIn("DONATE", donate_text(MenuSettings(maintainer="@Me")))
        self.assertIn("@Me", donate_text(MenuSettings(maintainer="@Me")))
        missing = link_missing_text("UPDATES", MenuSettings(maintainer="@Me"))
        self.assertIn("UPDATES", missing)
        self.assertIn("No link is set", missing)
        self.assertIn("@Me", missing)


@unittest.skipUnless(pyrogram, "pyrogram is not installed")
class MenuKeyboardTests(unittest.TestCase):
    def test_home_keyboard_buttons(self):
        from rename_bot.menu import home_keyboard

        menu = MenuSettings(
            updates_url="@my_channel",
            support_url="https://t.me/support",
            about_url="https://t.me/about",
            developer_url="",
        )
        rows = home_keyboard(menu).inline_keyboard
        flat = [button for row in rows for button in row]
        labels = [button.text for button in flat]
        self.assertEqual(
            labels,
            ["User Settings", "Updates", "Support", "About", "Developer"],
        )
        by_label = {button.text: button for button in flat}
        self.assertEqual(by_label["User Settings"].callback_data, "menu:settings")
        self.assertEqual(by_label["Updates"].url, "https://t.me/my_channel")
        self.assertEqual(by_label["Support"].url, "https://t.me/support")
        self.assertEqual(by_label["About"].url, "https://t.me/about")
        self.assertEqual(by_label["Developer"].callback_data, "menu:developer")

    def test_settings_keyboard_buttons(self):
        from rename_bot.menu import settings_keyboard

        menu = MenuSettings(
            donate_url="https://t.me/donate",
            sequence_url="@SequenceProBot",
        )
        rows = settings_keyboard(menu).inline_keyboard
        flat = [button for row in rows for button in row]
        labels = [button.text for button in flat]
        self.assertEqual(
            labels,
            [
                "Auto Rename Format",
                "Thumbnail",
                "Caption",
                "File Type",
                "Metadata",
                "Donate",
                "Sequence",
                "Home",
            ],
        )
        by_label = {button.text: button for button in flat}
        self.assertEqual(by_label["Auto Rename Format"].callback_data, "menu:format")
        self.assertEqual(by_label["Thumbnail"].callback_data, "menu:thumb")
        self.assertEqual(by_label["Caption"].callback_data, "menu:caption")
        self.assertEqual(by_label["File Type"].callback_data, "menu:filetype")
        self.assertEqual(by_label["Metadata"].callback_data, "menu:meta")
        self.assertEqual(by_label["Donate"].url, "https://t.me/donate")
        self.assertEqual(by_label["Sequence"].url, "https://t.me/SequenceProBot")
        self.assertEqual(by_label["Home"].callback_data, "menu:home")

    def test_empty_links_use_callbacks(self):
        from rename_bot.menu import settings_keyboard

        rows = settings_keyboard(MenuSettings()).inline_keyboard
        by_label = {button.text: button for row in rows for button in row}
        self.assertEqual(by_label["Donate"].callback_data, "menu:donate")
        self.assertEqual(by_label["Sequence"].callback_data, "menu:sequence")


if __name__ == "__main__":
    unittest.main()
