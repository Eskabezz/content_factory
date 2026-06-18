# Pinterest Publisher Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Свой паблишер в Pinterest: EN-травел-посты по расписанию приходят админу в TG на согласование (переиспользуя review-push), по `✅` публикуются пином на доску.

**Architecture:** Новый `publishers/pinterest.py` (пин из base64 файла через Pinterest API v5 + авто-рефреш токена) регистрируется в `PUBLISHERS`/`ALBUM_PUBLISHERS`; `flow.publish_one` получает pinterest-бранч (board_id/token из канала); новый канал `travel_en` с `review_push=true` едет на уже задеплоенном `zavod-travel-review.timer`. `cfg` получает `set_local` для персиста обновлённого токена.

**Tech Stack:** Python 3.11, `requests`, Pinterest API v5, SQLite, unittest.

**Запуск тестов:** из каталога `app/`. Windows-python: `C:\Users\YOU\AppData\Local\Programs\Python\Python311\python.exe`. Команды ниже как `python -m unittest …` подразумевают этот python из `app/`.

**Спека:** `docs/superpowers/specs/2026-06-18-pinterest-publisher-design.md`

## Карта файлов

- Modify: `app/cfg.py` — `set_local(**kv)` (персист в локальный config.json) + `import tempfile`.
- Modify: `app/control/store.py` — дефолты `pinterest_board_id`/`pinterest_token`; `_infer_platforms` разрешает+выводит `pinterest`.
- Create: `app/photo/publishers/pinterest.py` — `publish_photo`, `publish_album`, `_access_token`, `_create_pin`.
- Modify: `app/photo/publishers/__init__.py` — регистрация pinterest.
- Modify: `app/photo/flow.py` — `pinterest`-бранч в `publish_one`.
- Create: `app/photo/test_pinterest.py` — тесты паблишера.
- Create: `app/test_cfg_set_local.py` — тест `cfg.set_local`.
- Deploy-only (Task 6): `travel_en` в channels.json + pinterest-секреты в локальный config на VPS.

**Примечание:** `textgen` правок НЕ требует — `_prompt_travel(topic, locale)` уже принимает locale, при `locale="en"` мозг вернёт английскую подпись.

---

### Task 1: `cfg.set_local` — персист ключей в локальный config

**Files:**
- Modify: `app/cfg.py` (добавить `import tempfile`; функция `set_local`)
- Test: `app/test_cfg_set_local.py`

- [ ] **Step 1: Написать падающий тест**

Создать `app/test_cfg_set_local.py`:

```python
import os, sys, json, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cfg


class TestSetLocal(unittest.TestCase):
    def test_set_local_writes_and_merges(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "config.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"keep": "yes"}, f)
        with mock.patch.object(cfg, "LOCAL_CONFIG", path):
            cfg.set_local(pinterest_token="NEW")
            data = json.load(open(path, encoding="utf-8"))
        self.assertEqual(data["pinterest_token"], "NEW")
        self.assertEqual(data["keep"], "yes")   # существующие ключи сохранены
```

- [ ] **Step 2: Запустить — убедиться, что падает**

Run: `python -m unittest test_cfg_set_local -v`
Expected: FAIL (`AttributeError: module 'cfg' has no attribute 'set_local'`).

- [ ] **Step 3: Реализовать**

В `app/cfg.py` заменить строку импорта `import os, json` на:

```python
import os, json, tempfile
```

В конец `app/cfg.py` добавить:

```python
def set_local(**kv):
    """Записать ключи в локальный (секретный) config.json (вне OneDrive), слив с существующим.
    Для персиста обновлённых токенов (напр. pinterest_token после рефреша). Атомарно."""
    path = LOCAL_CONFIG
    cur = _read(path)
    cur.update(kv)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = json.dumps(cur, ensure_ascii=False, indent=2)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return cur
```

- [ ] **Step 4: Запустить — убедиться, что проходит**

Run: `python -m unittest test_cfg_set_local -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/cfg.py app/test_cfg_set_local.py
git commit -m "feat(cfg): set_local — атомарный персист ключей в локальный config (для рефреша токенов)"
```

---

### Task 2: Схема канала — поля pinterest + `_infer_platforms`

