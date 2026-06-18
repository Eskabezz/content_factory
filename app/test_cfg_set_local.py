import os, sys, json, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cfg


class TestSetLocal(unittest.TestCase):
    def test_set_local_writes_and_merges(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "config.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"keep": "yes"}, f)
        with mock.patch.object(cfg, "LOCAL_CONFIG", path):
            cfg.set_local(pinterest_token="NEW")
            data = json.load(open(path, encoding="utf-8"))
        self.assertEqual(data["pinterest_token"], "NEW")
        self.assertEqual(data["keep"], "yes")   # существующие ключи сохранены
