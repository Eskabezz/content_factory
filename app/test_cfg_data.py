# Тесты read-хелперов cfg для channels.json / niches.json.
import os, sys, json, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cfg


class TestCfgData(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._orig = cfg.data_dir
        cfg.data_dir = lambda: self.tmp  # подменяем каталог данных

    def tearDown(self):
        cfg.data_dir = self._orig

    def test_load_channels_none_when_absent(self):
        self.assertIsNone(cfg.load_channels())

    def test_load_channels_reads_file(self):
        path = os.path.join(self.tmp, "channels.json")
        json.dump([{"name": "a", "niche": "x"}], open(path, "w", encoding="utf-8"))
        self.assertEqual(cfg.load_channels(), [{"name": "a", "niche": "x"}])

    def test_load_channels_none_when_corrupt(self):
        open(os.path.join(self.tmp, "channels.json"), "w").write("{ broken")
        self.assertIsNone(cfg.load_channels())

    def test_load_niches_reads_file(self):
        path = os.path.join(self.tmp, "niches.json")
        json.dump([{"id": "recipes", "prompt": "p"}], open(path, "w", encoding="utf-8"))
        self.assertEqual(cfg.load_niches(), [{"id": "recipes", "prompt": "p"}])

    def test_load_niches_none_when_absent(self):
        self.assertIsNone(cfg.load_niches())


if __name__ == "__main__":
    unittest.main()
