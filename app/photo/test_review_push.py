import os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from photo import bot_photo


class TestTravelKeyboard(unittest.TestCase):
    def _datas(self, kb):
        return [b.callback_data for row in kb.inline_keyboard for b in row]

    def test_kb_travel_has_confirm_and_two_regen(self):
        kb = bot_photo._kb_travel("abc123")
        datas = self._datas(kb)
        self.assertIn("p:approve:abc123", datas)
        self.assertIn("p:regen_place:abc123", datas)
        self.assertIn("p:regen_photos:abc123", datas)
        self.assertFalse(any(d.startswith("p:reject") for d in datas))   # без «Отклонить»

    def test_kb_for_picks_by_niche(self):
        travel = bot_photo._kb_for({"content_id": "c1", "niche": "travel"})
        other = bot_photo._kb_for({"content_id": "c2", "niche": "recipes"})
        self.assertTrue(any(d == "p:regen_place:c1" for d in self._datas(travel)))
        self.assertTrue(any(d == "p:regen:c2" for d in self._datas(other)))   # старая клавиатура


class TestOnCbTravelRegen(unittest.IsolatedAsyncioTestCase):
    async def test_regen_place_calls_regenerate_place(self):
        # достаём обработчик on_cb из собранного диспетчера сложно — тестируем хелпер-логику:
        # проверяем маппинг action→what через прямой вызов flow.regenerate из ветки.
        called = {}
        with mock.patch.object(bot_photo.flow, "regenerate",
                               side_effect=lambda cid, what: called.setdefault("args", (cid, what)) or cid), \
             mock.patch.object(bot_photo.store, "get_post",
                               return_value={"content_id": "c9", "niche": "travel",
                                             "text": "t", "meta": "{}", "image_path": None}):
            await bot_photo._regen_and_resend(mock.AsyncMock(), 100, "c9", "place")
        self.assertEqual(called["args"], ("c9", "place"))


class TestPushRound(unittest.TestCase):
    def test_kb_json_has_three_callbacks(self):
        from photo import review_push
        import json as _j
        kb = _j.loads(review_push._kb_json("xyz"))
        datas = [b["callback_data"] for row in kb["inline_keyboard"] for b in row]
        self.assertEqual(set(datas),
                         {"p:approve:xyz", "p:regen_place:xyz", "p:regen_photos:xyz"})

    def test_push_round_generates_and_sends_pending(self):
        from photo import review_push
        sent = {}
        chans = [{"name": "travel_ru", "niche": "travel", "review_push": True}]
        with mock.patch.object(review_push.flow, "channels", return_value=chans), \
             mock.patch.object(review_push.credit_meter, "can_run_batch", return_value=(True, {})), \
             mock.patch.object(review_push.flow, "generate_one", return_value="cid1"), \
             mock.patch.object(review_push.store, "get_post",
                               return_value={"content_id": "cid1", "niche": "travel", "status": "pending"}), \
             mock.patch.object(review_push, "_send_album",
                               side_effect=lambda token, chat, post: sent.setdefault("cid", post["content_id"]) or True), \
             mock.patch.object(review_push.cfg, "get",
                               side_effect=lambda k: {"tg_bot_token": "T", "tg_admin_id": "1"}.get(k)):
            out = review_push.push_round(c={})
        self.assertEqual(out["travel_ru"], "sent")
        self.assertEqual(sent["cid"], "cid1")

    def test_push_round_skips_when_not_pending(self):
        from photo import review_push
        chans = [{"name": "travel_ru", "niche": "travel", "review_push": True}]
        with mock.patch.object(review_push.flow, "channels", return_value=chans), \
             mock.patch.object(review_push.credit_meter, "can_run_batch", return_value=(True, {})), \
             mock.patch.object(review_push.flow, "generate_one", return_value="cid2"), \
             mock.patch.object(review_push.store, "get_post",
                               return_value={"content_id": "cid2", "niche": "travel", "status": "failed"}), \
             mock.patch.object(review_push, "_send_album", return_value=True) as snd, \
             mock.patch.object(review_push.cfg, "get",
                               side_effect=lambda k: {"tg_bot_token": "T", "tg_admin_id": "1"}.get(k)):
            out = review_push.push_round(c={})
        self.assertEqual(out["travel_ru"], "not_pending")
        snd.assert_not_called()
