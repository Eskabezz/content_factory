# test_caption.py — описание к видео-клипу через Claude по подписке.
import os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from video import caption


class CaptionTest(unittest.TestCase):
    def test_uses_claude_and_returns_text(self):
        with mock.patch.object(caption.brain, "_run_claude_code", return_value="Заголовок\nОписание #тег"):
            out = caption.make_caption("привет это тестовый момент")
        self.assertIn("Заголовок", out)

    def test_fallback_on_error(self):
        with mock.patch.object(caption.brain, "_run_claude_code", side_effect=RuntimeError("x")):
            out = caption.make_caption("текст момента про заброшку и привидений")
        self.assertTrue(out)                 # не пусто — фоллбэк
        self.assertLessEqual(len(out), 1024)

    def test_fallback_on_empty(self):
        with mock.patch.object(caption.brain, "_run_claude_code", return_value="   "):
            out = caption.make_caption("какой-то текст")
        self.assertTrue(out)

    def test_truncates_to_1024(self):
        with mock.patch.object(caption.brain, "_run_claude_code", return_value="A" * 5000):
            out = caption.make_caption("t")
        self.assertLessEqual(len(out), 1024)


if __name__ == "__main__":
    unittest.main()
