import os, sys, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from photo import bot_photo


class TestSendNextClip(unittest.IsolatedAsyncioTestCase):
    async def test_consumes_clip_marks_sent_and_deletes(self):
        fd, path = tempfile.mkstemp(suffix=".mp4")
        os.write(fd, b"video"); os.close(fd)
        bot = mock.Mock()
        bot.send_video = mock.AsyncMock()
        with mock.patch.object(bot_photo.store, "next_pending_clip",
                               return_value={"id": 7, "clip_path": path, "caption": "хук"}), \
             mock.patch.object(bot_photo.store, "mark_clip_sent") as marked:
            res = await bot_photo._send_next_clip(bot, 100)
        self.assertEqual(res, "sent")
        bot.send_video.assert_awaited_once()
        marked.assert_called_once_with(7)
        self.assertFalse(os.path.exists(path))   # файл удалён после отправки

    async def test_empty_queue(self):
        bot = mock.Mock(); bot.send_video = mock.AsyncMock()
        with mock.patch.object(bot_photo.store, "next_pending_clip", return_value=None):
            res = await bot_photo._send_next_clip(bot, 100)
        self.assertEqual(res, "empty")
        bot.send_video.assert_not_awaited()

    async def test_missing_file_marks_sent(self):
        bot = mock.Mock(); bot.send_video = mock.AsyncMock()
        with mock.patch.object(bot_photo.store, "next_pending_clip",
                               return_value={"id": 9, "clip_path": "/nope/x.mp4", "caption": ""}), \
             mock.patch.object(bot_photo.store, "mark_clip_sent") as marked:
            res = await bot_photo._send_next_clip(bot, 100)
        self.assertEqual(res, "missing")
        marked.assert_called_once_with(9)


if __name__ == "__main__":
    unittest.main()