**Files:**
- Modify: `app/control/store.py` (`_CH_DEFAULTS`, `_infer_platforms`)
- Test: `app/photo/test_pinterest.py` (создаётся здесь, расширяется дальше)

- [ ] **Step 1: Написать падающий тест**

Создать `app/photo/test_pinterest.py`:

```python
import os, sys, unittest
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
```

- [ ] **Step 2: Запустить — убедиться, что падает**

Run: `python -m unittest photo.test_pinterest.TestChannelPinterest -v`
Expected: FAIL (pinterest-поля выбрасываются / `pinterest` не в platforms — фильтр режет).

- [ ] **Step 3: Реализовать**

В `app/control/store.py`, в `_CH_DEFAULTS`, добавить две строки (после `"review_push": False,`):

```python
    "pinterest_board_id": "",
    "pinterest_token": "",
```

Заменить тело `_infer_platforms` на:

```python
def _infer_platforms(ch, out):
    """Площадки публикации. Явный список — уважаем; иначе выводим из заполненных
    целей: tg при target_tg, vk при vk_group_id, pinterest при pinterest_board_id."""
    pf = ch.get("platforms")
    if isinstance(pf, list) and pf:
        return [p for p in pf if p in ("tg", "vk", "pinterest")]
    inferred = []
    if (out.get("target_tg") or "").strip():
        inferred.append("tg")
    if str(out.get("vk_group_id") or "").strip():
        inferred.append("vk")
    if str(out.get("pinterest_board_id") or "").strip():
        inferred.append("pinterest")
    return inferred
```

- [ ] **Step 4: Запустить — убедиться, что проходит**

Run: `python -m unittest photo.test_pinterest.TestChannelPinterest -v`
Expected: PASS (2 теста)

- [ ] **Step 5: Commit**

```bash
git add app/control/store.py app/photo/test_pinterest.py
git commit -m "feat(travel): поля канала pinterest_board_id/token + вывод платформы pinterest"
```

---

### Task 3: `publishers/pinterest.py` — `publish_photo` + рефреш токена

**Files:**
- Create: `app/photo/publishers/pinterest.py`
- Test: `app/photo/test_pinterest.py`

- [ ] **Step 1: Написать падающий тест**

В `app/photo/test_pinterest.py` добавить:

```python
import json, tempfile
from unittest import mock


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
```

- [ ] **Step 2: Запустить — убедиться, что падает**

Run: `python -m unittest photo.test_pinterest.TestPinterestPublish -v`
Expected: FAIL (`photo.publishers.pinterest` не существует).

- [ ] **Step 3: Реализовать `app/photo/publishers/pinterest.py`**

