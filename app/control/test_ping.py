import os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from control import ping


class TestPing(unittest.TestCase):
    def test_tg_ok(self):
        with mock.patch.object(ping, "_get_json", return_value={"ok": True, "result": {"title": "X"}}):
            self.assertIn("✓", ping.check_tg("@x", bot_token="t"))

    def test_tg_no_token(self):
        self.assertIn("нет", ping.check_tg("@x", bot_token="").lower())

    def test_vk_ok(self):
        with mock.patch.object(ping, "_get_json", return_value={"response": {"groups": [{"name": "G"}]}}):
            self.assertIn("✓", ping.check_vk("123", token="t"))

    def test_vk_error(self):
        with mock.patch.object(ping, "_get_json", return_value={"error": {"error_msg": "bad"}}):
            self.assertIn("bad", ping.check_vk("123", token="t"))


if __name__ == "__main__":
    unittest.main()
