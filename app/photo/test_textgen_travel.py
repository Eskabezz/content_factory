import os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from photo import textgen


class TestTextgenTravel(unittest.TestCase):
    def test_travel_uses_travel_schema_and_returns_fields(self):
        fake = {"title": "Санторини", "caption": "🏛 Санторини · 📍 Греция…",
                "search_query": "Santorini Greece island"}
        captured = {}

        def fake_ask(prompt, schema=None, model=None, log=None, tag=None):
            captured["schema"] = schema
            captured["prompt"] = prompt
            return fake

        with mock.patch.object(textgen.brain, "ask_claude", side_effect=fake_ask):
            out = textgen.make_post("travel", "Санторини", "ru")
        self.assertEqual(out["search_query"], "Santorini Greece island")
        self.assertIs(captured["schema"], textgen._SCHEMA_TRAVEL)
        self.assertIn("Санторини", captured["prompt"])

    def test_unknown_niche_still_raises(self):
        with self.assertRaises(ValueError):
            textgen.make_post("nonsense", "x", "ru")


if __name__ == "__main__":
    unittest.main()
