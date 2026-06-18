# store.py — единая точка правды фото-завода на SQLite.
# Таблицы:
#   posts        — посты и их статусы (pending/approved/posted/rejected/failed)
#   post_targets — куда уже опубликовано (идемпотентность: один content_id+platform = одна запись)
#   topics       — использованные темы (дедуп, чтобы завод не повторялся)
#   spend        — траты на Flux по дням (для бюджет-киллсвитча)
#
# БД лежит ВНЕ OneDrive (%LOCALAPPDATA%\zavod\photo\photo.db) — чтобы синк не ломал базу
# и чтобы генератор и бот видели одно состояние. WAL — для двух процессов сразу.
import os, json, sqlite3, time, contextlib

import cfg

DATA_DIR = os.path.join(cfg.local_dir(), "photo")
DB_PATH = os.path.join(DATA_DIR, "photo.db")
MEDIA_DIR = os.path.join(DATA_DIR, "media")

STATUSES = ("pending", "approved", "posted", "rejected", "failed")

SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
    content_id  TEXT PRIMARY KEY,
    channel     TEXT NOT NULL,
    niche       TEXT NOT NULL,
    locale      TEXT NOT NULL DEFAULT 'ru',
    status      TEXT NOT NULL DEFAULT 'pending',
    topic       TEXT,
    title       TEXT,
    text        TEXT,
    image_path  TEXT,
    meta        TEXT,            -- произвольный JSON
    created_ts  INTEGER NOT NULL,
    updated_ts  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_posts_status ON posts(status);
CREATE INDEX IF NOT EXISTS idx_posts_channel ON posts(channel);

CREATE TABLE IF NOT EXISTS post_targets (
    content_id  TEXT NOT NULL,
    platform    TEXT NOT NULL,
    post_id     TEXT,
    link        TEXT,
    posted_ts   INTEGER NOT NULL,
    PRIMARY KEY (content_id, platform)
);

CREATE TABLE IF NOT EXISTS topics (
    niche      TEXT NOT NULL,
    locale     TEXT NOT NULL,
    norm       TEXT NOT NULL,    -- нормализованный ключ темы для дедупа
    topic      TEXT NOT NULL,    -- исходная формулировка
    created_ts INTEGER NOT NULL,
    PRIMARY KEY (niche, locale, norm)
);

CREATE TABLE IF NOT EXISTS spend (
    day    TEXT PRIMARY KEY,     -- YYYY-MM-DD (UTC)
    usd    REAL NOT NULL DEFAULT 0,
    images INTEGER NOT NULL DEFAULT 0
);

