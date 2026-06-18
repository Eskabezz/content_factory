# test_autopost.py — выбор режима канала (auto по умолчанию).
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from photo import autopost


class TestModeOf(unittest.TestCase):
    def test_defaults_to_auto_when_missing(self):
        self.assertEqual(autopost._mode_of({"name": "x"}), "auto")

    def test_explicit_review(self):
        self.assertEqual(autopost._mode_of({"name": "x", "mode": "review"}), "review")

    def test_explicit_auto(self):
        self.assertEqual(autopost._mode_of({"name": "x", "mode": "auto"}), "auto")

    def test_empty_mode_falls_back_to_auto(self):
        self.assertEqual(autopost._mode_of({"name": "x", "mode": ""}), "auto")


if __name__ == "__main__":
    unittest.main(verbosity=2)
