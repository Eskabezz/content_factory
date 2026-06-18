import os, sys, json, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from photo import store


class TestPostImages(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def _mk(self, name):
        p = os.path.join(self.tmp, name)
        open(p, "wb").write(b"x")
        return p

    def test_single_image_path(self):
        p = self._mk("a.png")
        self.assertEqual(store.post_images({"image_path": p, "meta": "{}"}), [p])

    def test_album_from_meta_images(self):
        a, b = self._mk("a.jpg"), self._mk("b.jpg")
        post = {"image_path": a, "meta": json.dumps({"images": [a, b]})}
        self.assertEqual(store.post_images(post), [a, b])

    def test_skips_missing_files(self):
        a = self._mk("a.jpg")
        post = {"image_path": a, "meta": json.dumps({"images": [a, "/nope/x.jpg"]})}
        self.assertEqual(store.post_images(post), [a])

    def test_empty_when_nothing(self):
        self.assertEqual(store.post_images({"meta": "{}"}), [])


if __name__ == "__main__":
    unittest.main()
