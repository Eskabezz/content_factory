# Видео-автоконвейер: монитор → нарезка → описание → БД-очередь → капельная выдача 3×/день Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Автоматически отслеживать новые видео на заданных YouTube-каналах, нарезать их на вертикальные клипы с субтитрами и описанием, складывать в БД-очередь и 3×/день присылать юзеру в Telegram по одному клипу, удаляя его после отправки.

**Architecture:** Два systemd-таймера (как у фото-автопостинга): `zavod-video-monitor.timer` (раз в час) проверяет RSS каналов, и при наличии нового видео — в рамках дневного лимита — режет его существующим `pipeline.run`, регистрируя клипы в новой таблице `video_clips`. `zavod-video-drip.timer` (02:00/12:00/20:00 МСК) берёт следующий `pending`-клип (FIFO), шлёт админу в TG с описанием через bot-токен и удаляет файл. Описание генерит Claude по подписке (как мозг). Всё под юзером `zavod`, песочница как у autopost.

**Tech Stack:** Python 3.11 (venv `/opt/zavod/venv`), SQLite (`store.py`), yt-dlp (RSS + резолв @handle→channel_id), aiogram/requests (отправка в TG), systemd timers, Claude Code CLI по подписке (`brain._run_claude_code`).

---

## Зафиксированные решения (дефолты — юзер может поменять в config.json)

- **Каналы** (`config "video_channels"`): `@ExileShow @paradeevich @etokoval @satyrshow @Danila.Gorilla @misterkokoshka1 @pognalishow`.
- **Времена выдачи** (systemd `OnCalendar`, МСК=UTC+3): 02:00→`23:00 UTC`, 12:00→`09:00 UTC`, 20:00→`17:00 UTC`.
- **Throttle (ВАЖНО, защита боевого VPN):** монитор режет **не более `video_max_cuts_per_day` видео/сутки** (дефолт **1**) и только если в очереди `pending` **меньше `video_queue_high_watermark`** (дефолт **6**). Иначе пропускает (видео не теряется — отметится «виденным», но при желании можно расширить на «cut on demand»). Нарезка идёт с `nice` и одним видео за раз (никогда параллельно с другим cut).
- **Клипов на видео:** `video_clips_per_source` (дефолт **6**) — пайплайн зовётся с `n=6`, чтобы очередь не росла быстрее, чем выдача (3/день).
- **FIFO**: выдаём самый ранний `pending` (по `created_at`).
- **Описание клипа:** Claude по тексту момента → «цепляющий заголовок (1 строка) + 1–2 предложения + 3–5 хэштегов». Хранится в БД, идёт `caption` к `send_video` (обрезка до 1024 символов).
- **Удаление:** после успешной отправки — `os.remove(clip_path)` + статус `sent`. Файл исходника удаляется самим `pipeline` (уже сделано, `video_keep_source`).
- **Стоимость:** каждое авто-видео = расход Claude (выбор моментов + описания) — учитывается через существующий `credit_meter` тегом `video`. Дневной лимит нарезок ограничивает расход.

## Структура файлов

- **`app/photo/store.py`** (Modify): таблица `video_clips` + функции `add_video_clip`, `list_video_clips`, `next_pending_clip`, `mark_clip_sent`, `count_clips_made_today`; таблица/функции состояния монитора `video_seen` (`channel`,`last_video_id`) — `get_seen`/`set_seen`.
- **`app/video/caption.py`** (Create): `make_caption(text, log) -> str` — генерация описания через `brain._run_claude_code`.
- **`app/video/monitor.py`** (Create): резолв @handle→channel_id, чтение RSS, выбор новых видео, throttle, вызов `pipeline.run` + регистрация клипов с описаниями.
- **`app/video/drip.py`** (Create): взять следующий `pending`-клип → отправить админу в TG (`requests` sendVideo) → `mark_clip_sent` → удалить файл.
- **`app/video/__init__.py`** (Modify при необходимости).
- **Тесты:** `app/photo/test_video_clips_store.py`, `app/video/test_caption.py`, `app/video/test_monitor.py`, `app/video/test_drip.py`.
- **Сервер (вне репо):** `/etc/systemd/system/zavod-video-monitor.{service,timer}`, `zavod-video-drip.{service,timer}`, обёртки `/opt/zavod/run_video_monitor.sh`, `/opt/zavod/run_video_drip.sh` (PATH с `~/.local/bin:/usr/local/bin`).

