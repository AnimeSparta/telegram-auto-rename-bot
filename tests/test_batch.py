import unittest

from rename_bot.batch import (
    InvalidFormat,
    build_batch_names,
    extract_episode,
    validate_format,
)


class ExtractEpisodeTests(unittest.TestCase):
    def test_reads_common_episode_patterns(self):
        cases = {
            "[SubsPlease] Show - 12 (1080p) [ABCD1234].mkv": 12,
            "Show.S01E03.1080p.mkv": 3,
            "Show 1x04.mkv": 4,
            "Episode 07.mp4": 7,
            "Show EP04.mp4": 4,
            "Show - E05.mkv": 5,
            "Show 第6集.mkv": 6,
            "Show [08] [1080p].mkv": 8,
            "Show - 09 [720p].mkv": 9,
            "Show 00.mkv": 0,
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(extract_episode(name), expected)

    def test_returns_none_when_no_episode_is_found(self):
        for name in (
            "Show 1080p.mkv",
            "Show [720p].mkv",
            "Show 2024.mkv",
            "Show.2024.1080p.WEB-DL.x264.mkv",
            "README",
        ):
            with self.subTest(name=name):
                self.assertIsNone(extract_episode(name))


class ValidateFormatTests(unittest.TestCase):
    def test_accepts_episode_placeholders(self):
        for fmt in (
            "My Show S01E{episode:02}",
            "My Show - {ep:03}",
            "Show {episode:02d}",
            "Show {{Literal}} {episode}",
        ):
            with self.subTest(fmt=fmt):
                self.assertEqual(validate_format(fmt), fmt)

    def test_rejects_bad_formats(self):
        for fmt in (
            "",
            "   ",
            "My Show S01E01",
            "My Show {title}",
            "My Show {episode.__class__}",
            "My Show {episode!r}",
            "My Show {episode:zz}",
            "My Show {episode",
            "My Show {episode:02}/part",
            "My Show {episode:02}\\part",
            "x" * 201,
        ):
            with self.subTest(fmt=fmt):
                with self.assertRaises(InvalidFormat):
                    validate_format(fmt)


class BuildBatchNamesTests(unittest.TestCase):
    def test_uses_episode_numbers_from_file_names(self):
        originals = ["Show - 02.mkv", "Show - 01.mkv", "Show - 03.mkv"]
        self.assertEqual(
            build_batch_names("My Show S01E{episode:02}", originals),
            ["My Show S01E02.mkv", "My Show S01E01.mkv", "My Show S01E03.mkv"],
        )

    def test_keeps_each_old_extension_when_format_has_none(self):
        originals = ["Show - 01.mkv", "Show - 02.mp4"]
        self.assertEqual(
            build_batch_names("My Show - {ep:02}", originals),
            ["My Show - 01.mkv", "My Show - 02.mp4"],
        )

    def test_dot_style_format_still_gets_old_extension(self):
        self.assertEqual(
            build_batch_names("My.Show.S01E{episode:02}", ["Show - 01.mkv"]),
            ["My.Show.S01E01.mkv"],
        )
        self.assertEqual(
            build_batch_names("My.Show.S01E{episode:02}.1080p", ["Show - 01.mp4"]),
            ["My.Show.S01E01.1080p.mp4"],
        )

    def test_uses_given_extension(self):
        self.assertEqual(
            build_batch_names("My Show S01E{episode:02}.mkv", ["Show - 01.mp4"]),
            ["My Show S01E01.mkv"],
        )

    def test_uses_position_when_episode_is_missing(self):
        originals = ["alpha.mkv", "Show - 05.mkv", "beta.mkv"]
        self.assertEqual(
            build_batch_names("Show E{episode:02}", originals),
            ["Show E01.mkv", "Show E05.mkv", "Show E03.mkv"],
        )

    def test_adds_number_for_duplicate_names(self):
        originals = ["Show - 01.mkv", "Show - 01.mp4", "Show - 01.mkv"]
        self.assertEqual(
            build_batch_names("Show E{episode:02}", originals),
            ["Show E01.mkv", "Show E01 (2).mp4", "Show E01 (3).mkv"],
        )

    def test_rejects_too_long_generated_name(self):
        with self.assertRaises(InvalidFormat):
            build_batch_names("{episode:0255}", ["Show - 01.mkv"])

    def test_rejects_empty_file_list(self):
        with self.assertRaises(InvalidFormat):
            build_batch_names("Show E{episode:02}", [])


if __name__ == "__main__":
    unittest.main()
