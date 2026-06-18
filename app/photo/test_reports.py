# test_reports.py — офлайн-агрегации для /digest и /status (без сети).
import os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from photo import store, reports


def _cfg():
    return {"photo": {"enabled": True, "daily_budget_usd": 2.5, "channels": [
        {"name": "psy_ru", "niche": "psychology", "posts_per_day": 5},
        {"name": "recipes_ru", "niche": "recipes", "posts_per_day": 5},
    ]}}


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        store.DATA_DIR = self.d
        store.DB_PATH = os.path.join(self.d, "photo.db")
        store.MEDIA_DIR = os.path.join(self.d, "media")
        store.init_db()

    def _add(self, cid, channel, status):
        store.add_post(cid, channel=channel, niche="psychology", status=status)
        store.set_status(cid, status)   # обновляет updated_ts на сегодня


class TestDigest(Base):
    def test_counts_by_status_and_channel(self):
        self._add("p1", "psy_ru", "posted")
        self._add("p2", "psy_ru", "posted")
        self._add("p3", "psy_ru", "pending")
        self._add("p4", "recipes_ru", "failed")
        self._add("p5", "recipes_ru", "rejected")
        d = reports.digest(_cfg())
        by = {c["name"]: c for c in d["channels"]}
        self.assertEqual(by["psy_ru"]["posted_today"], 2)
        self.assertEqual(by["psy_ru"]["norm"], 5)
        self.assertEqual(by["psy_ru"]["pending"], 1)
        self.assertEqual(d["pending_total"], 1)
        self.assertEqual(d["failed_today"], 1)
        self.assertEqual(d["rejected_today"], 1)

    def test_digest_text_is_string(self):
        self._add("p1", "psy_ru", "posted")
        txt = reports.digest_text(_cfg())
        self.assertIsInstance(txt, str)
        self.assertIn("psy_ru", txt)


class TestStatus(Base):
    def test_status_has_system_fields(self):
        self._add("p1", "psy_ru", "pending")
        st = reports.status(_cfg())
        self.assertIn("db_size_mb", st)
        self.assertIn("disk_free_gb", st)
        self.assertGreaterEqual(st["db_size_mb"], 0)
        self.assertGreater(st["disk_free_gb"], 0)
        self.assertEqual(st["pending_total"], 1)
        self.assertIn("credit", st)

    def test_status_text_is_string(self):
        txt = reports.status_text(_cfg())
        self.assertIsInstance(txt, str)
        self.assertIn("БД", txt)


if __name__ == "__main__":
    unittest.main(verbosity=2)
