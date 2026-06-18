# Travel Review Push — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** По расписанию (3×/день, слоты МСК) бот сам шлёт админу travel-пост на согласование с кнопками `✅ Подтвердить` / `🔁 Другое место` / `🔁 Другие фото`; подтверждение публикует в VK.

**Architecture:** Выделенный пушер `review_push.py` + systemd-таймер генерит один travel-пост и шлёт админу альбом с inline-кнопками сырым Telegram API; тапы ловит уже работающий процесс `bot_photo`. travel исключается из общего автопостера флагом канала `review_push`. Добавляются две travel-ветки `flow.regenerate` (`place`/`photos`).

**Tech Stack:** Python 3.11, aiogram (бот), `requests` (пушер), SQLite (`photo/store.py`), unittest, systemd (VPS).

**Запуск тестов:** из каталога `app/`. Windows-python: `C:\Users\YOU\AppData\Local\Programs\Python\Python311\python.exe`. В шагах ниже команды пишутся как `python -m unittest …` — подразумевается этот python, выполняемый из `app/`.

**Спека:** `docs/superpowers/specs/2026-06-18-travel-review-push-design.md`

## Карта файлов

- Создать: `app/photo/review_push.py` — пушер (`push_round`, отправка альбома + кнопок).
- Создать: `app/photo/test_review_push.py` — тесты пушера и клавиатуры.
- Создать: `deploy/zavod-travel-review.service`, `deploy/zavod-travel-review.timer`, `deploy/run_travel_review.sh`.
- Изменить: `app/photo/flow.py` — `generate_batch` пропускает `review_push`-каналы; `regenerate` travel-ветки `place`/`photos`.
- Изменить: `app/photo/bot_photo.py` — `_kb_travel`, `_kb_for`, `_send_post` по нише, `on_cb` ветки `regen_place`/`regen_photos`.
- Изменить: `app/control/store.py` — дефолт `review_push: False` в схеме канала.
- Изменить: `app/photo/test_regen.py` — тесты `place`/`photos`.
- Изменить: `app/photo/test_flow_channels_source.py` — тест пропуска `review_push` в `generate_batch`.

---

### Task 1: Флаг канала `review_push` — автопостер его пропускает

**Files:**
- Modify: `app/photo/flow.py` (функция `generate_batch`, ~строки 213-223)
- Modify: `app/control/store.py` (`_CH_DEFAULTS`)
- Test: `app/photo/test_flow_channels_source.py`

- [ ] **Step 1: Написать падающий тест**

В конец `app/photo/test_flow_channels_source.py` добавить (в подходящий тест-класс или новый):

```python
import unittest
from unittest import mock
from photo import flow


class TestGenerateBatchSkipsReviewPush(unittest.TestCase):
    def test_review_push_channel_skipped(self):
        chans = [
            {"name": "recipes_ru", "niche": "recipes", "posts_per_run": 1},
            {"name": "travel_ru", "niche": "travel", "posts_per_run": 1, "review_push": True},
        ]
        seen = []
        with mock.patch.object(flow, "channels", return_value=chans), \
             mock.patch.object(flow.budget, "is_enabled", return_value=True), \
             mock.patch.object(flow.budget, "max_per_run", return_value=10), \
             mock.patch.object(flow, "generate_one",
                               side_effect=lambda ch, c, log=print: seen.append(ch["name"]) or "id1"):
            flow.generate_batch(c={}, log=lambda *a, **k: None)
        self.assertIn("recipes_ru", seen)
        self.assertNotIn("travel_ru", seen)   # review_push-канал НЕ генерится автопостером
```

- [ ] **Step 2: Запустить тест — убедиться, что падает**

Run: `python -m unittest photo.test_flow_channels_source.TestGenerateBatchSkipsReviewPush -v`
Expected: FAIL (`travel_ru` попадает в `seen`, `assertNotIn` падает).

- [ ] **Step 3: Реализовать пропуск в `generate_batch`**

В `app/photo/flow.py`, в цикле `for ch in channels(c):` внутри `generate_batch`, первой строкой тела цикла добавить:

```python
    for ch in channels(c):
        if ch.get("review_push"):          # ведётся пушером review_push.py, не автопостером
            continue
        n = int(ch.get("posts_per_run", 1))
```

- [ ] **Step 4: Запустить тест — убедиться, что проходит**

Run: `python -m unittest photo.test_flow_channels_source.TestGenerateBatchSkipsReviewPush -v`
Expected: PASS

