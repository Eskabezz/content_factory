# setup_channels.py — автонастройка оформления каналов (аватар + название + описание).
# Запускать ПОСЛЕ того как каналы/группы созданы и бот добавлен админом (TG),
# а в config заполнены target_tg / vk_group_id.
#   python "<...>\app\photo\setup_channels.py"
#
# TG: через Bot API (бот — админ с правом «изменять профиль»).
# VK: через пользовательский токен (scope groups,photos; ты — админ сообщества).
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cfg
import requests
from publish import _vk_call, _tg_chat
from photo import flow

BR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "branding")

# Оформление по нише
BRANDING = {
    "recipes": {
        "title": "Рецепты от дедушки Петра",
        "desc": ("Простые домашние рецепты от дедушки Петра. "
                 "Борщи, сырники, пироги — как в детстве. "
                 "Каждый день новое блюдо с фото и пошаговым рецептом."),
        "avatar": os.path.join(BR, "avatar_recipes.png"),
    },
    "psychology": {
        "title": "Внутри тебя",
        "desc": ("Тёплые мысли о тебе, отношениях и спокойствии. "
                 "Короткие посты, чтобы выдохнуть и услышать себя. Новое каждый день."),
        "avatar": os.path.join(BR, "avatar_psy.png"),
    },
}


# ---------- Telegram ----------
def _tg_api(token, method, data=None, files=None):
    r = requests.post(f"https://api.telegram.org/bot{token}/{method}",
                      data=data, files=files, timeout=120).json()
    if not r.get("ok"):
        raise RuntimeError(f"TG {method}: {r.get('description')}")
    return r["result"]


def setup_tg(target, b, token, log=print):
    chat = _tg_chat(target)
    _tg_api(token, "setChatTitle", {"chat_id": chat, "title": b["title"][:128]})
    _tg_api(token, "setChatDescription", {"chat_id": chat, "description": b["desc"][:255]})
    if os.path.exists(b["avatar"]):
        with open(b["avatar"], "rb") as f:
            _tg_api(token, "setChatPhoto", {"chat_id": chat}, files={"photo": f})
    log(f"  TG {chat}: название/описание/аватар обновлены ✔")


# ---------- VK ----------
def setup_vk(gid, b, token, log=print):
    gid = str(gid).lstrip("-")
    # название + описание
    _vk_call("groups.edit", token, group_id=gid, title=b["title"], description=b["desc"])
    # аватар сообщества
    if os.path.exists(b["avatar"]):
        up = _vk_call("photos.getOwnerPhotoUploadServer", token, owner_id=f"-{gid}")
        with open(b["avatar"], "rb") as f:
            res = requests.post(up["upload_url"], files={"photo": f}, timeout=120).json()
        _vk_call("photos.saveOwnerPhoto", token,
                 server=res.get("server"), photo=res.get("photo"), hash=res.get("hash"))
    log(f"  VK -{gid}: название/описание/аватар обновлены ✔")


def main():
    c = cfg.load()
    tg_token = c.get("tg_bot_token")
    vk_token = c.get("vk_token")
    for ch in flow.channels(c):
        b = BRANDING.get(ch["niche"])
        if not b:
            continue
        print(f"[{ch['name']}] {b['title']}")
        if "tg" in ch.get("platforms", []) and ch.get("target_tg"):
            try:
                setup_tg(ch["target_tg"], b, tg_token)
            except Exception as e:
                print(f"  TG ошибка: {e}")
        else:
            print("  TG: пропуск (нет target_tg или tg не в platforms)")
        if "vk" in ch.get("platforms", []) and ch.get("vk_group_id"):
            try:
                setup_vk(ch["vk_group_id"], b, ch.get("vk_token") or vk_token)
            except Exception as e:
                print(f"  VK ошибка: {e}")
        else:
            print("  VK: пропуск (нет vk_group_id или vk не в platforms)")
    print("Готово. Проверь каналы.")


if __name__ == "__main__":
    main()
