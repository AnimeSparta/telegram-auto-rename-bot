import unittest

from rename_bot.filenames import (
    InvalidFileName,
    caption_for_rename,
    prepare_file_name,
    temp_extension,
)


class PrepareFileNameTests(unittest.TestCase):
    def test_keeps_original_extension_when_missing(self):
        self.assertEqual(prepare_file_name("My Movie", "old.mkv"), "My Movie.mkv")

    def test_uses_new_extension_when_given(self):
        self.assertEqual(prepare_file_name("clip.mp4", "old.mkv"), "clip.mp4")

    def test_removes_folder_from_path(self):
        self.assertEqual(prepare_file_name("folder/sub/my file.txt", "old.bin"), "my file.txt")
        self.assertEqual(prepare_file_name(r"C:\Users\me\clip.mp4", "old.mkv"), "clip.mp4")

    def test_removes_control_characters_and_extra_spaces(self):
        self.assertEqual(prepare_file_name("  bad\x00na\x1fme  ", "old.txt"), "badname.txt")
        self.assertEqual(prepare_file_name("My   new\tname", "old.txt"), "My new name.txt")

    def test_removes_trailing_dots_and_spaces(self):
        self.assertEqual(prepare_file_name("name...   ", "old.txt"), "name.txt")

    def test_preserves_unicode(self):
        self.assertEqual(prepare_file_name("Фільм 电影", "old.mkv"), "Фільм 电影.mkv")

    def test_rejects_empty_or_invalid_names(self):
        for value in ("", "   ", ".", "..", "folder/"):
            with self.subTest(value=value):
                with self.assertRaises(InvalidFileName):
                    prepare_file_name(value, "old.mkv")

    def test_rejects_long_names(self):
        with self.assertRaises(InvalidFileName):
            prepare_file_name("a" * 256, "old.txt")
        with self.assertRaises(InvalidFileName):
            prepare_file_name("😀" * 100, "old.txt")

    def test_allows_name_at_limit(self):
        self.assertEqual(prepare_file_name("a" * 255, "README"), "a" * 255)


class TempExtensionTests(unittest.TestCase):
    def test_returns_safe_extension(self):
        self.assertEqual(temp_extension("Movie.MKV"), ".MKV")
        self.assertEqual(temp_extension("archive.tar.gz"), ".gz")

    def test_returns_empty_for_missing_or_unsafe_extension(self):
        self.assertEqual(temp_extension("README"), "")
        self.assertEqual(temp_extension(".env"), "")
        self.assertEqual(temp_extension("file.c++"), "")
        self.assertEqual(temp_extension("file.verylongextension"), "")


class CaptionForRenameTests(unittest.TestCase):
    def test_replaces_old_name_in_caption(self):
        caption = "[S01 Ep-164] Gintama [720p] [Dual] @Sparta_Anime"
        old = "[S01 Ep-164] Gintama [720p] [Dual] @Sparta_Anime.mkv"
        new = "[S01 Ep-164] testa [720p] [Dual] @Sparta_Anime.mkv"
        updated, changed = caption_for_rename(caption, old, new)
        self.assertTrue(changed)
        self.assertEqual(
            updated, "[S01 Ep-164] testa [720p] [Dual] @Sparta_Anime"
        )

    def test_replaces_old_name_inside_longer_caption(self):
        updated, changed = caption_for_rename(
            "Episode: old show 1 - 720p", "old show 1.mkv", "New Show S01E01.mkv"
        )
        self.assertTrue(changed)
        self.assertEqual(updated, "Episode: New Show S01E01 - 720p")

    def test_ignores_case_and_special_characters(self):
        updated, changed = caption_for_rename(
            "file [720p] (1).mkv ready", "FILE [720p] (1).mkv", "new.mp4"
        )
        self.assertTrue(changed)
        self.assertEqual(updated, "new.mp4 ready")

    def test_uses_new_name_when_caption_has_no_old_name(self):
        caption = "My holiday video"
        self.assertEqual(
            caption_for_rename(caption, "old.mkv", "new.mkv"), ("new", True)
        )

    def test_changes_pdf_caption_to_new_name(self):
        caption = "[110.00] [MW] The Chaotic God of Extraordinary Strength [@Manhwa_Weebs]"
        old = "[Ch-110] MMM @ManhwaSparta.pdf"
        new = "[S01 Ep-110] Gintama [720p] [Dual] @Sparta_Anime.mkv"
        self.assertEqual(
            caption_for_rename(caption, old, new),
            ("[S01 Ep-110] Gintama [720p] [Dual] @Sparta_Anime", True),
        )

    def test_keeps_empty_caption(self):
        self.assertEqual(caption_for_rename(None, "old.mkv", "new.mkv"), ("", False))
        self.assertEqual(caption_for_rename("", "old.mkv", "new.mkv"), ("", False))

    def test_no_change_when_names_match(self):
        caption = "Show - 01"
        self.assertEqual(
            caption_for_rename(caption, "Show - 01.mkv", "Show - 01.mp4"),
            (caption, False),
        )


if __name__ == "__main__":
    unittest.main()
