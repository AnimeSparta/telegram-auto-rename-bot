import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rename_bot.metadata import (
    InvalidMetadata,
    MetadataStore,
    apply_metadata,
    expand_metadata,
    find_ffmpeg,
    parse_metadata_text,
    supports_metadata,
)


class ParseMetadataTests(unittest.TestCase):
    def test_parses_pipe_and_newline_pairs(self):
        tags = parse_metadata_text(
            "title=My Show | artist=Sparta\ncomment=Hello"
        )
        self.assertEqual(
            tags, {"title": "My Show", "artist": "Sparta", "comment": "Hello"}
        )

    def test_keys_are_case_insensitive_and_values_cleaned(self):
        tags = parse_metadata_text("  TITLE =  My   Show  ")
        self.assertEqual(tags, {"title": "My Show"})

    def test_equals_sign_inside_value_is_kept(self):
        tags = parse_metadata_text("comment=a=b")
        self.assertEqual(tags, {"comment": "a=b"})

    def test_empty_value_means_remove(self):
        tags = parse_metadata_text("artist=")
        self.assertEqual(tags, {"artist": ""})

    def test_unknown_key_is_rejected(self):
        with self.assertRaises(InvalidMetadata) as ctx:
            parse_metadata_text("color=blue")
        self.assertIn("color", str(ctx.exception))

    def test_missing_equals_is_rejected(self):
        with self.assertRaises(InvalidMetadata):
            parse_metadata_text("title My Show")

    def test_empty_text_is_rejected(self):
        with self.assertRaises(InvalidMetadata):
            parse_metadata_text("   ")

    def test_long_value_is_rejected(self):
        with self.assertRaises(InvalidMetadata):
            parse_metadata_text("title=" + "x" * 201)


class ExpandMetadataTests(unittest.TestCase):
    def test_placeholders_use_new_name(self):
        tags = expand_metadata(
            {"title": "{name} - Ep 1", "comment": "{filename}"},
            "My Show S01E01.mkv",
        )
        self.assertEqual(tags["title"], "My Show S01E01 - Ep 1")
        self.assertEqual(tags["comment"], "My Show S01E01.mkv")

    def test_unknown_or_empty_tags_are_dropped(self):
        tags = expand_metadata({"title": "T", "bad": "x", "artist": ""}, "a.mkv")
        self.assertEqual(tags, {"title": "T"})


class SupportsMetadataTests(unittest.TestCase):
    def test_media_files_are_supported(self):
        for name in ("a.mkv", "b.MP4", "c.mp3", "d.m4a", "e.flac"):
            self.assertTrue(supports_metadata(name), name)

    def test_other_files_are_not_supported(self):
        for name in ("a.pdf", "b.zip", "c.srt", "noext"):
            self.assertFalse(supports_metadata(name), name)


class MetadataStoreTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.path = Path(self._temp.name) / "metadata.json"
        self.store = MetadataStore(self.path)

    def test_no_tags_by_default(self):
        self.assertFalse(self.store.has(1))
        self.assertEqual(self.store.tags_for(1), {})

    def test_update_adds_changes_and_removes_empty(self):
        saved = self.store.update(1, {"title": "Show", "artist": "Sparta"})
        self.assertEqual(saved, {"title": "Show", "artist": "Sparta"})
        saved = self.store.update(1, {"artist": "", "album": "S1"})
        self.assertEqual(saved, {"title": "Show", "album": "S1"})
        self.assertTrue(self.store.has(1))
        self.assertEqual(self.store.tags_for(2), {})

    def test_clearing_last_tag_removes_user(self):
        self.store.update(1, {"title": "Show"})
        self.store.update(1, {"title": ""})
        self.assertFalse(self.store.has(1))
        self.assertFalse(self.store.clear(1))

    def test_clear_removes_all_tags(self):
        self.store.update(1, {"title": "Show"})
        self.assertTrue(self.store.clear(1))
        self.assertFalse(self.store.has(1))

    def test_tags_are_saved_and_loaded(self):
        self.store.update(5, {"title": "Show", "artist": "Sparta"})
        loaded = MetadataStore(self.path)
        self.assertEqual(loaded.tags_for(5), {"title": "Show", "artist": "Sparta"})
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(saved, {"5": {"title": "Show", "artist": "Sparta"}})

    def test_bad_file_is_ignored(self):
        self.path.write_text("not json", encoding="utf-8")
        self.assertEqual(MetadataStore(self.path).tags_for(1), {})

        self.path.write_text(
            json.dumps(
                {
                    "1": {"title": "ok", "bad": "x"},
                    "x": {},
                    "-2": {"title": "no"},
                }
            ),
            encoding="utf-8",
        )
        loaded = MetadataStore(self.path)
        self.assertEqual(loaded.tags_for(1), {"title": "ok"})
        self.assertFalse(loaded.has(2))

    def test_no_path_keeps_tags_in_memory(self):
        store = MetadataStore(None)
        store.update(1, {"title": "Show"})
        self.assertEqual(store.tags_for(1), {"title": "Show"})


class ApplyMetadataTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)

    def _file(self, name: str = "movie.mkv", data: bytes = b"old") -> str:
        path = os.path.join(self._temp.name, name)
        Path(path).write_bytes(data)
        return path

    def test_unsupported_file_is_skipped(self):
        path = self._file("notes.pdf")
        self.assertFalse(apply_metadata(path, {"title": "T"}, ffmpeg="ffmpeg"))

    def test_empty_tags_do_nothing(self):
        path = self._file()
        self.assertFalse(apply_metadata(path, {}, ffmpeg="ffmpeg"))
        self.assertFalse(apply_metadata(path, {"title": ""}, ffmpeg="ffmpeg"))

    def test_missing_ffmpeg_keeps_file(self):
        path = self._file()
        with mock.patch("rename_bot.metadata.find_ffmpeg", return_value=None):
            self.assertFalse(apply_metadata(path, {"title": "T"}))
        self.assertEqual(Path(path).read_bytes(), b"old")

    def test_ffmpeg_command_and_replace(self):
        path = self._file()

        def fake_run(cmd, **kwargs):
            Path(cmd[-1]).write_bytes(b"new")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with mock.patch(
            "rename_bot.metadata.subprocess.run", side_effect=fake_run
        ) as run:
            self.assertTrue(
                apply_metadata(
                    path, {"title": "My Show", "artist": "Sparta"}, ffmpeg="ffmpeg"
                )
            )
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[0], "ffmpeg")
        self.assertIn("-c", cmd)
        self.assertIn("-metadata", cmd)
        self.assertIn("title=My Show", cmd)
        self.assertIn("artist=Sparta", cmd)
        self.assertNotIn("-movflags", cmd)
        self.assertEqual(Path(path).read_bytes(), b"new")
        self.assertFalse(os.path.exists(os.path.join(self._temp.name, "movie.meta.mkv")))

    def test_mp4_uses_metadata_tags_flag(self):
        path = self._file("clip.mp4")

        def fake_run(cmd, **kwargs):
            Path(cmd[-1]).write_bytes(b"new")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with mock.patch(
            "rename_bot.metadata.subprocess.run", side_effect=fake_run
        ) as run:
            self.assertTrue(apply_metadata(path, {"title": "T"}, ffmpeg="ffmpeg"))
        cmd = run.call_args.args[0]
        self.assertIn("use_metadata_tags", cmd)

    def test_failed_ffmpeg_keeps_original(self):
        path = self._file()

        def fake_run(cmd, **kwargs):
            Path(cmd[-1]).write_bytes(b"partial")
            return subprocess.CompletedProcess(cmd, 1, "", "bad file")

        with mock.patch(
            "rename_bot.metadata.subprocess.run", side_effect=fake_run
        ) as run:
            self.assertFalse(apply_metadata(path, {"title": "T"}, ffmpeg="ffmpeg"))
        self.assertEqual(run.call_count, 2)
        self.assertEqual(Path(path).read_bytes(), b"old")
        self.assertFalse(os.path.exists(os.path.join(self._temp.name, "movie.meta.mkv")))


class FindFfmpegTests(unittest.TestCase):
    def test_env_override_wins(self):
        with mock.patch.dict(os.environ, {"FFMPEG_BINARY": "/x/ffmpeg"}), mock.patch(
            "rename_bot.metadata.os.path.isfile", return_value=True
        ):
            self.assertEqual(find_ffmpeg(), "/x/ffmpeg")


@unittest.skipUnless(find_ffmpeg(), "ffmpeg is not available")
class RealFfmpegMetadataTests(unittest.TestCase):
    def test_tags_are_written_for_a_real_media_file(self):
        ffmpeg = find_ffmpeg()
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, "sample.mp4")
            made = subprocess.run(
                [
                    ffmpeg,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=440:duration=1",
                    "-c:a",
                    "aac",
                    path,
                ],
                capture_output=True,
                text=True,
            )
            if made.returncode != 0:
                self.skipTest("ffmpeg cannot make a test file here")
            self.assertTrue(
                apply_metadata(
                    path, {"title": "My Show", "artist": "Sparta"}, ffmpeg=ffmpeg
                )
            )
            show = subprocess.run(
                [ffmpeg, "-hide_banner", "-i", path, "-f", "ffmetadata", "-"],
                capture_output=True,
                text=True,
            )
            self.assertIn("title=My Show", show.stdout)
            self.assertIn("artist=Sparta", show.stdout)


if __name__ == "__main__":
    unittest.main()
