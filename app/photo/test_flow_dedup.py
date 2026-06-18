# test_flow_dedup.py — интеграция Дедуп-стража во flow (без сети).
# Проверяет два шва: запоминание сигнатуры после публикации и решение дедупа на генерации.
import os, sys, json, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from photo import store, flow, dedup


def _cfg(mode="warn", **dd):
    d = {"enabled": True, "mode": mode, "text_jaccard_min": 0.5, "image_hamming_max": 6}
    d.update(dd)
    return {"photo": {"dedup": d, "channels": [{
        "name": "psy_ru", "niche": "psychology", "locale": "ru",
        "platforms": ["tg"], "target_tg": "@x",
    }]}}


class TestPublishRemembers(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        store.DATA_DIR = self.d
        store.DB_PATH = os.path.join(self.d, "photo.db")
        store.MEDIA_DIR = os.path.join(self.d, "media")
        store.init_db()
        self._orig_pub = dict(flow.PUBLISHERS)
        flow.PUBLISHERS.clear()
        flow.PUBLISHERS["tg"] = lambda *a, **k: {"post_id": "1", "link": "http://t/1"}

    def tearDown(self):
        flow.PUBLISHERS.clear()
        flow.PUBLISHERS.update(self._orig_pub)

    def test_remember_after_successful_publish(self):
        sig = dedup.text_signature("как ставить границы с близкими людьми")
        store.add_post("c1", channel="psy_ru", niche="psychology", locale="ru",
                       topic="границы", title="Границы", text="как ставить границы с близкими людьми",
                       image_path=None, meta={"phash": 123, "text_sig": sig}, status="pending")
        flow.publish_one("c1", draft=False, jitter=False, c=_cfg(), log=lambda *a: None)
        rows = store.recent_content_sigs(channel="psy_ru")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["content_id"], "c1")
        self.assertEqual(rows[0]["phash"], 123)

    def test_draft_does_not_remember(self):
        store.add_post("c2", channel="psy_ru", niche="psychology", locale="ru",
                       topic="t", title="t", text="что-то", image_path=None,
                       meta={"phash": 1, "text_sig": ["x"]}, status="pending")
        flow.publish_one("c2", draft=True, jitter=False, c=_cfg(), log=lambda *a: None)
        self.assertEqual(len(store.recent_content_sigs(channel="psy_ru")), 0)


class TestDedupEval(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        store.DATA_DIR = self.d
        store.DB_PATH = os.path.join(self.d, "photo.db")
        store.MEDIA_DIR = os.path.join(self.d, "media")
        store.init_db()
        # уже опубликован пост про границы
        store.add_content_sig("old", "psy_ru", "psychology", None,
                              dedup.text_signature("как ставить границы с близкими людьми"))

    def _ch(self):
        return {"name": "psy_ru", "niche": "psychology", "locale": "ru"}

    def test_warn_mode_keeps_pending_but_flags(self):
        phash, sig, dup, mode = flow._dedup_eval(
            self._ch(), "psychology",
            "как ставить границы с близкими людьми каждый день", None,
            _cfg("warn"), lambda *a: None)
        self.assertIsNotNone(dup)
        self.assertEqual(dup["dup_of"], "old")
        self.assertEqual(mode, "warn")

    def test_skip_mode_signals_skip(self):
        _, _, dup, mode = flow._dedup_eval(
            self._ch(), "psychology",
            "как ставить границы с близкими людьми каждый день", None,
            _cfg("skip"), lambda *a: None)
        self.assertIsNotNone(dup)
        self.assertEqual(mode, "skip")

    def test_no_duplicate_for_fresh_text(self):
        _, _, dup, _ = flow._dedup_eval(
            self._ch(), "psychology",
            "рецепт борща с говядиной и сметаной", None,
            _cfg("warn"), lambda *a: None)
        self.assertIsNone(dup)

    def test_disabled_returns_off(self):
        c = _cfg("warn"); c["photo"]["dedup"]["enabled"] = False
        _, _, dup, mode = flow._dedup_eval(
            self._ch(), "psychology", "что угодно", None, c, lambda *a: None)
        self.assertIsNone(dup)
        self.assertEqual(mode, "off")


if __name__ == "__main__":
    unittest.main(verbosity=2)