```python
# Публикация пина в Pinterest (API v5). Картинка уходит как base64 файла — хостинг не нужен.
# Нужны (в локальном config): pinterest_token (+ refresh_token/app_id/app_secret для авто-рефреша),
# pinterest_board_id (дефолтная доска). Возвращает {post_id, link}; при ошибке бросает RuntimeError.
import base64
import requests
import cfg

API = "https://api.pinterest.com/v5"


def _access_token(cfg_=None, force=False):
    """Access-токен Pinterest. При force (или отсутствии) — рефреш по refresh_token и персист."""
    cfg_ = cfg_ or cfg
    tok = cfg_.get("pinterest_token")
    if tok and not force:
        return tok
    rt = cfg_.get("pinterest_refresh_token")
    aid = cfg_.get("pinterest_app_id")
    sec = cfg_.get("pinterest_app_secret")
    if not (rt and aid and sec):
        if tok:
            return tok
        raise RuntimeError("Pinterest: нет pinterest_token и нечем рефрешить "
                           "(нужны pinterest_refresh_token/app_id/app_secret).")
    basic = base64.b64encode(f"{aid}:{sec}".encode()).decode()
    r = requests.post(f"{API}/oauth/token",
                      headers={"Authorization": f"Basic {basic}",
                               "Content-Type": "application/x-www-form-urlencoded"},
                      data={"grant_type": "refresh_token", "refresh_token": rt}, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"Pinterest refresh не вышел: {r.status_code} {r.text[:200]}")
    new = (r.json() or {}).get("access_token")
    if not new:
        raise RuntimeError(f"Pinterest refresh без access_token: {r.text[:200]}")
    cfg.set_local(pinterest_token=new)
    return new


def _create_pin(token, body, cfg_):
    """POST v5/pins. На 401 — один авто-рефреш токена и повтор. Возвращает JSON ответа."""
    def _do(t):
        return requests.post(f"{API}/pins",
                             headers={"Authorization": f"Bearer {t}",
                                      "Content-Type": "application/json"},
                             json=body, timeout=120)
    r = _do(token)
    if r.status_code == 401:
        token = _access_token(cfg_, force=True)
        r = _do(token)
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Pinterest pin не создан: {r.status_code} {r.text[:300]}")
    return r.json()


def publish_photo(image_path, caption, board_id=None, cfg_=None, draft=False,
                  token=None, title=None, link=None):
    """Создаёт пин из фото (base64). board_id — доска (канал или cfg pinterest_board_id).
    Возвращает {post_id, link}. draft=True — не публикует."""
    cfg_ = cfg_ or cfg
    board = board_id or cfg_.get("pinterest_board_id")
    if not board:
        raise RuntimeError("Pinterest: не задан board_id (pinterest_board_id у канала или в cfg).")
    if draft:
        return {"post_id": None, "link": "(черновик: пин не опубликован)"}
    tok = token or _access_token(cfg_)
    with open(image_path, "rb") as f:
        data_b64 = base64.b64encode(f.read()).decode()
    body = {
        "board_id": str(board),
        "description": (caption or "")[:800],
        "media_source": {"source_type": "image_base64",
                         "content_type": "image/jpeg", "data": data_b64},
    }
    if title:
        body["title"] = title[:100]
    if link:
        body["link"] = link
    res = _create_pin(tok, body, cfg_)
    pin_id = res.get("id")
    return {"post_id": pin_id, "link": f"https://www.pinterest.com/pin/{pin_id}/"}


def publish_album(image_paths, caption, **kw):
    """Pinterest = одна картинка на пин: пиним ПЕРВОЕ фото поста."""
    if not image_paths:
        raise RuntimeError("Pinterest: пустой список фото.")
    return publish_photo(image_paths[0], caption, **kw)
```

- [ ] **Step 4: Запустить — убедиться, что проходит**

Run: `python -m unittest photo.test_pinterest.TestPinterestPublish -v`
Expected: PASS (4 теста)

- [ ] **Step 5: Commit**

```bash
git add app/photo/publishers/pinterest.py app/photo/test_pinterest.py
git commit -m "feat(pinterest): паблишер пина (base64) + авто-рефреш токена на 401"
```

---

### Task 4: Регистрация pinterest в `publishers/__init__.py`

**Files:**
- Modify: `app/photo/publishers/__init__.py`
- Test: `app/photo/test_pinterest.py`

- [ ] **Step 1: Написать падающий тест**

В `app/photo/test_pinterest.py` добавить:

```python
class TestRegistration(unittest.TestCase):
    def test_pinterest_registered(self):
        from photo import publishers
        self.assertIn("pinterest", publishers.PUBLISHERS)
        self.assertIn("pinterest", publishers.ALBUM_PUBLISHERS)
        from photo.publishers import pinterest
        self.assertIs(publishers.PUBLISHERS["pinterest"], pinterest.publish_photo)
        self.assertIs(publishers.ALBUM_PUBLISHERS["pinterest"], pinterest.publish_album)
```

- [ ] **Step 2: Запустить — убедиться, что падает**

Run: `python -m unittest photo.test_pinterest.TestRegistration -v`
Expected: FAIL (`'pinterest' not in PUBLISHERS`).

- [ ] **Step 3: Реализовать**

В `app/photo/publishers/__init__.py`:
- добавить `pinterest` в импорт модулей рядом с `tg, vk` (например `from photo.publishers import tg, vk, pinterest` — повторить фактический стиль импорта в файле);
- в словарь `PUBLISHERS` добавить `"pinterest": pinterest.publish_photo`;
- в словарь `ALBUM_PUBLISHERS` добавить `"pinterest": pinterest.publish_album`.

Итоговые словари:

