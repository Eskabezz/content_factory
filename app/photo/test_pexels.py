import os, sys, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from photo import pexels


class TestPexels(unittest.TestCase):
    def test_search_no_key(self):
        with mock.patch.object(pexels, "_key", return_value=""):
            self.assertEqual(pexels.search("Santorini"), [])

    def test_search_parses_urls_prefers_large2x(self):
        fake = {"photos": [{"src": {"large": "u1"}},
                           {"src": {"large2x": "u2", "large": "x"}},
                           {"src": {"original": "u3"}}]}
        with mock.patch.object(pexels, "_key", return_value="k"), \
             mock.patch.object(pexels, "_get_json", return_value=fake):
            self.assertEqual(pexels.search("Santorini", n=3), ["u1", "u2", "u3"])

    def test_search_swallows_errors(self):
        with mock.patch.object(pexels, "_key", return_value="k"), \
             mock.patch.object(pexels, "_get_json", side_effect=RuntimeError("403")):
            self.assertEqual(pexels.search("x"), [])

    def test_fetch_photos_downloads_to_media(self):
        tmp = tempfile.mkdtemp()
        downloaded = []

        def fake_dl(url, dst, timeout=60):
            open(dst, "wb").write(b"img")
            downloaded.append(dst)
            return dst

        with mock.patch.object(pexels.store, "MEDIA_DIR", tmp), \
             mock.patch.object(pexels, "search", return_value=["http://a", "http://b", "http://c"]), \
             mock.patch.object(pexels, "_download", side_effect=fake_dl):
            paths = pexels.fetch_photos("Santorini", "abc123", n=3)
        self.assertEqual(len(paths), 3)
        self.assertTrue(all(os.path.exists(p) for p in paths))
        self.assertTrue(paths[0].endswith("abc123_travel_0.jpg"))

    def test_fetch_photos_partial_on_download_error(self):
        tmp = tempfile.mkdtemp()

        def flaky(url, dst, timeout=60):
            if url.endswith("b"):
                raise OSError("boom")
            open(dst, "wb").write(b"img")
            return dst

        with mock.patch.object(pexels.store, "MEDIA_DIR", tmp), \
             mock.patch.object(pexels, "search", return_value=["http://a", "http://b"]), \
             mock.patch.object(pexels, "_download", side_effect=flaky):
            paths = pexels.fetch_photos("X", "cid", n=2)
        self.assertEqual(len(paths), 1)


if __name__ == "__main__":
    unittest.main()