- [ ] **Step 5: Добавить дефолт в схему канала**

В `app/control/store.py` в словарь `_CH_DEFAULTS` добавить строку (рядом с прочими булевыми дефолтами):

```python
    "review_push": False,
```

- [ ] **Step 6: Прогнать весь photo-набор тестов (регресс)**

Run: `python -m unittest discover -s photo -p "test_*.py"`
Expected: OK (без падений).

- [ ] **Step 7: Commit**

```bash
git add app/photo/flow.py app/control/store.py app/photo/test_flow_channels_source.py
git commit -m "feat(travel): флаг канала review_push — автопостер пропускает такие каналы"
```

---

### Task 2: `flow.regenerate` — travel-ветка `what="place"` (другое место)

**Files:**
- Modify: `app/photo/flow.py` (функция `regenerate`, ~строки 261-301)
- Test: `app/photo/test_regen.py`

- [ ] **Step 1: Написать падающий тест**

В `app/photo/test_regen.py` добавить:

```python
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
```

Убедиться, что в начале `test_regen.py` есть `import json` и `from unittest import mock` (если нет — добавить).

- [ ] **Step 2: Запустить тест — убедиться, что падает**

Run: `python -m unittest photo.test_regen -v`
Expected: FAIL (`regenerate` не знает `what="place"` — упадёт на валидации `what` или тема не сменится).

- [ ] **Step 3: Реализовать**

В `app/photo/flow.py`:

(а) Расширить валидацию в начале `regenerate`:

```python
    if what not in ("all", "text", "image", "place", "photos"):
        raise ValueError(f"what должно быть all|text|image|place|photos, а не {what!r}")
```

(б) Заменить travel-блок (`if niche == "travel":` … `return content_id`) на:

```python
    # травел: place — другое место (свежая тема), photos — те же факты/текст + новые фото,
    # остальное (all/text/image) — то же место, новый текст + новые фото.
    if niche == "travel":
        if what == "place":
            t = topics.next_topic(niche, locale, log=log)
            topic = t["topic"]
            meta["norm"] = t.get("norm")
            store.update_post(content_id, topic=topic)
            log(f"[flow] travel regen place: новая тема = {topic}")

        if what == "photos":
            query = meta.get("search_query") or topic
            images = pexels.fetch_photos(query, content_id, n=3, c=c, log=log)
            if not images:
                store.update_post(content_id, status="failed", meta=meta)
                return content_id
            ok, issues = qa.run(images[0], expectation=f"travel: {topic}", card_text=None, cfg_=c, log=log)
            status = "pending" if ok else "failed"
            meta.update({"images": images, "qa_issues": issues})
            store.update_post(content_id, image_path=images[0], status=status, meta=meta)
            return content_id

        new = textgen.make_post(niche, topic, locale, log=log)
        query = new.get("search_query") or topic
        images = pexels.fetch_photos(query, content_id, n=3, c=c, log=log)
        caption = new.get("caption") or ""
        meta.update({"images": images, "search_query": query, "caption": caption})
        if not images:
            store.update_post(content_id, title=new.get("title"), text=caption,
                              image_path=None, status="failed", meta=meta)
            return content_id
        ok, issues = qa.run(images[0], expectation=f"travel: {topic}", card_text=None, cfg_=c, log=log)
        status = "pending" if ok else "failed"
        phash, sig, dup, mode = _dedup_eval(ch, niche, caption or topic, images[0], c, log)
        if dup and mode == "skip" and status == "pending":
            status = "rejected"
        meta.update({"qa_issues": issues, "phash": phash, "text_sig": sig, "dedup": dup})
        store.update_post(content_id, title=new.get("title"), text=caption,
                          image_path=images[0], status=status, meta=meta)
        return content_id
```

(`topics` уже импортирован в `flow.py` — используется в `generate_one`.)

- [ ] **Step 4: Запустить тест — убедиться, что проходит**

Run: `python -m unittest photo.test_regen.TestRegen.test_travel_regen_place_picks_new_topic -v`
Expected: PASS
(Если класс называется иначе — подставить фактическое имя тест-класса в `test_regen.py`.)

- [ ] **Step 5: Commit**

```bash
git add app/photo/flow.py app/photo/test_regen.py
git commit -m "feat(travel): regenerate what=place — другое место (свежая тема + текст + фото)"
```

---

