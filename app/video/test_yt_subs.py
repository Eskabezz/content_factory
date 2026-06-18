import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from video import yt_subs

SRT = """1
00:00:10,000 --> 00:00:12,000
привет всем друзья

2
00:00:12,000 --> 00:00:14,000
это очень смешной момент

3
00:05:50,000 --> 00:05:52,000
далеко за окном клипа
"""


class ParseSrtTest(unittest.TestCase):
    def setUp(self):
        self.p = os.path.join(tempfile.gettempdir(), "yt_subs_test.srt")
        open(self.p, "w", encoding="utf-8").write(SRT)

    def tearDown(self):
        try:
            os.remove(self.p)
        except OSError:
            pass

    def test_parse(self):
        cues = yt_subs.parse_srt(self.p)
        self.assertEqual(len(cues), 3)
        self.assertEqual(cues[0]["text"], "привет всем друзья")
        self.assertAlmostEqual(cues[0]["start"], 10.0)
        self.assertAlmostEqual(cues[1]["end"], 14.0)

    def test_window_offsets_to_clip_start(self):
        cues = yt_subs.parse_srt(self.p)
        # клип [10,14] оригинала → слова из реплик 1 и 2, время от нуля
        data = yt_subs.words_for_window(cues, 10.0, 14.0)
        self.assertIsNotNone(data)
        words = data["segments"][0]["words"]
        self.assertEqual([w["text"] for w in words][:3], ["привет", "всем", "друзья"])
        self.assertAlmostEqual(words[0]["start"], 0.0, places=2)   # сдвинуто к началу клипа
        self.assertLess(words[-1]["end"], 4.01)                    # в пределах длины клипа (4с)
        self.assertEqual(data["language"], "ru")

    def test_excludes_out_of_window(self):
        cues = yt_subs.parse_srt(self.p)
        data = yt_subs.words_for_window(cues, 10.0, 14.0)
        self.assertNotIn("окном", [w["text"] for w in data["segments"][0]["words"]])

    def test_too_few_words_returns_none(self):
        cues = yt_subs.parse_srt(self.p)
        self.assertIsNone(yt_subs.words_for_window(cues, 350.0, 350.4, min_words=4))

    def test_empty_cues_none(self):
        self.assertIsNone(yt_subs.words_for_window([], 0, 10))


# Катящиеся авто-сабы YouTube: каждая реплика повторяет предыдущую строку + новую,
# плюс дубли-филлеры по 10мс. Раньше это давало наложенные/задвоенные караоке-события.
ROLLING_SRT = """1
00:00:00,000 --> 00:00:01,990
Все уже знают что Япония

2
00:00:01,990 --> 00:00:02,000
Все уже знают что Япония

3
00:00:02,000 --> 00:00:05,000
Все уже знают что Япония
другая планета

4
00:00:05,000 --> 00:00:05,010
другая планета

5
00:00:05,000 --> 00:00:08,000
другая планета
но как развлекаются японцы
"""


class DeRollTest(unittest.TestCase):
    def setUp(self):
        self.p = os.path.join(tempfile.gettempdir(), "yt_subs_rolling.srt")
        open(self.p, "w", encoding="utf-8").write(ROLLING_SRT)

    def tearDown(self):
        try:
            os.remove(self.p)
        except OSError:
            pass

    def test_deroll_dedups_and_no_overlap(self):
        cues = yt_subs.parse_srt(self.p)
        texts = [c["text"] for c in cues]
        # дубли-филлеры выкинуты, осталось 3 чистые реплики без повторов
        self.assertEqual(texts, ["Все уже знают что Япония",
                                  "другая планета",
                                  "но как развлекаются японцы"])
        # монотонно и без перекрытий
        for a, b in zip(cues, cues[1:]):
            self.assertLessEqual(a["end"], b["start"] + 1e-6)

    def test_no_duplicate_words_in_window(self):
        cues = yt_subs.parse_srt(self.p)
        data = yt_subs.words_for_window(cues, 0.0, 8.0)
        toks = [w["text"] for w in data["segments"][0]["words"]]
        # «Япония» не должно встречаться дважды (рань ше дублировалось катящимся форматом)
        self.assertEqual(toks.count("Япония"), 1)

    def test_generated_events_do_not_overlap(self):
        from video import make_subs
        cues = yt_subs.parse_srt(self.p)
        data = yt_subs.words_for_window(cues, 0.0, 8.0)
        words = data["segments"][0]["words"]
        events = []
        for line in make_subs.group_lines(words):
            events.extend(make_subs.line_to_events(line))
        events.sort(key=lambda e: e[0])
        overlaps = sum(1 for a, b in zip(events, events[1:]) if a[1] > b[0] + 1e-6)
        self.assertEqual(overlaps, 0, f"перекрытий событий: {overlaps}")


# Артефакты YouTube авто-сабов: маркеры смены говорящего >> (часто в HTML-виде &gt;&gt;),
# теги <c>, HTML-сущности &amp;. Раньше попадали в текст как «стрелочки».
ARROWS_SRT = """1
00:00:01,000 --> 00:00:03,000
&gt;&gt; привет <c>друзья</c> &amp; все
"""


class ArrowsTest(unittest.TestCase):
    def test_strips_speaker_arrows_and_decodes_entities(self):
        p = os.path.join(tempfile.gettempdir(), "yt_subs_arrows.srt")
        open(p, "w", encoding="utf-8").write(ARROWS_SRT)
        try:
            cues = yt_subs.parse_srt(p)
        finally:
            os.remove(p)
        self.assertEqual(len(cues), 1)
        txt = cues[0]["text"]
        self.assertNotIn(">", txt)        # маркеры >> убраны
        self.assertNotIn("&gt;", txt)     # HTML-сущности раскодированы
        self.assertNotIn("<", txt)        # теги вырезаны
        self.assertEqual(txt, "привет друзья & все")


class LeadOffsetTest(unittest.TestCase):
    def setUp(self):
        self.p = os.path.join(tempfile.gettempdir(), "yt_subs_lead.srt")
        open(self.p, "w", encoding="utf-8").write(SRT)

    def tearDown(self):
        try:
            os.remove(self.p)
        except OSError:
            pass

    def test_lead_shifts_words_earlier(self):
        cues = yt_subs.parse_srt(self.p)
        base = yt_subs.words_for_window(cues, 10.0, 14.0, lead=0.0)
        lead = yt_subs.words_for_window(cues, 10.0, 14.0, lead=0.5)
        b1 = base["segments"][0]["words"][1]["start"]   # 2-е слово (1-е клампится к 0)
        l1 = lead["segments"][0]["words"][1]["start"]
        self.assertAlmostEqual(l1, max(0.0, b1 - 0.5), places=2)

    def test_lead_default_is_zero(self):
        cues = yt_subs.parse_srt(self.p)
        self.assertAlmostEqual(
            yt_subs.words_for_window(cues, 10.0, 14.0)["segments"][0]["words"][0]["start"],
            0.0, places=2)


if __name__ == "__main__":
    unittest.main()