```python
PUBLISHERS = {"tg": tg.publish_photo, "vk": vk.publish_photo, "pinterest": pinterest.publish_photo}
ALBUM_PUBLISHERS = {"tg": tg.publish_album, "vk": vk.publish_album, "pinterest": pinterest.publish_album}
```

- [ ] **Step 4: Запустить — убедиться, что проходит**

Run: `python -m unittest photo.test_pinterest.TestRegistration -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/photo/publishers/__init__.py app/photo/test_pinterest.py
git commit -m "feat(pinterest): регистрация в PUBLISHERS/ALBUM_PUBLISHERS"
```

---

### Task 5: `flow.publish_one` — pinterest-бранч

**Files:**
- Modify: `app/photo/flow.py` (в `publish_one`, перед финальным `else:` на ~строке 406)
- Test: `app/photo/test_pinterest.py`

- [ ] **Step 1: Написать падающий тест**

В `app/photo/test_pinterest.py` добавить:

```python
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
            res = flow.publish_one("p1", draft=False, jitter=False, c={})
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
            res = flow.publish_one("p2", draft=False, jitter=False, c={})
        self.assertFalse(res["pinterest"]["ok"])
        self.assertIn("board", res["pinterest"]["error"].lower())
```

- [ ] **Step 2: Запустить — убедиться, что падает**

Run: `python -m unittest photo.test_pinterest.TestPublishOneRoutesPinterest -v`
Expected: FAIL (нет pinterest-ветки — пойдёт в `else`, вызовет publish_album с одиночным image / без board guard).

- [ ] **Step 3: Реализовать**

В `app/photo/flow.py`, в `publish_one`, ПЕРЕД финальным `else:` (который сейчас `res = pub(image, caption, cfg_=c, draft=draft)`), добавить ветку:

```python
            elif plat == "pinterest":
                board = ch.get("pinterest_board_id") or c.get("pinterest_board_id")
                if not board:
                    results[plat] = {"ok": False, "error":
                                     f"у канала '{ch['name']}' не задан pinterest_board_id — Pinterest пропущен"}
                    log(f"[flow] {content_id} → pinterest ПРОПУЩЕН: нет board_id у {ch['name']}")
                    continue
                if is_album:
                    res = pub(images, caption, board_id=ch.get("pinterest_board_id"),
                              token=ch.get("pinterest_token"), cfg_=c, draft=draft, title=post.get("title"))
                else:
                    res = pub(image, caption, board_id=ch.get("pinterest_board_id"),
                              token=ch.get("pinterest_token"), cfg_=c, draft=draft, title=post.get("title"))
```

(Ветка идёт между `elif plat == "vk":` … и финальным `else:`.)

- [ ] **Step 4: Запустить — убедиться, что проходит**

Run: `python -m unittest photo.test_pinterest.TestPublishOneRoutesPinterest -v`
Expected: PASS (2 теста)

- [ ] **Step 5: Прогнать весь photo-набор (регресс)**

Run: `python -m unittest discover -s photo -p "test_*.py"`
Expected: OK

- [ ] **Step 6: Commit**

```bash
git add app/photo/flow.py app/photo/test_pinterest.py
git commit -m "feat(pinterest): pinterest-ветка в publish_one (board_id/token из канала, альбом→первый пин)"
```

---

### Task 6: Деплой на VPS, пререквизиты и смоук — ⛔ НЕ НАЧИНАТЬ без подтверждения юзера и без его Pinterest-кред

**Files:** серверные операции по SSH + данные (channels.json, локальный config). Кода в репо нет.
Доступ: `ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213`.

**Пререквизиты (делает ЮЗЕР, без них дальше нельзя):**
1. Pinterest **бизнес-аккаунт** + приложение на developer.pinterest.com → `app_id`+`app_secret`.
2. OAuth со scope `pins:write, boards:read, user_accounts:read, pins:read` → `access_token` + `refresh_token`.
3. Создать доску → `board_id`.
4. Передать: `pinterest_token`, `pinterest_refresh_token`, `pinterest_app_id`, `pinterest_app_secret`, `pinterest_board_id`.

- [ ] **Step 1: Залить код на VPS**

