import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cfg

os.environ["ZAVOD_CONTROL_PASSWORD"] = "secret123"
os.environ["ZAVOD_CONTROL_SECRET"] = "test-secret-key"

from fastapi.testclient import TestClient
from control import app as control_app
from control import store


class TestControlApp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        cfg.data_dir = lambda: self.tmp
        self.client = TestClient(control_app.app)

    def _login(self):
        self.client.post("/login", data={"password": "secret123"})

    def test_root_redirects_to_login_when_anon(self):
        r = self.client.get("/", follow_redirects=False)
        self.assertIn(r.status_code, (302, 307))
        self.assertIn("/login", r.headers["location"])

    def test_login_wrong_password(self):
        r = self.client.post("/login", data={"password": "nope"}, follow_redirects=False)
        self.assertEqual(r.status_code, 200)
        self.assertIn("неверный", r.text.lower())

    def test_login_then_dashboard(self):
        self._login()
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Каналы", r.text)

    def test_create_channel(self):
        self._login()
        r = self.client.post("/channels/save", data={
            "name": "memes_ru", "niche": "memes", "locale": "ru",
            "target_tg": "@memes", "vk_group_id": "", "vk_token": "",
            "mode": "auto", "posts_per_run": "2", "posts_per_day": "5",
            "enabled": "on",
        }, follow_redirects=False)
        self.assertIn(r.status_code, (302, 307))
        self.assertEqual(cfg.load_channels()[0]["name"], "memes_ru")

    def test_delete_channel(self):
        self._login()
        store.save_channels([{"name": "a", "niche": "x"}])
        self.client.post("/channels/delete", data={"name": "a"}, follow_redirects=False)
        self.assertEqual(cfg.load_channels(), [])

    def test_create_channel_validation_error(self):
        self._login()
        r = self.client.post("/channels/save", data={"name": "", "niche": "memes"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("name", r.text.lower())

    def test_create_niche(self):
        self._login()
        r = self.client.post("/niches/save", data={
            "id": "memes", "title": "Мемы", "prompt": "12 мемных тем", "active": "on",
        }, follow_redirects=False)
        self.assertIn(r.status_code, (302, 307))
        self.assertEqual(cfg.load_niches()[0]["id"], "memes")

    def test_niche_validation_error(self):
        self._login()
        r = self.client.post("/niches/save", data={"id": "memes", "prompt": ""})
        self.assertEqual(r.status_code, 200)
        self.assertIn("prompt", r.text.lower())


if __name__ == "__main__":
    unittest.main()
