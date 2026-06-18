# test_flow_pipeline.py — конвейер-хелперы: генерация в канал и публикация очереди (без сети).
import os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from photo import store, flow


def _cfg():
    return {"photo": {"enabled": True, "max_images_per_run": 8, "channels": [
        {"name": "psy_ru", "niche": "psychology", "locale": "ru", "platforms": ["tg"], "target_tg": "@x"},
    ]}}


class TestGenerateForChannel(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        store.DATA_DIR = self.d; store.DB_PATH = os.path.join(self.d, "photo.db")
        store.MEDIA_DIR = os.path.join(self.d, "media"); store.init_db()
        self.made = []
        self._orig = flow.generate_one
        def fake_gen(ch, c=None, log=print):
            cid = f"g{len(self.made)}"; self.made.append(cid); return cid
        flow.generate_one = fake_gen

    def tearDown(self):
        flow.generate_one = self._orig

    def test_generates_n_for_named_channel(self):
        out = flow.generate_for_channel("psy_ru", 3, c=_cfg(), log=lambda *a: None)
        self.assertEqual(len(out), 3)

    def test_unknown_channel_raises(self):
        with self.assertRaises(Exception):
            flow.generate_for_channel("nope", 1, c=_cfg(), log=lambda *a: None)

    def test_capped_by_max_per_run(self):
        c = _cfg(); c["photo"]["max_images_per_run"] = 2
        out = flow.generate_for_channel("psy_ru", 5, c=c, log=lambda *a: None)
        self.assertEqual(len(out), 2)


class TestGenerateBatchLimit(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        store.DATA_DIR = self.d; store.DB_PATH = os.path.join(self.d, "photo.db")
        store.MEDIA_DIR = os.path.join(self.d, "media"); store.init_db()
        self.made = []
        self._orig = flow.generate_one
        flow.generate_one = lambda ch, c=None, log=print: (self.made.append("x"), "x")[1]

    def tearDown(self):
        flow.generate_one = self._orig

    def _cfg_two_each(self):
        return {"photo": {"enabled": True, "max_images_per_run": 8, "channels": [
            {"name": "a", "niche": "psychology", "posts_per_run": 2},
            {"name": "b", "niche": "recipes", "posts_per_run": 2},
        ]}}

    def test_limit_caps_total(self):
        out = flow.generate_batch(c=self._cfg_two_each(), log=lambda *a: None, limit=1)
        self.assertEqual(len(out), 1)

    def test_no_limit_uses_posts_per_run(self):
        out = flow.generate_batch(c=self._cfg_two_each(), log=lambda *a: None)
        self.assertEqual(len(out), 4)  # 2 на канал * 2 канала


class TestPublishPending(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        store.DATA_DIR = self.d; store.DB_PATH = os.path.join(self.d, "photo.db")
        store.MEDIA_DIR = os.path.join(self.d, "media"); store.init_db()
        self._orig = flow.publish_one
        self.published = []
        def fake_pub(cid, draft=False, jitter=True, c=None, log=print):
            self.published.append(cid); store.set_status(cid, "posted")
            return {"tg": {"ok": True, "link": "http://t/" + cid}}
        flow.publish_one = fake_pub

    def tearDown(self):
        flow.publish_one = self._orig

    def test_publishes_all_pending(self):
        for i in range(3):
            store.add_post(f"p{i}", channel="psy_ru", niche="psychology", status="pending")
        store.add_post("other", channel="psy_ru", niche="psychology", status="rejected")
        res = flow.publish_pending(c=_cfg(), log=lambda *a: None)
        self.assertEqual(sorted(self.published), ["p0", "p1", "p2"])  # rejected не публикуется
        self.assertEqual(len(res), 3)

    def test_filters_by_channel(self):
        store.add_post("a", channel="psy_ru", niche="psychology", status="pending")
        store.add_post("b", channel="recipes_ru", niche="recipes", status="pending")
        flow.publish_pending(channel="psy_ru", c=_cfg(), log=lambda *a: None)
        self.assertEqual(self.published, ["a"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
