# test_drip.py — капельная выдача клипа в Telegram (берём pending → шлём → sent → удаляем файл).
import os, sys, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from video import drip


class DripTest(unittest.TestCase):
    def test_no_pending_is_noop(self):
        with mock.patch.object(drip.store, "next_pending_clip", return_value=None):
            self.assertEqual(drip.send_one(), "empty")

    def test_send_marks_and_deletes(self):
        f = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False); f.write(b"x"); f.close()
        clip = {"id": 7, "clip_path": f.name, "caption": "cap", "channel": "@c"}
        with mock.patch.object(drip.store, "next_pending_clip", return_value=clip), \
             mock.patch.object(drip.cfg, "get", side_effect=lambda k: {"tg_bot_token": "T", "tg_admin_id": "1"}.get(k)), \
             mock.patch.object(drip.store, "mark_clip_sent") as mk, \
             mock.patch.object(drip, "_tg_send_video", return_value=True) as snd:
            res = drip.send_one()
        self.assertEqual(res, "sent")
        snd.assert_called_once()
        mk.assert_called_once_with(7)
        self.assertFalse(os.path.exists(f.name))   # удалён после отправки

    def test_send_fail_keeps_file(self):
        f = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False); f.write(b"x"); f.close()
        clip = {"id": 8, "clip_path": f.name, "caption": "c", "channel": "@c"}
        try:
            with mock.patch.object(drip.store, "next_pending_clip", return_value=clip), \
                 mock.patch.object(drip.cfg, "get", side_effect=lambda k: {"tg_bot_token": "T", "tg_admin_id": "1"}.get(k)), \
                 mock.patch.object(drip.store, "mark_clip_sent") as mk, \
                 mock.patch.object(drip, "_tg_send_video", return_value=False):
                res = drip.send_one()
            self.assertEqual(res, "error")
            mk.assert_not_called()
            self.assertTrue(os.path.exists(f.name))   # НЕ удалён при ошибке
        finally:
            os.remove(f.name)

    def test_missing_file_marks_sent(self):
        clip = {"id": 9, "clip_path": "/no/such/file.mp4", "caption": "c", "channel": "@c"}
        with mock.patch.object(drip.store, "next_pending_clip", return_value=clip), \
             mock.patch.object(drip.cfg, "get", side_effect=lambda k: {"tg_bot_token": "T", "tg_admin_id": "1"}.get(k)), \
             mock.patch.object(drip.store, "mark_clip_sent") as mk:
            res = drip.send_one()
        self.assertEqual(res, "missing")
        mk.assert_called_once_with(9)


if __name__ == "__main__":
    unittest.main()
