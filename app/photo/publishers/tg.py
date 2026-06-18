# Публикация фото-поста в Telegram-канал через Bot API (sendPhoto / sendMediaGroup).
# Бот должен быть АДМИНОМ канала. draft=True — превью в личку админу, не в канал.
import json
import requests
import cfg
from publish import _tg_chat


def publish_photo(image_path, caption, target=None, cfg_=None, draft=False):
    """Шлёт фото с подписью в Telegram-канал target (или в личку админу при draft=True)."""
    cfg_ = cfg_ or cfg
    token = cfg_.get("tg_bot_token")
    if not token:
        raise RuntimeError("Нет tg_bot_token. Создай бота у @BotFather и впиши токен в config.")

    if draft:
        # Превью отправляем в личку администратору.
        admin = cfg_.get("tg_admin_id")
        if not admin:
            raise RuntimeError("Нет tg_admin_id для превью (draft). Укажи chat_id админа в config.")
        chat = str(admin)
        name = None
    else:
        if not target:
            raise RuntimeError("Не задан канал (target) для публикации фото.")
        chat = _tg_chat(target)
        name = str(chat).lstrip("@")

    url = f"https://api.telegram.org/bot{token}/sendPhoto"
    with open(image_path, "rb") as f:
        r = requests.post(
            url,
            data={"chat_id": chat, "caption": (caption or "")[:1024], "parse_mode": "HTML"},
            files={"photo": f},
            timeout=120,
        ).json()
    if not r.get("ok"):
        raise RuntimeError(f"Telegram: {r.get('description')}")

    mid = r["result"]["message_id"]
    link = f"https://t.me/{name}/{mid}" if name else "(превью в личку)"
    return {"post_id": mid, "link": link}


def _resolve_chat(cfg_, target, draft):
    """Куда слать: личка админу (draft) или канал target. Возвращает (chat, name)."""
    if draft:
        admin = cfg_.get("tg_admin_id")
        if not admin:
            raise RuntimeError("Нет tg_admin_id для превью (draft). Укажи chat_id админа в config.")
        return str(admin), None
    if not target:
        raise RuntimeError("Не задан канал (target) для публикации фото.")
    chat = _tg_chat(target)
    return chat, str(chat).lstrip("@")


def publish_album(image_paths, caption, target=None, cfg_=None, draft=False):
    """Шлёт альбом (2-10 фото) через sendMediaGroup. Подпись — на первом фото."""
    cfg_ = cfg_ or cfg
    token = cfg_.get("tg_bot_token")
    if not token:
        raise RuntimeError("Нет tg_bot_token. Создай бота у @BotFather и впиши токен в config.")
    chat, name = _resolve_chat(cfg_, target, draft)

    media, files, handles = [], {}, []
    try:
        for i, p in enumerate(image_paths[:10]):
            key = f"photo{i}"
            fh = open(p, "rb")
            handles.append(fh)
            files[key] = fh
            item = {"type": "photo", "media": f"attach://{key}"}
            if i == 0:
                item["caption"] = (caption or "")[:1024]
                item["parse_mode"] = "HTML"
            media.append(item)
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendMediaGroup",
            data={"chat_id": chat, "media": json.dumps(media)},
            files=files, timeout=180,
        ).json()
    finally:
        for fh in handles:
            fh.close()
    if not r.get("ok"):
        raise RuntimeError(f"Telegram: {r.get('description')}")
    mid = r["result"][0]["message_id"]
    link = f"https://t.me/{name}/{mid}" if name else "(превью в личку)"
    return {"post_id": mid, "link": link}