---

### Task 1: Таблица video_clips + состояние монитора в store.py

**Files:**
- Modify: `app/photo/store.py`
- Test: `app/photo/test_video_clips_store.py`

- [ ] **Step 1: Написать падающий тест**

```python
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
        if os.path.exists(self.db): os.remove(self.db)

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

    def test_count_made_today(self):
        store.add_video_clip(clip_path="/a/1.mp4", source_id="V1", channel="@c", caption="c", score=0)
        self.assertGreaterEqual(store.count_clips_made_today(), 1)

    def test_seen_state(self):
        self.assertIsNone(store.get_seen("@c"))
        store.set_seen("@c", "VID123")
        self.assertEqual(store.get_seen("@c"), "VID123")
```

- [ ] **Step 2: Запустить — упадёт**

Run: `cd app && python -m unittest photo.test_video_clips_store -v`
Expected: FAIL/ERROR — нет `add_video_clip` и др.

- [ ] **Step 3: Реализация в store.py**

В `init_db()` добавить (рядом с `content_sigs`/`ai_calls`):
```python
    c.execute("""CREATE TABLE IF NOT EXISTS video_clips (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        clip_path TEXT NOT NULL, source_id TEXT, channel TEXT,
        caption TEXT, score REAL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'pending',
        created_at TEXT DEFAULT (datetime('now')),
        sent_at TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS video_seen (
        channel TEXT PRIMARY KEY, last_video_id TEXT, updated_at TEXT DEFAULT (datetime('now')))""")
```
Функции (повторяют стиль существующих, с `_conn()`):
```python
def add_video_clip(clip_path, source_id, channel, caption, score=0):
    with _conn() as cn:
        cur = cn.execute("INSERT INTO video_clips(clip_path,source_id,channel,caption,score) "
                         "VALUES(?,?,?,?,?)", (clip_path, source_id, channel, caption, score))
        return cur.lastrowid

def next_pending_clip():
    with _conn() as cn:
        cn.row_factory = __import__("sqlite3").Row
        r = cn.execute("SELECT * FROM video_clips WHERE status='pending' "
                       "ORDER BY created_at ASC, id ASC LIMIT 1").fetchone()
        return dict(r) if r else None

def mark_clip_sent(clip_id):
    with _conn() as cn:
        cn.execute("UPDATE video_clips SET status='sent', sent_at=datetime('now') WHERE id=?", (clip_id,))

def list_video_clips(status=None, limit=999):
    with _conn() as cn:
        cn.row_factory = __import__("sqlite3").Row
        if status:
            rows = cn.execute("SELECT * FROM video_clips WHERE status=? ORDER BY id DESC LIMIT ?",
                              (status, limit)).fetchall()
        else:
            rows = cn.execute("SELECT * FROM video_clips ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

def count_clips_made_today():
    with _conn() as cn:
        return cn.execute("SELECT COUNT(*) FROM video_clips WHERE date(created_at)=date('now')").fetchone()[0]

def get_seen(channel):
    with _conn() as cn:
        r = cn.execute("SELECT last_video_id FROM video_seen WHERE channel=?", (channel,)).fetchone()
        return r[0] if r else None

def set_seen(channel, video_id):
    with _conn() as cn:
        cn.execute("INSERT INTO video_seen(channel,last_video_id,updated_at) VALUES(?,?,datetime('now')) "
                   "ON CONFLICT(channel) DO UPDATE SET last_video_id=excluded.last_video_id, updated_at=datetime('now')",
                   (channel, video_id))
```
> ПРИМЕЧАНИЕ исполнителю: свериться с реальными именами в `store.py` (`_conn()`/`DB_PATH`/менеджер соединения) и подогнать под них; выше — ожидаемый стиль.

- [ ] **Step 4: Запустить — пройдёт**

Run: `cd app && python -m unittest photo.test_video_clips_store -v`
Expected: PASS (4 теста)

- [ ] **Step 5: Коммит**

