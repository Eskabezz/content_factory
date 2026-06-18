# stats.py — сборщик статистики фото-завода для дашборда.
# Снимает подписчиков каналов (TG/VK) и метрики постов (VK: просмотры/лайки/репосты)
# в собственные таблицы channel_snap / post_snap. summary() агрегирует «последний снап».
# Сеть может быть недоступна — collect() ловит ошибки по каждому каналу и не падает целиком.
import time

import requests
import cfg
from photo import store
from publish import _vk_call, _tg_chat


# ---------- свои таблицы ----------
SCHEMA = """
CREATE TABLE IF NOT EXISTS channel_snap (
    channel     TEXT NOT NULL,
    platform    TEXT NOT NULL,
    ts          INTEGER NOT NULL,
    subscribers INTEGER,
    PRIMARY KEY (channel, platform, ts)
);
CREATE TABLE IF NOT EXISTS post_snap (
    content_id TEXT NOT NULL,
    platform   TEXT NOT NULL,
    ts         INTEGER NOT NULL,
    views      INTEGER,
    likes      INTEGER,
    reposts    INTEGER,
    PRIMARY KEY (content_id, platform, ts)
);
"""


def init():
    """Создаёт таблицы статистики (идемпотентно)."""
    with store.connect() as c:
        c.executescript(SCHEMA)


def _channels(c):
    return (c.get("photo") or {}).get("channels") or []


def _vk_groups_by_id(resp):
    """groups.getById в v5.199 отдаёт {'groups': [...]}, в старых — голый список."""
    if isinstance(resp, dict):
        return resp.get("groups") or []
    return resp or []


# ---------- сбор ----------
def collect(c=None, log=print):
    c = c or cfg.load()
    tg_token = cfg.get("tg_bot_token")
    vk_token = cfg.get("vk_token")
    ts = int(time.time())

    for ch in _channels(c):
        name = ch.get("name")
        if not name:
            continue
        # --- TG подписчики ---
        try:
            target = ch.get("target_tg")
            if tg_token and target:
                chat = _tg_chat(target)
                r = requests.get(
                    f"https://api.telegram.org/bot{tg_token}/getChatMemberCount",
                    params={"chat_id": chat}, timeout=30).json()
                if not r.get("ok"):
                    raise RuntimeError(f"TG: {r.get('description')}")
                subs = int(r["result"])
                with store.connect() as conn:
                    conn.execute(
                        "INSERT OR REPLACE INTO channel_snap(channel,platform,ts,subscribers) "
                        "VALUES(?,?,?,?)", (name, "tg", ts, subs))
                log(f"[stats] {name} TG: {subs} подписчиков")
        except Exception as e:
            log(f"[stats] {name} TG ошибка: {e}")

        # --- VK подписчики ---
        gid = str(ch.get("vk_group_id") or "").lstrip("-")
        try:
            if vk_token and gid:
                resp = _vk_call("groups.getById", vk_token,
                                group_id=gid, fields="members_count")
                groups = _vk_groups_by_id(resp)
                subs = int(groups[0].get("members_count") or 0) if groups else 0
                with store.connect() as conn:
                    conn.execute(
                        "INSERT OR REPLACE INTO channel_snap(channel,platform,ts,subscribers) "
                        "VALUES(?,?,?,?)", (name, "vk", ts, subs))
                log(f"[stats] {name} VK: {subs} подписчиков")
        except Exception as e:
            log(f"[stats] {name} VK ошибка: {e}")

        # --- VK метрики постов ---
        try:
            if vk_token and gid:
                _collect_vk_posts(name, gid, vk_token, ts, log)
        except Exception as e:
            log(f"[stats] {name} VK посты ошибка: {e}")


def _collect_vk_posts(name, gid, vk_token, ts, log):
    """Собирает views/likes/reposts по vk-постам канала батчами до 100."""
    # content_id -> vk post_id
    pairs = []
    for post in store.list_posts(status="posted", channel=name, limit=10000):
        cid = post["content_id"]
        for t in store.targets_of(cid):
            if t.get("platform") == "vk" and t.get("post_id"):
                pairs.append((cid, str(t["post_id"])))
                break  # один vk-таргет на пост

    for i in range(0, len(pairs), 100):
        batch = pairs[i:i + 100]
        # ключ wall.getById: -<gid>_<post_id>
        posts_param = ",".join(f"-{gid}_{pid}" for _, pid in batch)
        by_key = {f"-{gid}_{pid}": cid for cid, pid in batch}
        resp = _vk_call("wall.getById", vk_token, posts=posts_param)
        items = resp.get("items") if isinstance(resp, dict) else resp  # v5.199 → {'items':[...]}
        for it in (items or []):
            key = f"{it.get('owner_id')}_{it.get('id')}"
            cid = by_key.get(key)
            if not cid:
                continue
            views = int((it.get("views") or {}).get("count") or 0)
            likes = int((it.get("likes") or {}).get("count") or 0)
            reposts = int((it.get("reposts") or {}).get("count") or 0)
            with store.connect() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO post_snap"
                    "(content_id,platform,ts,views,likes,reposts) VALUES(?,?,?,?,?,?)",
                    (cid, "vk", ts, views, likes, reposts))
        log(f"[stats] {name} VK посты: обработано {len(batch)}")


# ---------- агрегация для дашборда ----------
def _last_channel_subs(conn, channel, platform):
    """Подписчики из снапа с максимальным ts (или None)."""
    row = conn.execute(
        "SELECT subscribers FROM channel_snap WHERE channel=? AND platform=? "
        "ORDER BY ts DESC LIMIT 1", (channel, platform)).fetchone()
    return row["subscribers"] if row else None


def _last_post_metric(conn, content_id, field):
    """Последний (max ts) показатель поста; 0 если данных нет."""
    row = conn.execute(
        f"SELECT {field} AS v FROM post_snap WHERE content_id=? AND platform='vk' "
        "ORDER BY ts DESC LIMIT 1", (content_id,)).fetchone()
    return (row["v"] or 0) if row else 0


def summary(c=None):
    c = c or cfg.load()
    today = time.strftime("%Y-%m-%d", time.gmtime())
    usd, images = store.spend_on(today)

    out = {
        "updated_ts": int(time.time()),
        "spend_today_usd": usd,
        "images_today": images,
        "queue_pending": store.count_by_status("pending"),
        "channels": [],
    }

    with store.connect() as conn:
        for ch in _channels(c):
            name = ch.get("name")
            if not name:
                continue
            # последние vk-метрики по каждому посту канала
            views_total = likes_total = 0
            for post in store.list_posts(status="posted", channel=name, limit=10000):
                cid = post["content_id"]
                has_vk = any(t.get("platform") == "vk" and t.get("post_id")
                             for t in store.targets_of(cid))
                if not has_vk:
                    continue
                views_total += _last_post_metric(conn, cid, "views")
                likes_total += _last_post_metric(conn, cid, "likes")

            out["channels"].append({
                "name": name,
                "niche": ch.get("niche"),
                "tg_subscribers": _last_channel_subs(conn, name, "tg"),
                "vk_subscribers": _last_channel_subs(conn, name, "vk"),
                "posted_total": store.count_by_status("posted", name),
                "posted_today": store.count_posted_today(name),
                "vk_views_total": views_total,
                "vk_likes_total": likes_total,
            })
    return out


if __name__ == "__main__":
    init()
    try:
        collect()
    except Exception as e:
        print("collect: сеть/ошибка —", e)
    try:
        print(summary())
    except Exception as e:
        print("summary ошибка:", e)
