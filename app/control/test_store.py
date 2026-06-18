# Тесты стора каналов/ниш: валидация, атомарная запись, импорт из config.json.
import os, sys, json, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cfg
from control import store


class TestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._orig = cfg.data_dir
        cfg.data_dir = lambda: self.tmp

    def tearDown(self):
        cfg.data_dir = self._orig

    def test_save_and_load_channels_roundtrip(self):
        store.save_channels([{"name": "recipes_ru", "niche": "recipes"}])
        loaded = cfg.load_channels()
        self.assertEqual(loaded[0]["name"], "recipes_ru")
        self.assertEqual(loaded[0]["niche"], "recipes")

    def test_validate_channel_requires_name_and_niche(self):
        with self.assertRaises(ValueError):
            store.validate_channel({"niche": "recipes"})
        with self.assertRaises(ValueError):
            store.validate_channel({"name": "x"})

    def test_validate_channel_fills_defaults(self):
        ch = store.validate_channel({"name": "x", "niche": "recipes"})
        self.assertTrue(ch["enabled"])
        self.assertEqual(ch["mode"], "auto")
        self.assertEqual(ch["locale"], "ru")
        self.assertEqual(ch["posts_per_day"], 5)

    def test_platforms_inferred_from_targets(self):
        ch = store.validate_channel({"name": "x", "niche": "recipes",
                                     "target_tg": "@x", "vk_group_id": "123"})
        self.assertEqual(ch["platforms"], ["tg", "vk"])

    def test_platforms_vk_only_when_no_tg(self):
        ch = store.validate_channel({"name": "x", "niche": "travel", "vk_group_id": "123"})
        self.assertEqual(ch["platforms"], ["vk"])

    def test_platforms_explicit_preserved(self):
        ch = store.validate_channel({"name": "x", "niche": "recipes",
                                     "target_tg": "@x", "vk_group_id": "1",
                                     "platforms": ["tg"]})
        self.assertEqual(ch["platforms"], ["tg"])

    def test_upsert_channel_replaces_by_name(self):
        store.save_channels([{"name": "a", "niche": "x", "posts_per_day": 1}])
        store.upsert_channel({"name": "a", "niche": "x", "posts_per_day": 9})
        chans = cfg.load_channels()
        self.assertEqual(len(chans), 1)
        self.assertEqual(chans[0]["posts_per_day"], 9)

    def test_delete_channel(self):
        store.save_channels([{"name": "a", "niche": "x"}, {"name": "b", "niche": "y"}])
        store.delete_channel("a")
        self.assertEqual([c["name"] for c in cfg.load_channels()], ["b"])

    def test_save_niches_roundtrip(self):
        store.save_niches([{"id": "recipes", "title": "Рецепты", "prompt": "p"}])
        self.assertEqual(cfg.load_niches()[0]["id"], "recipes")

    def test_validate_niche_requires_id_and_prompt(self):
        with self.assertRaises(ValueError):
            store.validate_niche({"id": "x"})
        with self.assertRaises(ValueError):
            store.validate_niche({"prompt": "p"})

    def test_import_from_config_seeds_channels(self):
        c = {"photo": {"channels": [{"name": "recipes_ru", "niche": "recipes"}]}}
        n = store.import_channels_from_config(c)
        self.assertEqual(n, 1)
        self.assertEqual(cfg.load_channels()[0]["name"], "recipes_ru")

    def test_atomic_write_no_partial_on_error(self):
        with self.assertRaises(TypeError):
            store._atomic_write_json(cfg.channels_path(), {1, 2, 3})
        self.assertFalse(os.path.exists(cfg.channels_path()))


if __name__ == "__main__":
    unittest.main()