```bash
git add app/photo/store.py app/photo/test_video_clips_store.py
git commit -m "feat(video): таблица video_clips + состояние монитора (video_seen)"
```

---

### Task 2: Генерация описания клипа (caption.py)

**Files:**
- Create: `app/video/caption.py`
- Test: `app/video/test_caption.py`

- [ ] **Step 1: Падающий тест** (мокаем claude, проверяем формат вызова и фоллбэк)

```python
import os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from video import caption

class CaptionTest(unittest.TestCase):
    def test_uses_claude_and_returns_text(self):
        with mock.patch.object(caption.brain, "_run_claude_code", return_value="Заголовок\nОписание #тег"):
            out = caption.make_caption("привет это тестовый момент")
        self.assertIn("Заголовок", out)

    def test_fallback_on_error(self):
        with mock.patch.object(caption.brain, "_run_claude_code", side_effect=RuntimeError("x")):
            out = caption.make_caption("текст момента про заброшку")
        self.assertTrue(out)  # не пусто — фоллбэк
        self.assertLessEqual(len(out), 1024)

    def test_truncates_to_1024(self):
        with mock.patch.object(caption.brain, "_run_claude_code", return_value="A"*5000):
            out = caption.make_caption("t")
        self.assertLessEqual(len(out), 1024)
```

- [ ] **Step 2: Запустить — упадёт**

Run: `cd app && python -m unittest video.test_caption -v`
Expected: FAIL — нет модуля/функции.

- [ ] **Step 3: Реализация `app/video/caption.py`**

```python
# caption.py — описание к видео-клипу через Claude по подписке.
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import brain

_PROMPT = ("Ты SMM. По расшифровке фрагмента ролика придумай подпись для вертикального клипа (Shorts/Reels):\n"
           "строка 1 — цепляющий заголовок-хук (без кавычек),\n"
           "далее 1-2 коротких предложения,\n"
           "в конце 3-5 хэштегов через пробел.\n"
           "Только текст подписи, без пояснений. Фрагмент:\n\n{text}")

def make_caption(text, log=print):
    text = (text or "").strip()[:4000]
    try:
        out = brain._run_claude_code(_PROMPT.format(text=text), model="sonnet", log=log, tag="video_caption")
        out = (out or "").strip()
        if out:
            return out[:1024]
    except Exception as e:
        log(f"[caption] фоллбэк ({e})")
    # фоллбэк: первая фраза + общий хэштег
    first = text.split(".")[0][:120] if text else "Смотри до конца"
    return (first + "\n\n#shorts #нарезка").strip()[:1024]
```
> Свериться с сигнатурой `brain._run_claude_code` (Task-источник: `brain.py:182`) — `(prompt, schema=None, model="sonnet", log, tag)`.

- [ ] **Step 4: Запустить — пройдёт**

Run: `cd app && python -m unittest video.test_caption -v`
Expected: PASS (3)

- [ ] **Step 5: Коммит**

```bash
git add app/video/caption.py app/video/test_caption.py
git commit -m "feat(video): генерация описания клипа через Claude (caption.py)"
```

---

### Task 3: Монитор каналов (monitor.py)

**Files:**
- Create: `app/video/monitor.py`
- Test: `app/video/test_monitor.py`

- [ ] **Step 1: Падающий тест** (чистые функции: парсинг RSS, выбор новых, throttle)

```python
import os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from video import monitor

RSS = '''<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015">
 <entry><yt:videoId>NEW1</yt:videoId><title>Новое</title></entry>
 <entry><yt:videoId>OLD0</yt:videoId><title>Старое</title></entry>
</feed>'''

class MonitorParseTest(unittest.TestCase):
    def test_parse_rss_returns_ids_in_order(self):
        items = monitor.parse_rss(RSS)
        self.assertEqual([i["id"] for i in items], ["NEW1", "OLD0"])

    def test_newest_video_id(self):
        self.assertEqual(monitor.newest_video_id(RSS), "NEW1")

    def test_should_cut_respects_caps(self):
        # очередь полна → нельзя
        self.assertFalse(monitor.should_cut(pending=6, made_today=0, max_cuts=1, high_watermark=6))
        # лимит нарезок исчерпан → нельзя
        self.assertFalse(monitor.should_cut(pending=0, made_today=1, max_cuts=1, high_watermark=6))
        # ок
        self.assertTrue(monitor.should_cut(pending=0, made_today=0, max_cuts=1, high_watermark=6))
```

