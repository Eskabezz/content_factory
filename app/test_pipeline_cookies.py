# test_pipeline_cookies.py — поддержка cookies для yt-dlp (YouTube блокирует IP дата-центра без авторизации).
import os, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pipeline


class CookieArgsTest(unittest.TestCase):
    def test_no_cookies_when_unset(self):
        with mock.patch.object(pipeline.cfg, "get", return_value=""):
            self.assertEqual(pipeline._ytdlp_cookie_args(), [])

    def test_no_cookies_when_path_missing(self):
        with mock.patch.object(pipeline.cfg, "get", return_value="/nope/cookies.txt"):
            self.assertEqual(pipeline._ytdlp_cookie_args(), [])

    def test_cookies_when_file_exists(self):
        with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as f:
            p = f.name
        try:
            with mock.patch.object(pipeline.cfg, "get", return_value=p):
                self.assertEqual(pipeline._ytdlp_cookie_args(), ["--cookies", p])
        finally:
            os.remove(p)

    def test_cfg_get_raises_is_safe(self):
        with mock.patch.object(pipeline.cfg, "get", side_effect=RuntimeError("boom")):
            self.assertEqual(pipeline._ytdlp_cookie_args(), [])

    def test_ytdlp_base_has_python_and_module(self):
        with mock.patch.object(pipeline.cfg, "get", return_value=""):
            cmd = pipeline._ytdlp("--version")
        self.assertEqual(cmd[:3], [pipeline.PY, "-m", "yt_dlp"])
        self.assertEqual(cmd[-1], "--version")

    def test_ytdlp_injects_cookies_after_module(self):
        with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as f:
            p = f.name
        try:
            with mock.patch.object(pipeline.cfg, "get", return_value=p):
                cmd = pipeline._ytdlp("--print", "%(id)s")
            self.assertIn("--cookies", cmd)
            self.assertEqual(cmd[cmd.index("--cookies") + 1], p)
            # cookies идут до собственно аргументов команды
            self.assertLess(cmd.index("--cookies"), cmd.index("--print"))
        finally:
            os.remove(p)


if __name__ == "__main__":
    unittest.main()
