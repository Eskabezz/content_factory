# test_monitor.py — чистые функции монитора каналов (RSS-парсинг, выбор нового, throttle).
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from video import monitor

RSS = '''<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns="http://www.w3.org/2005/Atom">
 <entry><yt:videoId>NEW1</yt:videoId><title>Новое видео</title></entry>
 <entry><yt:videoId>OLD0</yt:videoId><title>Старое видео</title></entry>
</feed>'''


class MonitorParseTest(unittest.TestCase):
    def test_parse_rss_ids_in_order(self):
        items = monitor.parse_rss(RSS)
        self.assertEqual([i["id"] for i in items], ["NEW1", "OLD0"])
        self.assertEqual(items[0]["title"], "Новое видео")

    def test_newest_video_id(self):
        self.assertEqual(monitor.newest_video_id(RSS), "NEW1")

    def test_newest_empty_feed(self):
        empty = '<feed xmlns="http://www.w3.org/2005/Atom"></feed>'
        self.assertIsNone(monitor.newest_video_id(empty))

    def test_should_cut_caps(self):
        self.assertFalse(monitor.should_cut(pending=6, made_today=0, max_cuts=1, high_watermark=6))  # очередь полна
        self.assertFalse(monitor.should_cut(pending=0, made_today=1, max_cuts=1, high_watermark=6))  # лимит исчерпан
        self.assertTrue(monitor.should_cut(pending=0, made_today=0, max_cuts=1, high_watermark=6))   # ок
        self.assertTrue(monitor.should_cut(pending=5, made_today=0, max_cuts=2, high_watermark=6))   # ещё влезает


if __name__ == "__main__":
    unittest.main()