- [ ] **Step 2: Запустить — упадёт**

Run: `cd app && python -m unittest video.test_monitor -v`
Expected: FAIL.

- [ ] **Step 3: Реализация `app/video/monitor.py`** (чистые функции + `run()`)

```python
# monitor.py — следит за YouTube-каналами (RSS), режет новые видео в очередь (с throttle).
import os, sys, re, subprocess
import xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cfg
from photo import store, credit_meter

_NS = {"yt": "http://www.youtube.com/xml/schemas/2015", "atom": "http://www.w3.org/2005/Atom"}

def parse_rss(xml_text):
    root = ET.fromstring(xml_text)
    out = []
    for e in root.findall("atom:entry", _NS):
        vid = e.find("yt:videoId", _NS)
        title = e.find("atom:title", _NS)
        if vid is not None:
            out.append({"id": vid.text, "title": title.text if title is not None else ""})
    return out

def newest_video_id(xml_text):
    items = parse_rss(xml_text)
    return items[0]["id"] if items else None

def should_cut(pending, made_today, max_cuts, high_watermark):
    return pending < high_watermark and made_today < max_cuts

def resolve_channel_id(handle, log=print):
    """@handle → channel_id (UC...). Через yt-dlp --print channel_id (1 объект)."""
    try:
        url = handle if handle.startswith("http") else f"https://www.youtube.com/{handle}"
        r = subprocess.run([sys.executable, "-m", "yt_dlp", "--skip-download", "--playlist-items", "1",
                            "--print", "%(channel_id)s", url],
                           capture_output=True, text=True, timeout=60)
        cid = (r.stdout or "").strip().splitlines()
        return cid[-1] if cid else None
    except Exception as e:
        log(f"[monitor] не резолвлю {handle}: {e}"); return None

def _fetch_rss(channel_id, log=print):
    import urllib.request
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.read().decode("utf-8", "replace")

def run(progress=lambda m, f=None: print(m, flush=True)):
    import pipeline, glob, json
    from video import caption
    c = cfg.load()
    channels = c.get("video_channels") or []
    max_cuts = int(c.get("video_max_cuts_per_day", 1))
    high = int(c.get("video_queue_high_watermark", 6))
    n_clips = int(c.get("video_clips_per_source", 6))
    made = store.count_clips_made_today()
    for handle in channels:
        pending = len(store.list_video_clips(status="pending"))
        if not should_cut(pending, made, max_cuts, high):
            progress(f"[monitor] стоп: pending={pending}, нарезано сегодня={made}"); break
        cid = resolve_channel_id(handle, log=progress)
        if not cid:
            continue
        try:
            newest = newest_video_id(_fetch_rss(cid, log=progress))
        except Exception as e:
            progress(f"[monitor] RSS {handle} ошибка: {e}"); continue
        if not newest or newest == store.get_seen(handle):
            continue
        url = f"https://www.youtube.com/watch?v={newest}"
        progress(f"[monitor] новое видео на {handle}: {newest} → режу {n_clips}")
        try:
            out_dir = pipeline.run(url, n=n_clips, progress=progress)
        except Exception as e:
            progress(f"[monitor] нарезка {handle} упала: {e}"); continue
        store.set_seen(handle, newest)
        sel = []
        try:
            sel = json.load(open(os.path.join(out_dir, "selected.json"), encoding="utf-8-sig"))
        except Exception:
            pass
        clips = sorted(p for p in glob.glob(os.path.join(out_dir, "*.mp4"))
                       if "_shorts" not in os.path.basename(p))
        for i, cpath in enumerate(clips):
            text = sel[i].get("text", "") if i < len(sel) else ""
            cap = caption.make_caption(text, log=progress)
            score = sel[i].get("score", 0) if i < len(sel) else 0
            store.add_video_clip(cpath, newest, handle, cap, score)
        made += 1
        progress(f"[monitor] {handle}: добавлено {len(clips)} клип(ов) в очередь")

if __name__ == "__main__":
    run()
```

