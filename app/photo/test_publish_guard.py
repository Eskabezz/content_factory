# test_publish_guard.py — защита от кросс-постинга в VK: без vk_group_id канала
# публикация в VK НЕ должна срываться на верхнеуровневую (видео) группу.
import os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from photo import store, flow


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        store.DATA_DIR = self.d; store.DB_PATH = os.path.join(self.d, "photo.db")
        store.MEDIA_DIR = os.path.join(self.d, "media"); store.init_db()
        self.calls = []
        self._orig = dict(flow.PUBLISHERS)
        flow.PUBLISHERS.clear()
        def spy(image, caption, group_id=None, cfg_=None, draft=False, token=None):
            self.calls.append({"group_id": group_id, "token": token})
            return {"post_id": "1", "link": f"https://vk.com/wall-{group_id}_1"}
        flow.PUBLISHERS["vk"] = spy

    def tearDown(self):
        flow.PUBLISHERS.clear(); flow.PUBLISHERS.update(self._orig)

    def _cfg(self, vk_group_id):
        ch = {"name": "psy_ru", "niche": "psychology", "locale": "ru", "platforms": ["vk"]}
        if vk_group_id is not None:
            ch["vk_group_id"] = vk_group_id
        return {"vk_group_id": "238878858",  # верхнеуровневый = ВИДЕО-группа (ловушка)
                "photo": {"dedup": {"enabled": False}, "channels": [ch]}}


class TestVkGuard(Base):
    def test_missing_group_id_does_not_publish(self):
        store.add_post("c1", channel="psy_ru", niche="psychology", text="t", status="pending")
        res = flow.publish_one("c1", draft=False, jitter=False, c=self._cfg(None), log=lambda *a: None)
        self.assertFalse(res["vk"]["ok"])
        self.assertIn("vk_group_id", res["vk"]["error"])
        self.assertEqual(self.calls, [])                  # публикатор НЕ вызван
        self.assertNotEqual(store.get_post("c1")["status"], "posted")

    def test_present_group_id_publishes_to_right_group(self):
        store.add_post("c2", channel="psy_ru", niche="psychology", text="t", status="pending")
        res = flow.publish_one("c2", draft=False, jitter=False, c=self._cfg("239584270"),
                               log=lambda *a: None)
        self.assertTrue(res["vk"]["ok"])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["group_id"], "239584270")  # своя группа, не 238878858


if __name__ == "__main__":
    unittest.main(verbosity=2)
