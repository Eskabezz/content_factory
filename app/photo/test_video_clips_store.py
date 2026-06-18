# test_video_clips_store.py — очередь видео-клипов + состояние монитора в store.py
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from photo import store


class VideoClipsStoreTest(unittest.TestCase):
    def setUp(self):
        self.db = tempfile.mktemp(suffix=".db")
        self._orig = store.DB_PATH
        store.DB_PATH = self.db
        store.init_db()

    def tearDown(self):
        store.DB_PATH = self._orig
        for p in (self.db, self.db + "-wal", self.db + "-shm"):
            if os.path.exists(p):
                os.remove(p)

    def test_add_and_next_fifo(self):
        store.add_video_clip(clip_path="/a/1.mp4", source_id="V1", channel="@c", caption="cap1", score=80)
        store.add_video_clip(clip_path="/a/2.mp4", source_id="V1", channel="@c", caption="cap2", score=70)
        nxt = store.next_pending_clip()
        self.assertEqual(nxt["clip_path"], "/a/1.mp4")   # FIFO — раньше добавленный
        self.assertEqual(nxt["caption"], "cap1")

    def test_mark_sent_excludes_from_pending(self):
        cid = store.add_video_clip(clip_path="/a/1.mp4", source_id="V1", channel="@c", caption="c", score=0)
        store.mark_clip_sent(cid)
        self.assertIsNone(store.next_pending_clip())

    def test_list_by_status(self):
        store.add_video_clip(clip_path="/a/1.mp4", source_id="V1", channel="@c", caption="c", score=0)
        self.assertEqual(len(store.list_video_clips(status="pending")), 1)
        self.assertEqual(len(store.list_video_clips(status="sent")), 0)

    def test_count_made_today(self):
        store.add_video_clip(clip_path="/a/1.mp4", source_id="V1", channel="@c", caption="c", score=0)
        self.assertGreaterEqual(store.count_clips_made_today(), 1)

    def test_seen_state_upsert(self):
        self.assertIsNone(store.get_seen("@c"))
        store.set_seen("@c", "VID123")
        self.assertEqual(store.get_seen("@c"), "VID123")
        store.set_seen("@c", "VID456")          # upsert
        self.assertEqual(store.get_seen("@c"), "VID456")


if __name__ == "__main__":
    unittest.main()
