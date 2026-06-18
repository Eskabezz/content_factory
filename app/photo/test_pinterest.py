import os, sys, json, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from control import store as cstore


class TestChannelPinterest(unittest.TestCase):
    def test_pinterest_fields_kept_and_platform_inferred(self):
        ch = cstore.validate_channel({
            "name": "travel_en", "niche": "travel", "locale": "en",
            "pinterest_board_id": "12345", "pinterest_token": "TKN",
            "review_push": True,
        })
        self.assertEqual(ch["pinterest_board_id"], "12345")
        self.assertEqual(ch["pinterest_token"], "TKN")
        self.assertIn("pinterest", ch["platforms"])      # выведен из board_id

    def test_explicit_pinterest_platform_survives_filter(self):
        ch = cstore.validate_channel({
            "name": "t", "niche": "travel", "platforms": ["pinterest"],
            "pinterest_board_id": "9",
        })
        self.assertEqual(ch["platforms"], ["pinterest"])


def _img():
    fd, p = tempfile.mkstemp(suffix=".jpg")
    os.write(fd, b"\xff\xd8\xff\xe0jpegbytes"); os.close(fd)
    return p


class TestPinterestPublish(unittest.TestCase):
    def setUp(self):
        from photo.publishers import pinterest
        self.pin = pinterest

    def test_publish_photo_builds_v5_payload(self):
        captured = {}
        def fake_post(url, headers=None, json=None, timeout=None):
            captured["url"] = url; captured["headers"] = headers; captured["body"] = json
            return mock.Mock(status_code=201, json=lambda: {"id": "777"})
        with mock.patch.object(self.pin.requests, "post", side_effect=fake_post):
            res = self.pin.publish_photo(_img(), "Подпись", board_id="B1", token="TKN")
        self.assertTrue(captured["url"].endswith("/v5/pins"))
        self.assertEqual(captured["headers"]["Authorization"], "Bearer TKN")
        self.assertEqual(captured["body"]["board_id"], "B1")
        self.assertEqual(captured["body"]["media_source"]["source_type"], "image_base64")
        self.assertTrue(captured["body"]["media_source"]["data"])      # есть base64
        self.assertEqual(captured["body"]["description"], "Подпись")
        self.assertEqual(res["post_id"], "777")
        self.assertIn("777", res["link"])

    def test_draft_does_not_post(self):
        with mock.patch.object(self.pin.requests, "post") as p:
            res = self.pin.publish_photo(_img(), "x", board_id="B1", token="T", draft=True)
        p.assert_not_called()
        self.assertIsNone(res["post_id"])

    def test_missing_board_raises(self):
        with mock.patch.object(self.pin.cfg, "get", return_value=None):
            with self.assertRaises(RuntimeError):
                self.pin.publish_photo(_img(), "x", board_id=None, token="T")

    def test_401_refreshes_and_retries(self):
        calls = {"n": 0}
        def fake_post(url, headers=None, json=None, timeout=None):
            calls["n"] += 1
            code = 401 if calls["n"] == 1 else 201
            return mock.Mock(status_code=code, json=lambda: {"id": "9"}, text="unauth")
        with mock.patch.object(self.pin.requests, "post", side_effect=fake_post), \
             mock.patch.object(self.pin, "_access_token", return_value="FRESH") as at:
            res = self.pin.publish_photo(_img(), "x", board_id="B1", token="OLD")
        self.assertEqual(res["post_id"], "9")
        at.assert_called_with(mock.ANY, force=True)   # был форс-рефреш на 401


