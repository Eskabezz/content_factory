# setup_bot_meta.py — разово задаёт меню команд и описания бота. Запуск: python setup_bot_meta.py
import os, sys, requests
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import publish

cfg = publish.load_config()
t = cfg.get("tg_bot_token")
api = f"https://api.telegram.org/bot{t}/"

print("commands:", requests.post(api + "setMyCommands", json={"commands": [
    {"command": "start", "description": "Начать / новое видео"},
    {"command": "help",  "description": "Как это работает"},
]}).json())

print("short:", requests.post(api + "setMyShortDescription", json={
    "short_description": "Делаю вертикальные шортсы из любого видео 🎬"}).json())

print("desc:", requests.post(api + "setMyDescription", json={
    "description": ("🎬 Нарезалов — пришли ссылку на YouTube, выбери сколько роликов, "
                   "и получи готовые вертикальные шортсы с субтитрами и хуком. "
                   "Первые 3 видео бесплатно.")}).json())
