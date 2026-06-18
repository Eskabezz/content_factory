import os, sys, json, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from photo import flow


class TestGenerateTravel(unittest.TestCase):
    def _common_mocks(self, photos):
        return [
            mock.patch.object(flow.topics, "next_topic",
                              return_value={"topic": "Санторини", "norm": "санторини"}),
            mock.patch.object(flow.textgen, "make_post",
                              return_value={"title": "Санторини",
                                            "caption": "🏛 Санторини · 📍 Греция\nфакты",
                                            "search_query": "Santorini Greece"}),
            mock.patch.object(flow.pexels, "fetch_photos", return_value=photos),
            mock.patch.object(flow.qa, "run", return_value=(True, [])),
            mock.patch.object(flow.dedup, "cfg_dedup", return_value={"enabled": False}),
        ]

    def test_generate_travel_stores_album(self):
        captured = {}

        def fake_add(content_id, **kw):
            captured.update(kw); captured["cid"] = content_id
            return content_id

        ch = {"name": "travel_ru", "niche": "travel", "locale": "ru"}
        ctx = self._common_mocks(["/m/0.jpg", "/m/1.jpg", "/m/2.jpg"])
        ctx.append(mock.patch.object(flow.store, "add_post", side_effect=fake_add))
        for p in ctx: p.start()
        try:
            flow.generate_one(ch, c={"photo": {}}, log=lambda *a: None)
        finally:
            for p in ctx: p.stop()

        self.assertEqual(captured["status"], "pending")
        self.assertEqual(captured["image_path"], "/m/0.jpg")
        self.assertEqual(captured["meta"]["images"], ["/m/0.jpg", "/m/1.jpg", "/m/2.jpg"])
        self.assertEqual(captured["niche"], "travel")

    def test_generate_travel_failed_when_no_photos(self):
        captured = {}
        ch = {"name": "travel_ru", "niche": "travel", "locale": "ru"}
        ctx = self._common_mocks([])  # фото не нашлись
        ctx.append(mock.patch.object(flow.store, "add_post",
                                     side_effect=lambda content_id, **kw: captured.update(kw)))
        for p in ctx: p.start()
        try:
            flow.generate_one(ch, c={"photo": {}}, log=lambda *a: None)
        finally:
            for p in ctx: p.stop()
        self.assertEqual(captured["status"], "failed")


class TestPublishAlbumRouting(unittest.TestCase):
    def test_publish_one_uses_album_publisher_for_multiple(self):
        post = {"content_id": "c1", "channel": "travel_ru", "image_path": "/m/0.jpg",
                "text": "подпись", "niche": "travel",
                "meta": json.dumps({"images": ["/m/0.jpg", "/m/1.jpg", "/m/2.jpg"]})}
        ch = {"name": "travel_ru", "niche": "travel", "platforms": ["vk"],
              "vk_group_id": "239652111", "vk_token": "t"}
        vk_album = mock.Mock(return_value={"post_id": 5, "link": "https://vk.com/wall-1_5"})

        with mock.patch.object(flow.store, "get_post", return_value=post), \
             mock.patch.object(flow, "channel_by_name", return_value=ch), \
             mock.patch.object(flow.store, "post_images",
                               return_value=["/m/0.jpg", "/m/1.jpg", "/m/2.jpg"]), \
             mock.patch.object(flow.store, "already_posted", return_value=False), \
             mock.patch.object(flow.store, "record_target"), \
             mock.patch.dict(flow.ALBUM_PUBLISHERS, {"vk": vk_album}), \
             mock.patch.object(flow.dedup, "remember"):
            res = flow.publish_one("c1", jitter=False, c={"photo": {}}, log=lambda *a: None)

        self.assertTrue(res["vk"]["ok"])
        vk_album.assert_called_once()
        args, kwargs = vk_album.call_args
        self.assertEqual(args[0], ["/m/0.jpg", "/m/1.jpg", "/m/2.jpg"])  # список фото
        self.assertEqual(kwargs["group_id"], "239652111")


if __name__ == "__main__":
    unittest.main()
