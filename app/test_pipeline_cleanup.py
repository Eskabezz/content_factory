# test_pipeline_cleanup.py — очистка исходного скачанного видео после успешной нарезки (диск не забивается).
import os, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pipeline


class CleanupSourceTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self._patch = mock.patch.object(pipeline, "INPUT_DIR", self.d)
        self._patch.start()
        # исходник + два варианта субтитров (как качает yt-dlp) + посторонний файл
        for name in ("video_ABC.mp4", "video_ABC.ru.srt", "video_ABC.ru-orig.srt", "video_OTHER.mp4"):
            with open(os.path.join(self.d, name), "wb") as f:
                f.write(b"x")

    def tearDown(self):
        self._patch.stop()
        for n in os.listdir(self.d):
            os.remove(os.path.join(self.d, n))
        os.rmdir(self.d)

    def test_removes_only_matching_stem(self):
        removed = pipeline._cleanup_source("ABC")
        self.assertEqual(removed, 3)
        self.assertFalse(os.path.exists(os.path.join(self.d, "video_ABC.mp4")))
        self.assertFalse(os.path.exists(os.path.join(self.d, "video_ABC.ru.srt")))
        self.assertFalse(os.path.exists(os.path.join(self.d, "video_ABC.ru-orig.srt")))
        # чужой файл не тронут
        self.assertTrue(os.path.exists(os.path.join(self.d, "video_OTHER.mp4")))

    def test_no_files_returns_zero(self):
        self.assertEqual(pipeline._cleanup_source("NOPE"), 0)


if __name__ == "__main__":
    unittest.main()