### Task 3: `flow.regenerate` — travel-ветка `what="photos"` (другие фото)

**Files:**
- Modify: `app/photo/flow.py` (уже добавлена ветка в Task 2 — здесь только тест на сохранение текста)
- Test: `app/photo/test_regen.py`

- [ ] **Step 1: Написать падающий тест**

В `app/photo/test_regen.py` добавить:

```python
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
```

- [ ] **Step 2: Запустить тест — убедиться, что проходит (ветка уже есть из Task 2)**

Run: `python -m unittest photo.test_regen.TestRegen.test_travel_regen_photos_keeps_text_swaps_images -v`
Expected: PASS
(Ветка `what="photos"` реализована в Task 2; этот тест фиксирует контракт «текст сохранён, фото заменены».)

- [ ] **Step 3: Прогнать весь test_regen**

Run: `python -m unittest photo.test_regen -v`
Expected: OK (старые тесты `all/text/image` не сломаны).

- [ ] **Step 4: Commit**

```bash
git add app/photo/test_regen.py
git commit -m "test(travel): regenerate what=photos сохраняет текст, меняет только фото"
```

---

### Task 4: `bot_photo` — travel-клавиатура и выбор клавиатуры по нише

**Files:**
- Modify: `app/photo/bot_photo.py` (рядом с `_kb`, ~строки 26-33; и `_send_post`, ~строки 66-88)
- Test: `app/photo/test_review_push.py` (создаётся)

- [ ] **Step 1: Написать падающий тест**

Создать `app/photo/test_review_push.py`:

```python
import os, sys, unittest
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
```

- [ ] **Step 2: Запустить тест — убедиться, что падает**

Run: `python -m unittest photo.test_review_push.TestTravelKeyboard -v`
Expected: FAIL (`_kb_travel`/`_kb_for` не существуют).

- [ ] **Step 3: Реализовать**

В `app/photo/bot_photo.py` сразу после функции `_kb` добавить:

```python
def _kb_travel(cid: str) -> InlineKeyboardMarkup:
    """Клавиатура travel-поста: подтвердить или заменить (место/фото). Без «Отклонить»."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"p:approve:{cid}")],
        [InlineKeyboardButton(text="🔁 Другое место", callback_data=f"p:regen_place:{cid}"),
         InlineKeyboardButton(text="🔁 Другие фото", callback_data=f"p:regen_photos:{cid}")],
    ])


def _kb_for(post: dict) -> InlineKeyboardMarkup:
    """Клавиатура под пост по нише: travel → travel-кнопки, иначе общая."""
    cid = post["content_id"]
    return _kb_travel(cid) if post.get("niche") == "travel" else _kb(cid)
```

В `_send_post` заменить все три вызова `_kb(cid)` на `_kb_for(post)`:

```python
            await bot.send_message(chat_id, tail, reply_markup=_kb_for(post))
```
```python
            await bot.send_photo(chat_id, FSInputFile(imgs[0]), caption=full[:1024], reply_markup=_kb_for(post))
```
```python
            await bot.send_message(chat_id, full[:4000] + "\n\n⚠️ нет картинки", reply_markup=_kb_for(post))
```

- [ ] **Step 4: Запустить тест — убедиться, что проходит**

Run: `python -m unittest photo.test_review_push.TestTravelKeyboard -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/photo/bot_photo.py app/photo/test_review_push.py
git commit -m "feat(travel): travel-клавиатура бота (✅/🔁 место/🔁 фото) + выбор клавиатуры по нише"
```

---

### Task 5: `bot_photo.on_cb` — ветки `regen_place` / `regen_photos`

**Files:**
- Modify: `app/photo/bot_photo.py` (`on_cb`, ~строки 315-324)
- Test: `app/photo/test_review_push.py`

- [ ] **Step 1: Написать падающий тест**

В `app/photo/test_review_push.py` добавить:

```python
from unittest import mock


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
```

(Тест опирается на вынесенный хелпер `_regen_and_resend` — он же используется обработчиком; так логика тестируема без сборки aiogram-диспетчера.)

- [ ] **Step 2: Запустить тест — убедиться, что падает**

Run: `python -m unittest photo.test_review_push.TestOnCbTravelRegen -v`
Expected: FAIL (`_regen_and_resend` не существует).

- [ ] **Step 3: Реализовать**

В `app/photo/bot_photo.py` добавить модульную функцию (рядом с `_send_post`):