- [ ] **Step 4: Запустить — пройдёт**

Run: `cd app && python -m unittest video.test_monitor -v`
Expected: PASS (3 чистых теста; `run()` проверяется на сервере вживую)

- [ ] **Step 5: Коммит**

```bash
git add app/video/monitor.py app/video/test_monitor.py
git commit -m "feat(video): монитор каналов (RSS) с нарезкой новых видео и throttle"
```

---

### Task 4: Капельная выдача в Telegram (drip.py)

**Files:**
- Create: `app/video/drip.py`
- Test: `app/video/test_drip.py`

- [ ] **Step 1: Падающий тест** (мокаем отправку и store; проверяем: берём pending → шлём → mark_sent → удаляем файл)

```python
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
             mock.patch.object(drip.store, "mark_clip_sent") as mk, \
             mock.patch.object(drip, "_tg_send_video", return_value=True) as snd:
            res = drip.send_one()
        self.assertEqual(res, "sent")
        snd.assert_called_once()
        mk.assert_called_once_with(7)
        self.assertFalse(os.path.exists(f.name))  # удалён после отправки

    def test_send_fail_keeps_file(self):
        f = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False); f.write(b"x"); f.close()
        clip = {"id": 8, "clip_path": f.name, "caption": "c", "channel": "@c"}
        try:
            with mock.patch.object(drip.store, "next_pending_clip", return_value=clip), \
                 mock.patch.object(drip.store, "mark_clip_sent") as mk, \
                 mock.patch.object(drip, "_tg_send_video", return_value=False):
                res = drip.send_one()
            self.assertEqual(res, "error")
            mk.assert_not_called()
            self.assertTrue(os.path.exists(f.name))  # НЕ удалён при ошибке
        finally:
            os.remove(f.name)
```

- [ ] **Step 2: Запустить — упадёт**

Run: `cd app && python -m unittest video.test_drip -v`
Expected: FAIL.

- [ ] **Step 3: Реализация `app/video/drip.py`**

```python
# drip.py — отправляет следующий pending видео-клип админу в TG, помечает sent, удаляет файл.
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests, cfg
from photo import store

def _tg_send_video(token, chat_id, path, caption):
    with open(path, "rb") as f:
        r = requests.post(f"https://api.telegram.org/bot{token}/sendVideo",
                          data={"chat_id": chat_id, "caption": (caption or "")[:1024]},
                          files={"video": (os.path.basename(path), f, "video/mp4")}, timeout=300)
    return r.status_code == 200 and r.json().get("ok") is True

def send_one(log=print):
    clip = store.next_pending_clip()
    if not clip:
        log("[drip] очередь пуста"); return "empty"
    token = cfg.get("tg_photo_bot_token") or cfg.get("tg_bot_token")
    chat = cfg.get("tg_admin_id")
    path = clip["clip_path"]
    if not (token and chat):
        log("[drip] нет токена/админа"); return "error"
    if not os.path.exists(path):       # файл пропал — закрываем запись, чтобы не залипла
        store.mark_clip_sent(clip["id"]); log("[drip] файла нет, пометил sent"); return "missing"
    ok = False
    try:
        ok = _tg_send_video(token, chat, path, clip.get("caption"))
    except Exception as e:
        log(f"[drip] отправка упала: {e}")
    if not ok:
        return "error"   # файл НЕ удаляем — повторим в следующее окно
    store.mark_clip_sent(clip["id"])
    try:
        os.remove(path)
    except OSError as e:
        log(f"[drip] не удалил {path}: {e}")
    log(f"[drip] отправлен клип id={clip['id']}")
    return "sent"

if __name__ == "__main__":
    print(send_one())
```

- [ ] **Step 4: Запустить — пройдёт**

Run: `cd app && python -m unittest video.test_drip -v`
Expected: PASS (3)

- [ ] **Step 5: Коммит**

```bash
git add app/video/drip.py app/video/test_drip.py
git commit -m "feat(video): капельная выдача клипа в Telegram + удаление после отправки"
```

---

### Task 5: Полный прогон тестов + деплой кода

