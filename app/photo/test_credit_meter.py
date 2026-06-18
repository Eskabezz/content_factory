# test_credit_meter.py — юнит-тесты Credit Meter (без сети, без секретов).
import os, sys, re, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from photo import credit_meter as cm, store


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        store.DATA_DIR = self.d
        store.DB_PATH = os.path.join(self.d, "photo.db")
        store.MEDIA_DIR = os.path.join(self.d, "media")
        store.init_db()


class TestMonth(Base):
    def test_month_key_format(self):
        self.assertRegex(cm.month_key(), r"^\d{4}-\d{2}$")

    def test_record_and_usage_roundtrip(self):
        cm.record("topics", "sonnet", 100, 50, 0.01)
        cm.record("textgen", "sonnet", 200, 80, 0.02)
        calls, inp, outp, cost = cm.month_usage()
        self.assertEqual(calls, 2)
        self.assertEqual(inp, 300)
        self.assertEqual(outp, 130)
        self.assertAlmostEqual(cost, 0.03)

    def test_record_never_raises(self):
        # запись расхода не должна ронять генерацию даже при мусоре
        cm.record(None, None, None, None, None)  # не кидает
        self.assertGreaterEqual(cm.month_usage()[0], 1)


class TestEstimate(Base):
    def test_estimate_uses_defaults_without_history(self):
        est = cm.estimate_batch(4)
        self.assertEqual(est["calls"], cm.DEFAULT_CALLS_PER_POST * 4)

    def test_estimate_uses_history(self):
        # 3 поста в этом месяце, 6 вызовов на $0.12 → 2 вызова/пост, $0.04/пост
        for i in range(3):
            store.add_post(f"p{i}", channel="psy_ru", niche="psychology")
        for i in range(6):
            cm.record("textgen", "sonnet", 100, 50, 0.02)
        est = cm.estimate_batch(5)
        self.assertEqual(est["calls"], 10)            # 2/пост * 5
        self.assertAlmostEqual(est["cost_usd"], 0.20)  # 0.04/пост * 5

    def test_estimate_denominator_excludes_failed_and_rejected(self):
        # 2 успешных (pending) + 2 неудачных (failed/rejected); все 4 потратили вызовы.
        # Знаменатель — только успешные (2), стоимость неудачных размазывается на них.
        store.add_post("ok1", channel="c", niche="n", status="pending")
        store.add_post("ok2", channel="c", niche="n", status="pending")
        store.add_post("bad1", channel="c", niche="n", status="failed")
        store.add_post("bad2", channel="c", niche="n", status="rejected")
        for i in range(4):
            cm.record("textgen", "sonnet", 0, 0, 0.10)   # всего 4 вызова, $0.40
        est = cm.estimate_batch(1)
        self.assertEqual(est["calls"], 2)              # 4 вызова / 2 успешных
        self.assertAlmostEqual(est["cost_usd"], 0.20)  # $0.40 / 2 успешных


class TestSoftStop(Base):
    def _cfg(self, credit, soft=1.0):
        return {"claude_monthly_credit_usd": credit, "claude_credit_soft_stop": soft}

    def test_default_soft_stop_leaves_buffer(self):
        # без явной настройки порог < 1.0 (запас на погрешность оценки)
        self.assertEqual(cm._soft_stop({}), cm.DEFAULT_SOFT_STOP)
        self.assertLess(cm.DEFAULT_SOFT_STOP, 1.0)

    def test_unlimited_when_no_credit(self):
        ok, info = cm.can_run_batch(100, c=self._cfg(0))
        self.assertTrue(ok)

    def test_soft_stop_when_projection_over_credit(self):
        for i in range(2):
            store.add_post(f"p{i}", channel="c", niche="n")
        for i in range(2):
            cm.record("textgen", "sonnet", 0, 0, 0.45)  # $0.90 потрачено, 1 вызов/пост, $0.45/пост
        ok, info = cm.can_run_batch(1, c=self._cfg(1.0))  # +$0.45 → $1.35 > $1.0
        self.assertFalse(ok)
        self.assertGreater(info["projected_cost"], 1.0)

    def test_ok_when_under_credit(self):
        ok, info = cm.can_run_batch(1, c=self._cfg(100.0))
        self.assertTrue(ok)


class TestStatus(Base):
    def test_status_pct(self):
        cm.record("textgen", "sonnet", 0, 0, 0.50)
        st = cm.status(c={"claude_monthly_credit_usd": 2.0})
        self.assertAlmostEqual(st["used_cost"], 0.50)
        self.assertAlmostEqual(st["credit"], 2.0)
        self.assertAlmostEqual(st["pct"], 25.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