```python
async def _regen_and_resend(bot, chat_id, cid, what) -> None:
    """Перегенерировать пост (what) и переотправить превью. Используется кнопками 🔁."""
    await asyncio.to_thread(flow.regenerate, cid, what)
    fresh = store.get_post(cid)
    await bot.send_message(chat_id, f"🔁 Готово ({what}), новая версия:")
    await _send_post(bot, chat_id, fresh)
```

В `on_cb`, после существующего блока `elif action in ("regen", "regen_text", "regen_image"):`, добавить:

```python
        elif action in ("regen_place", "regen_photos"):
            what = {"regen_place": "place", "regen_photos": "photos"}[action]
            await cq.answer({"place": "Другое место…", "photos": "Другие фото…"}[what])
            try:
                await _regen_and_resend(bot, cq.message.chat.id, cid, what)
            except Exception as e:
                await cq.message.reply(f"Ошибка регенерации: {e}")
```

- [ ] **Step 4: Запустить тест — убедиться, что проходит**

Run: `python -m unittest photo.test_review_push.TestOnCbTravelRegen -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/photo/bot_photo.py app/photo/test_review_push.py
git commit -m "feat(travel): обработка кнопок regen_place/regen_photos в боте"
```

---

### Task 6: `review_push.py` — плановый пушер

**Files:**
- Create: `app/photo/review_push.py`
- Test: `app/photo/test_review_push.py`

- [ ] **Step 1: Написать падающий тест**

В `app/photo/test_review_push.py` добавить:

```python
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
```

- [ ] **Step 2: Запустить тест — убедиться, что падает**

Run: `python -m unittest photo.test_review_push.TestPushRound -v`
Expected: FAIL (`photo.review_push` не существует).

- [ ] **Step 3: Реализовать `app/photo/review_push.py`**