- [ ] **Step 1:** `cd app && python -m unittest discover -s . -p "test_*.py"` — ожидать OK (74 + новые).
- [ ] **Step 2:** scp на сервер: `photo/store.py`, `video/caption.py`, `video/monitor.py`, `video/drip.py`; `chown zavod:zavod`.
- [ ] **Step 3:** конфиг сервера: добавить ключи `video_channels` (7 шт), `video_max_cuts_per_day:1`, `video_queue_high_watermark:6`, `video_clips_per_source:6` в секрет-конфиг (python-патч, как делали с `yt_cookies`).
- [ ] **Step 4:** `store.init_db()` под zavod — создаст `video_clips`/`video_seen` (CREATE IF NOT EXISTS).
- [ ] **Step 5:** Коммит (только если что-то правилось при деплое).

---

### Task 6: systemd-таймеры (монитор + выдача) — НА СЕРВЕРЕ

**Files (на сервере, root):** `run_video_monitor.sh`, `run_video_drip.sh`, `zavod-video-monitor.{service,timer}`, `zavod-video-drip.{service,timer}`.

- [ ] **Step 1:** обёртки (как `run_bot.sh`: HOME, PATH с `~/.local/bin:/usr/local/bin`, `unset ANTHROPIC_API_KEY`, cd app, `exec venv/bin/python -m video.monitor` / `-m video.drip`), `chmod 755`.
- [ ] **Step 2:** `*.service` — `Type=oneshot`, `User=zavod`, та же песочница, что у autopost (`ProtectSystem=strict`, `ReadWritePaths=/var/lib/zavod`, `Nice=15`, `MemoryMax=600M`, `OnFailure=zavod-alert@%n.service`).
- [ ] **Step 3:** `zavod-video-monitor.timer` — `OnCalendar=*:00` (раз в час) + `Persistent=true`.
- [ ] **Step 4:** `zavod-video-drip.timer` — `OnCalendar=*-*-* 23,09,17:00:00` (UTC = 02/12/20 МСК) + `Persistent=true`.
- [ ] **Step 5:** `systemctl daemon-reload && systemctl enable --now zavod-video-monitor.timer zavod-video-drip.timer`.

---

### Task 7: Боевая верификация (на сервере)

- [ ] **Step 1:** ручной прогон монитора: `sudo -u zavod env HOME=... PATH=... venv/bin/python -m video.monitor` → ожидать «новое видео … → режу», в БД появились pending-клипы с caption.
- [ ] **Step 2:** ручной прогон выдачи: `... -m video.drip` → в ТГ пришёл 1 клип с описанием, в БД статус `sent`, файл удалён.
- [ ] **Step 3:** проверить таймеры: `systemctl list-timers | grep zavod-video` — next совпадает (час / 23,09,17 UTC).
- [ ] **Step 4:** проверить диск/CPU и что VPN не задет (`free -m`, `uptime`, `systemctl is-active marzban` — read-only).
- [ ] **Step 5:** обновить `roadmap.md` (фича сделана, дефолты, как менять каналы/времена).

---

## Self-Review

- **Покрытие спеки:** монитор каналов (Task 3) ✓, авто-нарезка с throttle (Task 3) ✓, описание к клипу (Task 2) ✓, БД-очередь (Task 1) ✓, выдача 3×/день (Task 4+6) ✓, удаление после отправки (Task 4) ✓, удаление исходника (уже сделано в pipeline) ✓, «красивые места» — НЕ входит (отложено юзером) ✓.
- **Зависимости:** caption использует `brain._run_claude_code` (есть); monitor использует `pipeline.run` (есть, с cookies+Deno), `store` (Task 1); drip использует `store` (Task 1) + `requests` (есть в venv). Имена согласованы: `add_video_clip/next_pending_clip/mark_clip_sent/count_clips_made_today/get_seen/set_seen` — одинаковы во всех задачах.
- **Плейсхолдеры:** код приведён целиком; примечания «свериться со store.py/brain.py» — это сверка имён под реальный код, не плейсхолдеры логики.
- **Риски:** throttle (1 видео/сутки, watermark 6) защищает CPU боевого VPN и расход Claude; `nice 15`; выдача FIFO ≤ нарезки, очередь не растёт бесконтрольно.
