# drip.py — отправляет следующий pending видео-клип админу в TG, помечает sent, удаляет файл.
# Запуск по systemd-таймеру 3×/день (02:00/12:00/20:00 МСК). Один клип за прогон (FIFO).
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cfg
from photo import store


def _tg_send_video(token, chat_id, path, caption):
    import json
    import requests
    # Кнопка «🔁 Другой клип» — обрабатывает постоянно живущий bot_photo (тот же токен).
    kb = json.dumps({"inline_keyboard": [[{"text": "🔁 Другой клип", "callback_data": "vc:next"}]]})
    with open(path, "rb") as f:
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendVideo",
            data={"chat_id": chat_id, "caption": (caption or "")[:1024], "reply_markup": kb},
            files={"video": (os.path.basename(path), f, "video/mp4")},
            timeout=300)
    try:
        return r.status_code == 200 and r.json().get("ok") is True
    except Exception:
        return False


def send_one(log=print):
    """Отправить один следующий клип. Возвращает: empty|sent|error|missing."""
    clip = store.next_pending_clip()
    if not clip:
        log("[drip] очередь пуста")
        return "empty"
    token = cfg.get("tg_photo_bot_token") or cfg.get("tg_bot_token")
    chat = cfg.get("tg_admin_id")
    if not (token and chat):
        log("[drip] нет токена/админа в конфиге")
        return "error"
    path = clip["clip_path"]
    if not os.path.exists(path):
        store.mark_clip_sent(clip["id"])           # файла нет — закрываем, чтоб не залипло
        log(f"[drip] файла нет ({path}), пометил sent")
        return "missing"
    ok = False
    try:
        ok = _tg_send_video(token, chat, path, clip.get("caption"))
    except Exception as e:
        log(f"[drip] отправка упала: {e}")
    if not ok:
        log("[drip] не отправилось — оставляю в очереди на следующее окно")
        return "error"                              # файл НЕ удаляем — повторим позже
    store.mark_clip_sent(clip["id"])
    try:
        os.remove(path)
    except OSError as e:
        log(f"[drip] не удалил {path}: {e}")
    log(f"[drip] отправлен клип id={clip['id']} ({clip.get('channel')})")
    return "sent"


if __name__ == "__main__":
    store.init_db()
    print(send_one())
