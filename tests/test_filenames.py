import unittest

from rename_bot.filenames import InvalidFileName, prepare_file_name, temp_extension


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


if __name__ == "__main__":
    unittest.main()
