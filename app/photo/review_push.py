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
