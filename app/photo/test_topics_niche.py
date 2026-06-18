import os, sys, json, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cfg
from photo import topics


class TestTopicsNiche(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._orig = cfg.data_dir
        cfg.data_dir = lambda: self.tmp

    def tearDown(self):
        cfg.data_dir = self._orig

    def test_uses_niche_prompt_from_json(self):
        json.dump([{"id": "memes", "prompt": "12 мемных тем про котов", "active": True}],
                  open(os.path.join(self.tmp, "niches.json"), "w", encoding="utf-8"))
        p = topics._prompt("memes", "ru", recent=[])
        self.assertIn("12 мемных тем про котов", p)

    def test_falls_back_to_builtin_recipes(self):
        p = topics._prompt("recipes", "ru", recent=[])
        self.assertIn("блюд", p)

    def test_includes_avoid_list(self):
        json.dump([{"id": "memes", "prompt": "темы", "active": True}],
                  open(os.path.join(self.tmp, "niches.json"), "w", encoding="utf-8"))
        p = topics._prompt("memes", "ru", recent=["котики"])
        self.assertIn("котики", p)


if __name__ == "__main__":
    unittest.main()