```python
# review_push.py — плановый пуш постов из review-каналов админу в Telegram с кнопками.
# Для каждого канала с флагом review_push=true: генерит один пост и шлёт админу альбом +
# кнопки (✅ Подтвердить / 🔁 Другое место / 🔁 Другие фото). Тапы ловит постоянно живущий
# процесс bot_photo (обработчики p:approve / p:regen_place / p:regen_photos).
import os, sys, json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cfg
from photo import flow, store, credit_meter


def _api(token, method, data=None, files=None):
    """POST в Telegram Bot API. True при ok."""
    import requests
    r = requests.post(f"https://api.telegram.org/bot{token}/{method}",
                      data=data, files=files, timeout=120)
    try:
        return r.status_code == 200 and r.json().get("ok") is True
    except Exception:
        return False


def _kb_json(cid):
    """JSON inline-клавиатуры travel-поста (те же callback_data, что у бота)."""
    return json.dumps({"inline_keyboard": [
        [{"text": "✅ Подтвердить", "callback_data": f"p:approve:{cid}"}],
        [{"text": "🔁 Другое место", "callback_data": f"p:regen_place:{cid}"},
         {"text": "🔁 Другие фото", "callback_data": f"p:regen_photos:{cid}"}],
    ]}, ensure_ascii=False)


def _send_album(token, chat, post):
    """Шлёт альбом (sendMediaGroup) + сообщение с кнопками. True при успехе."""
    cid = post["content_id"]
    imgs = store.post_images(post)
    full = post.get("text") or ""
    if not imgs:
        return False
    handles, media, files = [], [], {}
    try:
        for i, p in enumerate(imgs[:10]):
            fh = open(p, "rb")
            handles.append(fh)
            key = f"photo{i}"
            m = {"type": "photo", "media": f"attach://{key}"}
            if i == 0:
                m["caption"] = full[:1024]
            media.append(m)
            files[key] = fh
        if not _api(token, "sendMediaGroup",
                    data={"chat_id": chat, "media": json.dumps(media, ensure_ascii=False)},
                    files=files):
            return False
    finally:
        for fh in handles:
            try:
                fh.close()
            except Exception:
                pass
    tail = ("Полная подпись:\n\n" + full[:4000]) if len(full) > 1024 else "👆 Альбом выше"
    return _api(token, "sendMessage",
                data={"chat_id": chat, "text": tail, "reply_markup": _kb_json(cid)})


def push_round(c=None, log=print):
    """Для каждого review_push-канала: генерит один пост и шлёт админу на согласование.
    Возвращает {channel: status}, где status ∈ sent|send_error|gen_error|not_pending|credit_stop."""
    c = c or cfg.load()
    token = cfg.get("tg_photo_bot_token") or cfg.get("tg_bot_token")
    chat = cfg.get("tg_admin_id")
    if not token or not chat:
        log("[review_push] нет tg_bot_token/tg_admin_id — пропуск")
        return {}
    out = {}
    for ch in flow.channels(c):
        if not ch.get("review_push"):
            continue
        name = ch["name"]
        ok_credit, _ci = credit_meter.can_run_batch(1)
        if not ok_credit:
            log(f"[review_push] {name}: мягкий стоп Credit Meter — пропуск")
            out[name] = "credit_stop"
            continue
        try:
            cid = flow.generate_one(ch, c, log=log)
        except Exception as e:
            log(f"[review_push] {name}: генерация упала: {e}")
            out[name] = "gen_error"
            continue
        post = store.get_post(cid)
        if not post or post.get("status") != "pending":
            log(f"[review_push] {name}: пост {cid} не pending ({post and post.get('status')}) — не шлю")
            out[name] = "not_pending"
            continue
        out[name] = "sent" if _send_album(token, chat, post) else "send_error"
        log(f"[review_push] {name}: {out[name]} ({cid})")
    return out


def main():
    store.init_db()
    res = push_round()
    print("[review_push]", res)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Запустить тесты — убедиться, что проходят**

Run: `python -m unittest photo.test_review_push.TestPushRound -v`
Expected: PASS (3 теста).

- [ ] **Step 5: Прогнать весь photo-набор (регресс)**

Run: `python -m unittest discover -s photo -p "test_*.py"`
Expected: OK

- [ ] **Step 6: Commit**

```bash
git add app/photo/review_push.py app/photo/test_review_push.py
git commit -m "feat(travel): пушер review_push.py — генерит пост и шлёт админу с кнопками"
```

---

### Task 7: systemd-юниты и обёртка (deploy/)

**Files:**
- Create: `deploy/run_travel_review.sh`
- Create: `deploy/zavod-travel-review.service`
- Create: `deploy/zavod-travel-review.timer`

- [ ] **Step 1: Создать обёртку `deploy/run_travel_review.sh`**

```bash
#!/usr/bin/env bash
# Обёртка travel-review пушера. PATH с ~/.local/bin — иначе claude не найдётся
# (генерация дёргает мозг по подписке).
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
cd /opt/zavod/app || exit 1
exec /opt/zavod/venv/bin/python -m photo.review_push
```

- [ ] **Step 2: Создать `deploy/zavod-travel-review.service`**

```ini
[Unit]
Description=Zavod travel review push (generate one travel post, DM to admin with buttons)
After=network.target
OnFailure=zavod-alert@%n.service

[Service]
Type=oneshot
User=zavod
WorkingDirectory=/opt/zavod/app
Environment=HOME=/var/lib/zavod
Environment=PATH=/var/lib/zavod/.local/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=/opt/zavod/run_travel_review.sh
TimeoutStartSec=900
```

- [ ] **Step 3: Создать `deploy/zavod-travel-review.timer`**

```ini
[Unit]
Description=Zavod travel review schedule (3x/day MSK: 10:00 / 15:00 / 20:00)

[Timer]
OnCalendar=*-*-* 10:00 Europe/Moscow
OnCalendar=*-*-* 15:00 Europe/Moscow
OnCalendar=*-*-* 20:00 Europe/Moscow
Persistent=true

[Install]
WantedBy=timers.target
```

- [ ] **Step 4: Commit**

```bash
git add deploy/run_travel_review.sh deploy/zavod-travel-review.service deploy/zavod-travel-review.timer
git commit -m "feat(travel): systemd-юниты travel-review (сервис+таймер 3x/день) и обёртка"
```

---

### Task 8: Деплой на VPS и приёмочный смоук

**Files:** только серверные операции по SSH (ничего в репо).
Доступ: `ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213`.

- [ ] **Step 1: Залить обновлённый код в `/opt/zavod/app`**

С локальной машины (из каталога репо), LF-перенос как раньше:

```bash
git archive master:app | ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 "tar -x -C /opt/zavod/app"
```

- [ ] **Step 2: Включить `review_push` у travel_ru в channels.json на VPS**

```bash
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 \
 'sudo -u zavod env HOME=/var/lib/zavod /opt/zavod/venv/bin/python -c "
