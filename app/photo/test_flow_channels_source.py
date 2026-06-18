import os, sys, json, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cfg
from photo import flow


class TestFlowChannelsSource(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._orig = cfg.data_dir
        cfg.data_dir = lambda: self.tmp

    def tearDown(self):
        cfg.data_dir = self._orig

    def test_reads_from_channels_json(self):
        json.dump([{"name": "a", "niche": "x", "enabled": True}],
                  open(os.path.join(self.tmp, "channels.json"), "w", encoding="utf-8"))
        names = [c["name"] for c in flow.channels()]
        self.assertEqual(names, ["a"])

    def test_filters_disabled(self):
        json.dump([{"name": "a", "niche": "x", "enabled": False},
                   {"name": "b", "niche": "y", "enabled": True}],
                  open(os.path.join(self.tmp, "channels.json"), "w", encoding="utf-8"))
        self.assertEqual([c["name"] for c in flow.channels()], ["b"])

    def test_fallback_to_config_when_no_file(self):
        c = {"photo": {"channels": [{"name": "cfgch", "niche": "x"}]}}
        self.assertEqual([x["name"] for x in flow.channels(c)], ["cfgch"])


class TestGenerateBatchSkipsReviewPush(unittest.TestCase):
    def test_review_push_channel_skipped(self):
        chans = [
            {"name": "recipes_ru", "niche": "recipes", "posts_per_run": 1},
            {"name": "travel_ru", "niche": "travel", "posts_per_run": 1, "review_push": True},
        ]
        seen = []
        with mock.patch.object(flow, "channels", return_value=chans), \
             mock.patch.object(flow.budget, "is_enabled", return_value=True), \
             mock.patch.object(flow.budget, "max_per_run", return_value=10), \
             mock.patch.object(flow, "generate_one",
                               side_effect=lambda ch, c, log=print: seen.append(ch["name"]) or "id1"):
            flow.generate_batch(c={}, log=lambda *a, **k: None)
        self.assertIn("recipes_ru", seen)
        self.assertNotIn("travel_ru", seen)   # review_push-канал НЕ генерится автопостером


if __name__ == "__main__":
    unittest.main()
