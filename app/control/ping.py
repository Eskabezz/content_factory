# ping.py — лёгкая проверка живости токенов канала (TG getChat, VK groups.getById).
# Без внешних зависимостей: urllib. Все запросы короткие, с таймаутом.
import json, urllib.parse, urllib.request


def _get_json(url, timeout=8):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def check_tg(channel, bot_token=""):
    """Проверяет, что бот видит канал. channel — @handle. Пустой токен → берётся общий."""
    if not bot_token:
        return "TG: нет токена (будет общий бот) — проверка пропущена"
    if not channel:
        return "TG: не указан канал"
    chat = channel if channel.startswith("@") else "@" + channel
    url = ("https://api.telegram.org/bot%s/getChat?chat_id=%s"
           % (bot_token, urllib.parse.quote(chat)))
    try:
        j = _get_json(url)
    except Exception as e:
        return "TG: ошибка сети (%s)" % e
    if j.get("ok"):
        return "TG: ✓ %s" % (j.get("result", {}).get("title") or chat)
    return "TG: ✗ %s" % (j.get("description") or "не доступен")


def check_vk(group_id, token=""):
    """Проверяет VK-группу через groups.getById. Пустой токен → проверка пропущена."""
    if not token:
        return "VK: нет токена (будет общий) — проверка пропущена"
    if not group_id:
        return "VK: не указан group_id"
    url = ("https://api.vk.com/method/groups.getById?group_id=%s&access_token=%s&v=5.199"
           % (urllib.parse.quote(str(group_id)), token))
    try:
        j = _get_json(url)
    except Exception as e:
        return "VK: ошибка сети (%s)" % e
    if "error" in j:
        return "VK: ✗ %s" % j["error"].get("error_msg", "ошибка")
    resp = j.get("response")
    groups = resp.get("groups") if isinstance(resp, dict) else resp
    name = (groups[0].get("name") if groups else None) if groups else None
    return "VK: ✓ %s" % (name or group_id)