```bash
git archive master:app | ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 "tar -x -C /opt/zavod/app && echo OK_TAR"
```

- [ ] **Step 2: Записать pinterest-секреты в локальный config на VPS**

```bash
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 'sudo -u zavod env HOME=/var/lib/zavod /opt/zavod/venv/bin/python -c "
import sys; sys.path.insert(0,\"/opt/zavod/app\")
import cfg
cfg.set_local(pinterest_token=\"<TOKEN>\", pinterest_refresh_token=\"<RT>\",
              pinterest_app_id=\"<AID>\", pinterest_app_secret=\"<SEC>\",
              pinterest_board_id=\"<BOARD>\")
print(\"pinterest secrets written\")
"'
```

- [ ] **Step 3: Добавить канал `travel_en` в channels.json на VPS**

```bash
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 'sudo -u zavod env HOME=/var/lib/zavod /opt/zavod/venv/bin/python -c "
import sys, json; sys.path.insert(0,\"/opt/zavod/app\")
import cfg
from control import store as cs
p = cfg.channels_path(); chs = json.load(open(p, encoding=\"utf-8\"))
if not any(c.get(\"name\")==\"travel_en\" for c in chs):
    chs.append(cs.validate_channel({\"name\":\"travel_en\",\"niche\":\"travel\",\"locale\":\"en\",
        \"platforms\":[\"pinterest\"],\"review_push\":True,\"pinterest_board_id\":\"<BOARD>\",
        \"posts_per_day\":3,\"enabled\":True}))
    cs._atomic_write_json(p, chs); print(\"travel_en added\")
else: print(\"travel_en exists\")
"'
```

- [ ] **Step 4: Перезапустить бота (публикация по `✅` идёт в процессе bot_photo — нужен новый код)**

```bash
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 'systemctl restart zavod-bot.service; sleep 2; systemctl is-active zavod-bot.service'
```
Expected: `active`. (Таймер `zavod-travel-review.timer` уже включён — новый канал `travel_en` он подхватит сам, отдельный юнит не нужен.)

- [ ] **Step 5: Смоук — ручной прогон пушера**

```bash
ssh -i C:/Users/YOU/.ssh/id_ed25519 root@107.189.20.213 'systemctl start zavod-travel-review.service; sleep 90; journalctl -u zavod-travel-review.service -n 40 --no-pager | cat'
```
Expected: в логе `[review_push] travel_en: sent (<cid>)`, и **в Telegram пришёл EN-травел-альбом с кнопками**. (Также придёт travel_ru — таймер обрабатывает оба review_push-канала.)

- [ ] **Step 6: Проверить публикацию по `✅`**

В Telegram нажать `✅ Подтвердить` под EN-travel-постом. Ожидание: ответ «pinterest: ✅ https://www.pinterest.com/pin/...», пин виден на доске. При ошибке токена — лог покажет рефреш; если рефреш не вышел — придёт алерт.

---

## Самопроверка плана

- **Покрытие спеки:** паблишер pinterest + base64 (Task 3); рефреш токена + персист (Task 1 `cfg.set_local` + Task 3 `_access_token`); регистрация (Task 4); канал travel_en + поля/инференс платформы (Task 2 + деплой Task 6); `publish_one` прокидывает board_id/token, альбом→первый пин (Task 5); EN-подписи — без кода (locale уже в `_prompt_travel`, отмечено в карте файлов); пререквизиты-чеклист (Task 6); деплой+смоук+проверка `✅` (Task 6). Threads/рецепты/монетизация — вне scope (спека, «Не-цели»).
- **Плейсхолдеры:** в коде их нет; `<TOKEN>/<BOARD>` в Task 6 — намеренные подстановки кред юзера на этапе деплоя (не код).
- **Согласованность имён:** `publish_photo`/`publish_album`/`_access_token`/`_create_pin` едины в Task 3/4/5/тестах; ключи `pinterest_board_id`/`pinterest_token`/`pinterest_refresh_token`/`pinterest_app_id`/`pinterest_app_secret` едины в cfg/store/publisher/flow/деплое; `cfg.set_local` определён в Task 1 и используется в Task 3/деплое; платформа-строка `"pinterest"` едина везде.