import sys,json; sys.path.insert(0,\"/opt/zavod/app\")
import cfg
from photo import store as _s  # noqa
p=cfg.channels_path()
chs=json.load(open(p,encoding=\"utf-8\"))
for ch in chs:
    if ch.get(\"name\")==\"travel_ru\": ch[\"review_push\"]=True
json.dump(chs, open(p,\"w\",encoding=\"utf-8\"), ensure_ascii=False, indent=2)
print(\"review_push выставлен для travel_ru\")
"'
```

Если `cfg.channels_path()` отсутствует — путь `/var/lib/zavod/.local/share/zavod/channels.json` (правится тем же скриптом с явным путём).

- [ ] **Step 3: Установить обёртку и юниты на VPS**

```bash
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 '
install -m 755 /opt/zavod/app/../deploy/run_travel_review.sh /opt/zavod/run_travel_review.sh 2>/dev/null || \
  scp_note="залить deploy/* отдельно";
cp /opt/zavod/app/deploy/zavod-travel-review.* /etc/systemd/system/ 2>/dev/null;
ls -la /opt/zavod/run_travel_review.sh /etc/systemd/system/zavod-travel-review.* 2>&1'
```

Примечание: `deploy/` не входит в `git archive master:app` (он берёт только `app/`). Залить `deploy/`-файлы отдельно:

```bash
scp -i C:/Users/YOU/.ssh/id_ed25519 deploy/run_travel_review.sh root@107.189.20.213:/opt/zavod/run_travel_review.sh
scp -i C:/Users/YOU/.ssh/id_ed25519 deploy/zavod-travel-review.service deploy/zavod-travel-review.timer root@107.189.20.213:/etc/systemd/system/
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 'chmod 755 /opt/zavod/run_travel_review.sh'
```

- [ ] **Step 4: Включить таймер**

```bash
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 '
systemctl daemon-reload
systemctl enable --now zavod-travel-review.timer
systemctl list-timers zavod-travel-review.timer --no-pager'
```
Expected: таймер `active`, NEXT — ближайший из 10/15/20 МСК.

- [ ] **Step 5: Приёмочный смоук — ручной прогон один раз**

```bash
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 'systemctl start zavod-travel-review.service; sleep 3; journalctl -u zavod-travel-review.service -n 30 --no-pager | cat'
```
Expected: в логе `[review_push] travel_ru: sent (<cid>)`, и **в Telegram админу пришёл альбом из 3 фото + сообщение с кнопками ✅ Подтвердить / 🔁 Другое место / 🔁 Другие фото**.

- [ ] **Step 6: Проверить кнопки вручную в Telegram**

- Нажать `🔁 Другое место` → придёт новая версия с ДРУГИМ местом.
- Нажать `🔁 Другие фото` → та же подпись, другие 3 фото.
- Нажать `✅ Подтвердить` → ответ «Результат публикации: vk: ✅ <ссылка>», пост виден в VK-группе 239652111.

- [ ] **Step 7: Проверить, что автопостер больше НЕ плодит travel-дубли**

```bash
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 'journalctl -u zavod-autopost.service --since "today" --no-pager | grep -i travel | cat; echo "(travel в autopost быть НЕ должно)"'
```
Expected: автопостер travel не генерит (флаг `review_push` его пропускает).

---

## Самопроверка плана

- **Покрытие спеки:** флаг `review_push` + пропуск в autopost (Task 1); `regenerate` place/photos (Tasks 2-3); travel-клавиатура + выбор по нише (Task 4); `on_cb` place/photos (Task 5); `review_push.py` пушер с Credit Meter и альбомом (Task 6); systemd-юниты + обёртка с PATH (Task 7); деплой, флаг на VPS, смоук, проверка отсутствия дублей (Task 8). Публикация в VK — через существующий `p:approve`/`publish_one` (проверяется в Task 8 Step 6). Все разделы спеки покрыты.
- **Плейсхолдеры:** нет «TBD/TODO»; весь код приведён целиком.
- **Согласованность типов/имён:** callback_data едины во всех задачах (`p:approve` / `p:regen_place` / `p:regen_photos`); `what` значения `place`/`photos` совпадают в `regenerate` (Task 2), маппинге `on_cb` (Task 5) и тестах; `_kb_for`/`_kb_travel`/`_regen_and_resend`/`push_round`/`_send_album`/`_kb_json` названы одинаково в реализации и тестах.
