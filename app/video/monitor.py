# monitor.py — следит за YouTube-каналами (RSS) и режет НОВЫЕ видео в очередь (с throttle).
# Запуск по systemd-таймеру раз в час. Throttle защищает CPU боевого сервера и расход Claude.
import os, sys, re, urllib.request
import xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cfg
from photo import store, notify


def _alert_once(key, msg, min_gap_h=6, log=print):
    """TG-алерт админу не чаще раза в min_gap_h часов (троттлинг через файл-метку в DATA_DIR),
    чтобы ежечасный монитор не спамил одним и тем же. Возвращает True, если отправил."""
    import time
    mark = os.path.join(store.DATA_DIR, f"_alert_{key}.ts")
    try:
        last = float(open(mark).read().strip()) if os.path.exists(mark) else 0.0
    except Exception:
        last = 0.0
    if time.time() - last < min_gap_h * 3600:
        return False
    ok = notify.notify(msg, log=log)
    try:
        os.makedirs(store.DATA_DIR, exist_ok=True)
        open(mark, "w").write(str(time.time()))
    except Exception:
        pass
    return ok

_NS = {"yt": "http://www.youtube.com/xml/schemas/2015", "atom": "http://www.w3.org/2005/Atom"}


def parse_rss(xml_text):
    """[{id,title}, ...] из YouTube channel RSS (новые сверху)."""
    root = ET.fromstring(xml_text)
    out = []
    for e in root.findall("atom:entry", _NS):
        vid = e.find("yt:videoId", _NS)
        title = e.find("atom:title", _NS)
        if vid is not None and vid.text:
            out.append({"id": vid.text, "title": (title.text if title is not None else "") or ""})
    return out


def newest_video_id(xml_text):
    items = parse_rss(xml_text)
    return items[0]["id"] if items else None


def should_cut(pending, made_today, max_cuts, high_watermark):
    """Резать новое видео можно, только если очередь не переполнена И дневной лимит не исчерпан."""
    return pending < high_watermark and made_today < max_cuts


def resolve_channel_id(handle, log=print):
    """@handle (или URL) → channel_id (UC...) из ПУБЛИЧНОЙ страницы канала.
    Без cookies/yt-dlp — устойчиво к ротации cookies (детект не зависит от авторизации)."""
    try:
        url = handle if handle.startswith("http") else f"https://www.youtube.com/{handle}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")
        m = (re.search(r'"externalId":"(UC[0-9A-Za-z_-]+)"', html)
             or re.search(r'"channelId":"(UC[0-9A-Za-z_-]+)"', html)
             or re.search(r'channel/(UC[0-9A-Za-z_-]+)', html))
        return m.group(1) if m else None
    except Exception as e:
        log(f"[monitor] не резолвлю {handle}: {e}")
        return None


def _fetch_rss(channel_id, timeout=30):
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def run(progress=lambda m, f=None: print(m, flush=True)):
    """Обход каналов: новое видео → нарезка (в лимитах) → регистрация клипов с описаниями."""
    import json, glob
    import pipeline
    from video import caption
    c = cfg.load()
    channels = c.get("video_channels") or []
    max_cuts = int(c.get("video_max_cuts_per_day", 1))
    high = int(c.get("video_queue_high_watermark", 6))
    n_clips = int(c.get("video_clips_per_source", 6))
    made = store.count_clips_made_today()
    if not channels:
        progress("[monitor] нет video_channels в конфиге — нечего мониторить")
        return
    for handle in channels:
        pending = len(store.list_video_clips(status="pending"))
        if not should_cut(pending, made, max_cuts, high):
            progress(f"[monitor] стоп: pending={pending}, нарезано сегодня={made} (лимит {max_cuts})")
            break
        cid = resolve_channel_id(handle, log=progress)
        if not cid:
            continue
        try:
            newest = newest_video_id(_fetch_rss(cid))
        except Exception as e:
            progress(f"[monitor] RSS {handle} ошибка: {e}")
            continue
        if not newest:
            continue
        if newest == store.get_seen(handle):
            continue                       # уже видели — пропуск
        url = f"https://www.youtube.com/watch?v={newest}"
        progress(f"[monitor] новое видео на {handle}: {newest} → режу {n_clips}")
        try:
            out_dir = pipeline.run(url, n=n_clips, progress=progress)
        except Exception as e:
            progress(f"[monitor] нарезка {handle} упала: {e}")
            if "YT_DOWNLOAD_FAILED" in str(e) or "cookies" in str(e).lower():
                _alert_once("yt_cookies",
                            "🍪 Видео-завод: не скачивается видео — вероятно, протухли YouTube-cookies. "
                            "Обнови cookies.txt (запасной Google-аккаунт, из инкогнито, потом не логиниться) "
                            "и пришли — залью на сервер. До этого новые нарезки не появятся.",
                            log=progress)
            store.set_seen(handle, newest)  # не зацикливаться на битом видео
            continue
        store.set_seen(handle, newest)
        sel = []
        try:
            sel = json.load(open(os.path.join(out_dir, "selected.json"), encoding="utf-8-sig"))
        except Exception:
            pass
        clips = sorted(p for p in glob.glob(os.path.join(out_dir, "*.mp4"))
                       if "_shorts" not in os.path.basename(p))
        by_id = {m.get("id"): m for m in sel if isinstance(m, dict) and m.get("id")}
        for i, cpath in enumerate(clips):
            base = os.path.basename(cpath)
            mid = next((k for k in by_id if k in base), None)        # сматчить клип с моментом по id в имени
            m = by_id.get(mid) or (sel[i] if i < len(sel) and isinstance(sel[i], dict) else {})
            score = m.get("score", 0)
            # описание из готовых полей момента (hook/description/tags); фоллбэк — Claude по description
            cap = caption.from_moment(m) or caption.make_caption(m.get("description", ""), log=progress)
            store.add_video_clip(cpath, newest, handle, cap, score)
        made += 1
        progress(f"[monitor] {handle}: +{len(clips)} клип(ов) в очередь")


if __name__ == "__main__":
    store.init_db()
    run()
