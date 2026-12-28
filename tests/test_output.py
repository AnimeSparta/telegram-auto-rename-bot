import json
import tempfile
import unittest
from pathlib import Path

from rename_bot.output import (
    DEFAULT_MODE,
    MODE_AUTO,
    MODE_DOCUMENT,
    MODE_MEDIA,
    OutputModeStore,
    normalize_mode,
    resolve_kind,
)


class NormalizeModeTests(unittest.TestCase):
    def test_valid_modes_and_aliases(self):
        self.assertEqual(normalize_mode("auto"), MODE_AUTO)
        self.assertEqual(normalize_mode("file"), MODE_DOCUMENT)
        self.assertEqual(normalize_mode("document"), MODE_DOCUMENT)
        self.assertEqual(normalize_mode("media"), MODE_MEDIA)
        self.assertEqual(normalize_mode(" Media "), MODE_MEDIA)
        self.assertEqual(normalize_mode("video"), MODE_MEDIA)
        self.assertIsNone(normalize_mode("picture"))
        self.assertIsNone(normalize_mode(""))


class ResolveKindTests(unittest.TestCase):
    def test_auto_keeps_the_original_kind(self):
        for kind in ("video", "document", "audio", "animation"):
            self.assertEqual(resolve_kind(MODE_AUTO, kind, "a.mkv"), kind)

    def test_file_mode_sends_everything_as_document(self):
        self.assertEqual(resolve_kind(MODE_DOCUMENT, "video", "a.mkv"), "document")
        self.assertEqual(resolve_kind(MODE_DOCUMENT, "audio", "a.mp3"), "document")
        self.assertEqual(resolve_kind(MODE_DOCUMENT, "document", "a.mkv"), "document")
        self.assertEqual(
            resolve_kind(MODE_DOCUMENT, "animation", "a.mp4"), "document"
        )

    def test_media_mode_changes_video_document_to_video(self):
        self.assertEqual(resolve_kind(MODE_MEDIA, "document", "Show.mkv"), "video")
        self.assertEqual(resolve_kind(MODE_MEDIA, "document", "Show.MP4"), "video")

    def test_media_mode_changes_audio_document_to_audio(self):
        self.assertEqual(resolve_kind(MODE_MEDIA, "document", "Song.mp3"), "audio")
        self.assertEqual(resolve_kind(MODE_MEDIA, "document", "Song.flac"), "audio")

    def test_media_mode_keeps_other_documents_and_media(self):
        self.assertEqual(resolve_kind(MODE_MEDIA, "document", "Book.pdf"), "document")
        self.assertEqual(resolve_kind(MODE_MEDIA, "video", "Show.mkv"), "video")
        self.assertEqual(resolve_kind(MODE_MEDIA, "audio", "Song.mp3"), "audio")
        self.assertEqual(resolve_kind(MODE_MEDIA, "animation", "a.mp4"), "animation")


class OutputModeStoreTests(unittest.TestCase):
    def test_default_mode_is_auto(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = OutputModeStore(Path(temp_dir) / "modes.json")
            self.assertEqual(store.mode_for(1), DEFAULT_MODE)

    def test_set_and_reload(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "modes.json"
            store = OutputModeStore(path)
            self.assertEqual(store.set(1, "file"), MODE_DOCUMENT)
            self.assertEqual(store.set(2, "media"), MODE_MEDIA)
            self.assertEqual(store.mode_for(1), MODE_DOCUMENT)
            self.assertEqual(store.mode_for(2), MODE_MEDIA)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data, {"1": "document", "2": "media"})

            again = OutputModeStore(path)
            self.assertEqual(again.mode_for(1), MODE_DOCUMENT)
            self.assertEqual(again.mode_for(2), MODE_MEDIA)

    def test_set_back_to_auto_removes_the_entry(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "modes.json"
            store = OutputModeStore(path)
            store.set(1, "document")
            store.set(1, "auto")
            self.assertEqual(store.mode_for(1), MODE_AUTO)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {})

    def test_unknown_mode_falls_back_to_auto(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = OutputModeStore(Path(temp_dir) / "modes.json")
            self.assertEqual(store.set(1, "picture"), MODE_AUTO)
            self.assertEqual(store.mode_for(1), MODE_AUTO)

    def test_bad_file_is_ignored(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "modes.json"
            path.write_text("not json", encoding="utf-8")
            store = OutputModeStore(path)
            self.assertEqual(store.mode_for(1), MODE_AUTO)

    def test_no_path_keeps_modes_in_memory(self):
        store = OutputModeStore(None)
        self.assertEqual(store.set(3, "media"), MODE_MEDIA)
        self.assertEqual(store.mode_for(3), MODE_MEDIA)


if __name__ == "__main__":
    unittest.main()
