# test_regen.py — реролл по частям: text-only / image-only / all (без сети).
# Мокаем тяжёлые шаги (textgen/картинка/рендер/QA) фейками, проверяем ветвление.
import os, sys, json, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from photo import store, flow


class TestRegenParts(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        store.DATA_DIR = self.d
        store.DB_PATH = os.path.join(self.d, "photo.db")
        store.MEDIA_DIR = os.path.join(self.d, "media")
        store.init_db()
        # существующий фон на диске (чтобы text-only мог его переиспользовать)
        self.old_raw = os.path.join(self.d, "old_bg.png")
        open(self.old_raw, "wb").write(b"PNG-stub")
        store.add_post("c1", channel="psy_ru", niche="psychology", locale="ru",
                       topic="границы", title="Старый заголовок", text="старая подпись",
                       image_path=os.path.join(self.d, "old_card.png"),
                       meta={"image_prompt": "old prompt", "raw_image": self.old_raw,
                             "card_text": "старый текст карточки"}, status="pending")
        self.cfg = {"photo": {"dedup": {"enabled": False}, "channels": [
            {"name": "psy_ru", "niche": "psychology", "locale": "ru", "platforms": ["tg"]}]}}

        # фейки
        self.calls = {"textgen": 0, "gen_image": 0, "render": 0}
        self._orig = {}
        def fake_textgen(niche, topic, locale="ru", model=None, log=print):
            self.calls["textgen"] += 1
            return {"title": "НОВЫЙ заголовок", "caption": "новая подпись",
                    "card_text": "новый текст карточки", "image_prompt": "new prompt"}
        def fake_gen_image(cid, niche, post, c, log):
            self.calls["gen_image"] += 1
            p = os.path.join(self.d, f"{cid}_bg_new.png"); open(p, "wb").write(b"NEW"); return p
        def fake_render(cid, ch, niche, topic, post, raw_path, c, log):
            self.calls["render"] += 1
            self._last_render_raw = raw_path
            self._last_render_post = post
            p = os.path.join(self.d, f"{cid}_card.png"); open(p, "wb").write(b"CARD"); return p
        def fake_qa(*a, **k):
            return True, []
        for name, fake in [("make_post", fake_textgen)]:
            self._orig[("textgen", name)] = getattr(flow.textgen, name)
            setattr(flow.textgen, name, fake)
        self._orig["_gen_image"] = flow._gen_image; flow._gen_image = fake_gen_image
        self._orig["_render_card"] = flow._render_card; flow._render_card = fake_render
        self._orig["qa_run"] = flow.qa.run; flow.qa.run = fake_qa

    def tearDown(self):
        flow.textgen.make_post = self._orig[("textgen", "make_post")]
        flow._gen_image = self._orig["_gen_image"]
        flow._render_card = self._orig["_render_card"]
        flow.qa.run = self._orig["qa_run"]

    def _meta(self):
        return json.loads(store.get_post("c1")["meta"])

    def test_text_only_keeps_background(self):
        flow.regenerate("c1", what="text", c=self.cfg, log=lambda *a: None)
        self.assertEqual(self.calls["textgen"], 1)
        self.assertEqual(self.calls["gen_image"], 0)        # фон НЕ перегенерён
        self.assertEqual(self.calls["render"], 1)           # карточка перерисована
        self.assertEqual(self._last_render_raw, self.old_raw)  # на старом фоне
        p = store.get_post("c1")
        self.assertEqual(p["title"], "НОВЫЙ заголовок")     # текст обновлён
        self.assertEqual(self._meta()["raw_image"], self.old_raw)

    def test_image_only_keeps_text(self):
        flow.regenerate("c1", what="image", c=self.cfg, log=lambda *a: None)
        self.assertEqual(self.calls["textgen"], 0)          # текст НЕ перегенерён
        self.assertEqual(self.calls["gen_image"], 1)        # новый фон
        self.assertEqual(self.calls["render"], 1)
        p = store.get_post("c1")
        self.assertEqual(p["title"], "Старый заголовок")    # текст сохранён
        self.assertNotEqual(self._meta()["raw_image"], self.old_raw)

    def test_all_regenerates_both(self):
        flow.regenerate("c1", what="all", c=self.cfg, log=lambda *a: None)
        self.assertEqual(self.calls["textgen"], 1)
        self.assertEqual(self.calls["gen_image"], 1)
        p = store.get_post("c1")
        self.assertEqual(p["title"], "НОВЫЙ заголовок")

    def test_default_is_all(self):
        flow.regenerate("c1", c=self.cfg, log=lambda *a: None)
        self.assertEqual(self.calls["textgen"], 1)
        self.assertEqual(self.calls["gen_image"], 1)

    def test_preserves_unknown_meta_fields(self):
        # в meta был 'norm' — после реролла он не должен потеряться
        store.update_post("c1", meta={"image_prompt": "old prompt", "raw_image": self.old_raw,
                                      "card_text": "ткст", "norm": "borsch", "reused": True})
        flow.regenerate("c1", what="text", c=self.cfg, log=lambda *a: None)
        meta = self._meta()
        self.assertEqual(meta.get("norm"), "borsch")
        self.assertTrue(meta.get("reused"))

    def test_image_regen_without_prompt_raises_clear_error(self):
        store.update_post("c1", meta={"raw_image": self.old_raw, "card_text": "ткст"})  # нет image_prompt
        with self.assertRaises(RuntimeError) as ctx:
            flow.regenerate("c1", what="image", c=self.cfg, log=lambda *a: None)
        self.assertIn("image_prompt", str(ctx.exception))

    def test_travel_regen_place_picks_new_topic(self):
        # пост travel в очереди
        flow.store.add_post("t1", channel="travel_ru", niche="travel", locale="ru",
                            topic="Старое место",
                            title="Старое", text="старый текст",
                            image_path="/m/old0.jpg",
                            meta={"images": ["/m/old0.jpg"], "search_query": "old", "norm": "staroe mesto"},
                            status="pending")
        with mock.patch.object(flow, "channel_by_name",
                               return_value={"name": "travel_ru", "niche": "travel", "locale": "ru"}), \
             mock.patch.object(flow.topics, "next_topic",
                               return_value={"topic": "Новое место", "norm": "novoe mesto", "meta": {}}), \
             mock.patch.object(flow.textgen, "make_post",
                               return_value={"title": "Новое", "caption": "новый текст", "search_query": "new"}), \
             mock.patch.object(flow.pexels, "fetch_photos",
                               return_value=["/m/new0.jpg", "/m/new1.jpg", "/m/new2.jpg"]), \
             mock.patch.object(flow.qa, "run", return_value=(True, [])), \
             mock.patch.object(flow, "_dedup_eval", return_value=(None, None, None, "off")):
            flow.regenerate("t1", what="place", c={})
        p = flow.store.get_post("t1")
        self.assertEqual(p["topic"], "Новое место")     # тема сменилась
        self.assertEqual(p["text"], "новый текст")
        meta = json.loads(p["meta"])
        self.assertEqual(meta["images"], ["/m/new0.jpg", "/m/new1.jpg", "/m/new2.jpg"])
        self.assertEqual(p["status"], "pending")

    def test_travel_regen_photos_keeps_text_swaps_images(self):
        flow.store.add_post("t2", channel="travel_ru", niche="travel", locale="ru",
                            topic="Санторини",
                            title="Санторини", text="факты про Санторини",
                            image_path="/m/a0.jpg",
                            meta={"images": ["/m/a0.jpg", "/m/a1.jpg", "/m/a2.jpg"],
                                  "search_query": "Santorini Greece", "norm": "santorini"},
                            status="pending")
        with mock.patch.object(flow, "channel_by_name",
                               return_value={"name": "travel_ru", "niche": "travel", "locale": "ru"}), \
             mock.patch.object(flow.textgen, "make_post") as mk, \
             mock.patch.object(flow.pexels, "fetch_photos",
                               return_value=["/m/b0.jpg", "/m/b1.jpg", "/m/b2.jpg"]) as fp, \
             mock.patch.object(flow.qa, "run", return_value=(True, [])):
            flow.regenerate("t2", what="photos", c={})
        p = flow.store.get_post("t2")
        self.assertEqual(p["title"], "Санторини")          # текст НЕ тронут
        self.assertEqual(p["text"], "факты про Санторини")
        meta = json.loads(p["meta"])
        self.assertEqual(meta["images"], ["/m/b0.jpg", "/m/b1.jpg", "/m/b2.jpg"])   # фото заменены
        fp.assert_called_once()                            # фото перекачаны
        mk.assert_not_called()                             # текст НЕ перегенерён


if __name__ == "__main__":
    unittest.main(verbosity=2)