-- Дедуп-страж: сигнатуры УЖЕ опубликованных постов (перцеп-хэш картинки + шинглы текста)
CREATE TABLE IF NOT EXISTS content_sigs (
    content_id TEXT PRIMARY KEY,
    channel    TEXT NOT NULL,
    niche      TEXT NOT NULL,
    phash      INTEGER,          -- 64-битный dHash картинки (может быть NULL)
    text_sig   TEXT,             -- JSON-список шинглов текста
    created_ts INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sigs_channel ON content_sigs(channel, created_ts);
CREATE INDEX IF NOT EXISTS idx_sigs_niche ON content_sigs(niche, created_ts);

-- Credit Meter: по одной строке на вызов «мозга» (Agent SDK / Claude Code) для учёта расхода
CREATE TABLE IF NOT EXISTS ai_calls (
    id            INTEGER PRIMARY KEY,   -- rowid (без AUTOINCREMENT — меньше блокировок при двух писателях)
    ts            INTEGER NOT NULL,
    month         TEXT NOT NULL,   -- YYYY-MM (UTC)
    tag           TEXT,            -- где вызвали: topics/textgen/brain/...
    model         TEXT,
    input_tokens  INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd      REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_ai_calls_month ON ai_calls(month);

-- Видео-конвейер: очередь готовых клипов для капельной выдачи в Telegram
CREATE TABLE IF NOT EXISTS video_clips (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    clip_path   TEXT NOT NULL,
    source_id   TEXT,             -- id исходного YouTube-видео
    channel     TEXT,             -- @handle канала-источника
    caption     TEXT,             -- описание (заголовок+хэштеги)
    score       REAL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'pending',   -- pending | sent
    created_ts  INTEGER NOT NULL,
    created_day TEXT NOT NULL,     -- YYYY-MM-DD (UTC) — для дневного лимита нарезок
    sent_ts     INTEGER
);
CREATE INDEX IF NOT EXISTS idx_vclips_status ON video_clips(status, created_ts);

-- Видео-монитор: последнее увиденное видео по каждому каналу (чтобы не резать повторно)
CREATE TABLE IF NOT EXISTS video_seen (
    channel       TEXT PRIMARY KEY,
    last_video_id TEXT,
    updated_ts    INTEGER NOT NULL
);

-- Инбокс заявок: что юзер просит подключить/добавить/починить (пишет боту в TG) — для разработчика
CREATE TABLE IF NOT EXISTS requests (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         INTEGER NOT NULL,
    text       TEXT NOT NULL,     -- исходное сообщение
    summary    TEXT,              -- ёмкая формулировка задачи
    status     TEXT NOT NULL DEFAULT 'open'   -- open | done
);
CREATE INDEX IF NOT EXISTS idx_requests_status ON requests(status, id);
"""


def _now():
    return int(time.time())


@contextlib.contextmanager
def connect():
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(MEDIA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=30000;")
        conn.execute("PRAGMA foreign_keys=ON;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    with connect() as c:
        c.executescript(SCHEMA)
    return DB_PATH


# ---------- видео-клипы (очередь капельной выдачи) ----------
def add_video_clip(clip_path, source_id, channel, caption, score=0):
    with connect() as c:
        cur = c.execute(
            "INSERT INTO video_clips(clip_path,source_id,channel,caption,score,status,created_ts,created_day) "
            "VALUES(?,?,?,?,?, 'pending', ?, ?)",
            (clip_path, source_id, channel, caption, score, _now(),
             time.strftime("%Y-%m-%d", time.gmtime())))
        return cur.lastrowid


def next_pending_clip():
    with connect() as c:
        r = c.execute("SELECT * FROM video_clips WHERE status='pending' "
                      "ORDER BY created_ts ASC, id ASC LIMIT 1").fetchone()
    return dict(r) if r else None


def mark_clip_sent(clip_id):
    with connect() as c:
        c.execute("UPDATE video_clips SET status='sent', sent_ts=? WHERE id=?", (_now(), clip_id))


def list_video_clips(status=None, limit=999):
    with connect() as c:
        if status:
            rows = c.execute("SELECT * FROM video_clips WHERE status=? ORDER BY id DESC LIMIT ?",
                             (status, limit)).fetchall()
        else:
            rows = c.execute("SELECT * FROM video_clips ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def count_clips_made_today():
    today = time.strftime("%Y-%m-%d", time.gmtime())
    with connect() as c:
        return c.execute("SELECT COUNT(*) FROM video_clips WHERE created_day=?", (today,)).fetchone()[0]


# ---------- инбокс заявок (от юзера через бота) ----------
def add_request(text, summary=None):
    with connect() as c:
        cur = c.execute("INSERT INTO requests(ts,text,summary,status) VALUES(?,?,?, 'open')",
                        (_now(), (text or "").strip(), (summary or "").strip()))
        return cur.lastrowid


def list_requests(status="open", limit=50):
    with connect() as c:
        if status:
            rows = c.execute("SELECT * FROM requests WHERE status=? ORDER BY id DESC LIMIT ?",
                             (status, limit)).fetchall()
        else:
            rows = c.execute("SELECT * FROM requests ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def set_request_status(rid, status):
    with connect() as c:
        c.execute("UPDATE requests SET status=? WHERE id=?", (status, int(rid)))


# ---------- состояние видео-монитора ----------
def get_seen(channel):
    with connect() as c:
        r = c.execute("SELECT last_video_id FROM video_seen WHERE channel=?", (channel,)).fetchone()
    return r[0] if r else None


def set_seen(channel, video_id):
    with connect() as c:
        c.execute("INSERT INTO video_seen(channel,last_video_id,updated_ts) VALUES(?,?,?) "
                  "ON CONFLICT(channel) DO UPDATE SET last_video_id=excluded.last_video_id, "
                  "updated_ts=excluded.updated_ts",
                  (channel, video_id, _now()))


# ---------- посты ----------
def add_post(content_id, channel, niche, locale="ru", topic=None,
             title=None, text=None, image_path=None, meta=None, status="pending"):
    with connect() as c:
        c.execute(
            "INSERT OR REPLACE INTO posts(content_id,channel,niche,locale,status,topic,"
            "title,text,image_path,meta,created_ts,updated_ts) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (content_id, channel, niche, locale, status, topic, title, text, image_path,
             json.dumps(meta or {}, ensure_ascii=False), _now(), _now()))
    return content_id


def set_status(content_id, status):
    assert status in STATUSES, status
    with connect() as c:
        c.execute("UPDATE posts SET status=?, updated_ts=? WHERE content_id=?",
                  (status, _now(), content_id))


def update_post(content_id, **fields):
    if not fields:
        return
    if "meta" in fields and not isinstance(fields["meta"], str):
        fields["meta"] = json.dumps(fields["meta"], ensure_ascii=False)
    cols = ", ".join(f"{k}=?" for k in fields)
    vals = list(fields.values()) + [_now(), content_id]
    with connect() as c:
        c.execute(f"UPDATE posts SET {cols}, updated_ts=? WHERE content_id=?", vals)


def get_post(content_id):
    with connect() as c:
        row = c.execute("SELECT * FROM posts WHERE content_id=?", (content_id,)).fetchone()
    return dict(row) if row else None


def post_images(post):
    """Список фото поста: meta.images (альбом травел-ниши) или [image_path] (одиночный).
    Возвращает только существующие на диске файлы."""
    try:
        meta = json.loads(post.get("meta") or "{}")
    except Exception:
        meta = {}
    imgs = meta.get("images")
    if not (isinstance(imgs, list) and imgs):
        imgs = [post.get("image_path")] if post.get("image_path") else []
    return [p for p in imgs if p and os.path.exists(p)]


def list_posts(status=None, channel=None, limit=100):
    q = "SELECT * FROM posts"
    cond, args = [], []
    if status:
        cond.append("status=?"); args.append(status)
    if channel:
        cond.append("channel=?"); args.append(channel)
    if cond:
        q += " WHERE " + " AND ".join(cond)
    q += " ORDER BY created_ts ASC LIMIT ?"; args.append(limit)
    with connect() as c:
        return [dict(r) for r in c.execute(q, args).fetchall()]


# ---------- идемпотентность постинга ----------
def already_posted(content_id, platform):
    with connect() as c:
        row = c.execute(
            "SELECT 1 FROM post_targets WHERE content_id=? AND platform=?",
            (content_id, platform)).fetchone()
    return row is not None


def record_target(content_id, platform, post_id=None, link=None, mark_posted=True):
    """Записывает факт публикации И статус поста в ОДНОЙ транзакции — защита от дублей."""
    with connect() as c:
        c.execute(
            "INSERT OR IGNORE INTO post_targets(content_id,platform,post_id,link,posted_ts) "
            "VALUES(?,?,?,?,?)", (content_id, platform, post_id, link, _now()))
        if mark_posted:
            c.execute("UPDATE posts SET status='posted', updated_ts=? WHERE content_id=?",
                      (_now(), content_id))


def targets_of(content_id):
    with connect() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM post_targets WHERE content_id=?", (content_id,)).fetchall()]


# ---------- дедуп тем ----------
def topic_seen(niche, locale, norm):
    with connect() as c:
        row = c.execute(
            "SELECT 1 FROM topics WHERE niche=? AND locale=? AND norm=?",
            (niche, locale, norm)).fetchone()
    return row is not None


def add_topic(niche, locale, norm, topic):
    with connect() as c:
        c.execute(
            "INSERT OR IGNORE INTO topics(niche,locale,norm,topic,created_ts) VALUES(?,?,?,?,?)",
            (niche, locale, norm, topic, _now()))


def recent_topics(niche, locale, limit=200):
    with connect() as c:
        return [r["topic"] for r in c.execute(
            "SELECT topic FROM topics WHERE niche=? AND locale=? ORDER BY created_ts DESC LIMIT ?",
            (niche, locale, limit)).fetchall()]


# ---------- траты ----------
def add_spend(day, usd, images=1):
    with connect() as c:
        c.execute(
            "INSERT INTO spend(day,usd,images) VALUES(?,?,?) "
            "ON CONFLICT(day) DO UPDATE SET usd=usd+excluded.usd, images=images+excluded.images",
            (day, float(usd), int(images)))


def spend_on(day):
    with connect() as c:
        row = c.execute("SELECT usd,images FROM spend WHERE day=?", (day,)).fetchone()
    return (row["usd"], row["images"]) if row else (0.0, 0)


# ---------- Дедуп-страж: сигнатуры опубликованного контента ----------
# dHash беззнаковый 64-битный, а SQLite INTEGER знаковый — мапим в знаковый диапазон
# при записи и обратно при чтении, чтобы старший бит не вызывал OverflowError.
def _phash_to_db(ph):
    if ph is None:
        return None
    return ph - (1 << 64) if ph >= (1 << 63) else ph


def _phash_from_db(ph):
    if ph is None:
        return None
    return ph + (1 << 64) if ph < 0 else ph


def add_content_sig(content_id, channel, niche, phash=None, text_sig=None):
    sig = text_sig if isinstance(text_sig, str) else json.dumps(text_sig or [], ensure_ascii=False)
    with connect() as c:
        c.execute(
            "INSERT OR REPLACE INTO content_sigs(content_id,channel,niche,phash,text_sig,created_ts) "
            "VALUES(?,?,?,?,?,?)",
            (content_id, channel, niche, _phash_to_db(phash), sig, _now()))


def recent_content_sigs(channel=None, niche=None, limit=500):
    q = "SELECT content_id, channel, niche, phash, text_sig FROM content_sigs"
    cond, args = [], []
    if channel:
        cond.append("channel=?"); args.append(channel)
    if niche:
        cond.append("niche=?"); args.append(niche)
    if cond:
        q += " WHERE " + " AND ".join(cond)
    q += " ORDER BY created_ts DESC LIMIT ?"; args.append(limit)
    with connect() as c:
        rows = [dict(r) for r in c.execute(q, args).fetchall()]
    for r in rows:
        r["phash"] = _phash_from_db(r["phash"])
    return rows


# ---------- Credit Meter: учёт вызовов «мозга» ----------
def record_ai_call(month, tag=None, model=None, input_tokens=0, output_tokens=0, cost_usd=0.0):
    with connect() as c:
        c.execute(
            "INSERT INTO ai_calls(ts,month,tag,model,input_tokens,output_tokens,cost_usd) "
            "VALUES(?,?,?,?,?,?,?)",
            (_now(), month, tag, model, int(input_tokens or 0),
             int(output_tokens or 0), float(cost_usd or 0.0)))


def ai_usage_month(month):
    """(calls, input_tokens, output_tokens, cost_usd) за месяц YYYY-MM."""
    with connect() as c:
        row = c.execute(
            "SELECT COUNT(*) calls, COALESCE(SUM(input_tokens),0) inp, "
            "COALESCE(SUM(output_tokens),0) outp, COALESCE(SUM(cost_usd),0) cost "
            "FROM ai_calls WHERE month=?", (month,)).fetchone()
    return (row["calls"], row["inp"], row["outp"], row["cost"])


def ai_calls_recent(limit=500):
    with connect() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM ai_calls ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]


def count_posts_month(month, statuses=None):
    """Сколько постов создано в месяце YYYY-MM (UTC). statuses — опц. фильтр по статусу
    (для Credit Meter считаем только УСПЕШНЫЕ генерации, чтобы стоимость неудачных
    попыток размазывалась на них и оценка была консервативной)."""
    q = "SELECT COUNT(*) n FROM posts WHERE strftime('%Y-%m', created_ts, 'unixepoch')=?"
    args = [month]
    if statuses:
        q += " AND status IN (%s)" % ",".join("?" * len(statuses))
        args += list(statuses)
    with connect() as c:
        row = c.execute(q, args).fetchone()
    return row["n"]


# ---------- счётчики (для планировщика и дашборда) ----------
import calendar, time as _time


def _today_start_utc():
    t = _time.gmtime()
    return calendar.timegm((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, 0))


def count_by_status(status, channel=None):
    q = "SELECT COUNT(*) n FROM posts WHERE status=?"
    args = [status]
    if channel:
        q += " AND channel=?"; args.append(channel)
    with connect() as c:
        return c.execute(q, args).fetchone()["n"]


def count_status_today(status, channel=None):
    """Сколько постов в статусе `status` обновлено сегодня (UTC). channel — опц. фильтр."""
    q = "SELECT COUNT(*) n FROM posts WHERE status=? AND updated_ts>=?"
    args = [status, _today_start_utc()]
    if channel:
        q += " AND channel=?"; args.append(channel)
    with connect() as c:
        return c.execute(q, args).fetchone()["n"]


def count_posted_today(channel=None):
    return count_status_today("posted", channel)


if __name__ == "__main__":
    print("init:", init_db())