class TestAccessTokenPersistsViaModule(unittest.TestCase):
    """Regression: cfg_.set_local() would crash when cfg_ is a plain dict (from cfg.load()).
    _access_token must always call cfg.set_local (the module), not cfg_.set_local."""

    def setUp(self):
        from photo.publishers import pinterest
        self.pin = pinterest

    def test_refresh_calls_cfg_module_set_local_not_dict(self):
        """Simulate cfg_ being a plain dict (как возвращает cfg.load() в publish_one).
        Must call cfg.set_local, NOT cfg_.set_local — иначе AttributeError."""
        cfg_dict = {
            "pinterest_refresh_token": "RT", "pinterest_app_id": "AID",
            "pinterest_app_secret": "SEC", "pinterest_token": "",
        }
        # cfg_dict is a plain dict — has no set_local; calling cfg_.set_local would raise
        refresh_resp = mock.Mock(
            status_code=200,
            json=lambda: {"access_token": "NEW_TOKEN"},
        )
        with mock.patch.object(self.pin.requests, "post", return_value=refresh_resp), \
             mock.patch.object(self.pin.cfg, "set_local") as mock_set_local:
            tok = self.pin._access_token(cfg_=cfg_dict)
        self.assertEqual(tok, "NEW_TOKEN")
        mock_set_local.assert_called_once_with(pinterest_token="NEW_TOKEN")


class TestRegistration(unittest.TestCase):
    def test_pinterest_registered(self):
        from photo import publishers
        self.assertIn("pinterest", publishers.PUBLISHERS)
        self.assertIn("pinterest", publishers.ALBUM_PUBLISHERS)
        from photo.publishers import pinterest
        self.assertIs(publishers.PUBLISHERS["pinterest"], pinterest.publish_photo)
        self.assertIs(publishers.ALBUM_PUBLISHERS["pinterest"], pinterest.publish_album)


class TestPublishOneRoutesPinterest(unittest.TestCase):
    def test_album_goes_to_pinterest_with_board_and_token(self):
        from photo import flow
        post = {"content_id": "p1", "channel": "travel_en", "image_path": "/m/0.jpg",
                "text": "cap", "title": "Paris",
                "meta": '{"images": ["/m/0.jpg", "/m/1.jpg", "/m/2.jpg"]}'}
        ch = {"name": "travel_en", "platforms": ["pinterest"],
              "pinterest_board_id": "BID", "pinterest_token": "TK"}
        seen = {}
        def fake_album(image_paths, caption, **kw):
            seen["paths"] = image_paths; seen["kw"] = kw
            return {"post_id": "1", "link": "https://www.pinterest.com/pin/1/"}
        with mock.patch.object(flow, "channel_by_name", return_value=ch), \
             mock.patch.object(flow.store, "get_post", return_value=post), \
             mock.patch.object(flow.store, "post_images",
                               return_value=["/m/0.jpg", "/m/1.jpg", "/m/2.jpg"]), \
             mock.patch.object(flow.store, "already_posted", return_value=False), \
             mock.patch.object(flow.store, "record_target"), \
             mock.patch.dict(flow.ALBUM_PUBLISHERS, {"pinterest": fake_album}), \
             mock.patch.object(flow.time, "sleep"):
            res = flow.publish_one("p1", draft=False, jitter=False, c={},
                                   log=lambda *a: None)
        self.assertTrue(res["pinterest"]["ok"])
        self.assertEqual(seen["kw"]["board_id"], "BID")
        self.assertEqual(seen["kw"]["token"], "TK")
        self.assertEqual(seen["kw"]["title"], "Paris")

    def test_no_board_skips_pinterest(self):
        from photo import flow
        post = {"content_id": "p2", "channel": "travel_en", "image_path": "/m/0.jpg",
                "text": "cap", "title": "X", "meta": "{}"}
        ch = {"name": "travel_en", "platforms": ["pinterest"]}   # нет board_id
        with mock.patch.object(flow, "channel_by_name", return_value=ch), \
             mock.patch.object(flow.store, "get_post", return_value=post), \
             mock.patch.object(flow.store, "post_images", return_value=["/m/0.jpg"]), \
             mock.patch.object(flow.store, "already_posted", return_value=False), \
             mock.patch.object(flow.time, "sleep"):
            res = flow.publish_one("p2", draft=False, jitter=False, c={},
                                   log=lambda *a: None)
        self.assertFalse(res["pinterest"]["ok"])
        self.assertIn("board", res["pinterest"]["error"].lower())
