# bot.py — Telegram бот-продукт. /start → ссылка → выбор кол-ва → ОЧЕРЕДЬ → нарезка на этом ПК → ролики.
# Очередь: одна задача за раз, остальные ждут. Состояние пишется в bot_state.json (его читает дашборд).
# Триал: TRIAL бесплатных видео на пользователя. Оплата (YooKassa) — на Этапе B.
# Запуск:  python bot.py   (нужен ANTHROPIC_API_KEY в окружении и tg_bot_token в config.json)

import os, sys, re, glob, json, time, shutil, subprocess, asyncio, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pipeline, publish

from aiogram import Bot, Dispatcher, F
from aiogram.types import (Message, FSInputFile, CallbackQuery,
                           InlineKeyboardMarkup, InlineKeyboardButton)
from aiogram.filters import CommandStart, Command
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

HERE = os.path.dirname(os.path.abspath(__file__))
USERS = os.path.join(HERE, "bot_users.json")
STATE = os.path.join(HERE, "bot_state.json")
cfg = publish.load_config()
TOKEN = cfg.get("tg_bot_token") or os.environ.get("TG_BOT_TOKEN", "")
ADMIN = str(cfg.get("tg_admin_id") or "")
CHANNEL = (cfg.get("tg_channel") or "").rstrip("/").split("/")[-1]
TRIAL = 3

bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

JOBS = asyncio.Queue()
CURRENT = None        # текущая задача (dict) или None
WAITING = []          # ожидающие задачи (для отображения в очереди)
_pending = {}         # uid -> url (ждём выбор кол-ва)
_started_at = int(time.time())

WELCOME = (
    "🎬 <b>Нарезалов</b> — делаю вертикальные шортсы из любого видео.\n\n"
    "Пришли ссылку на YouTube — нарежу лучшие моменты, добавлю субтитры и хук.\n"
    f"Первые <b>{TRIAL}</b> видео — бесплатно.\n\n"
    "Кидай ссылку 👇"
)
HELP = (
    "Как это работает:\n"
    "1) Пришли ссылку на YouTube-видео (нужны русские субтитры).\n"
    "2) Выбери, сколько роликов нарезать.\n"
    "3) Подожди — пришлю готовые вертикальные шортсы с субтитрами и хуком.\n\n"
    f"Первые {TRIAL} видео бесплатно. По вопросам — канал @{CHANNEL}."
)

# ---------- пользователи / состояние ----------
def _load_users():
    try:
        return json.load(open(USERS, encoding="utf-8-sig"))
    except Exception:
        return {}

def _used(uid):
    return _load_users().get(str(uid), {}).get("done", 0)

def _inc(uid, name):
    d = _load_users(); u = d.setdefault(str(uid), {})
    u["done"] = u.get("done", 0) + 1; u["name"] = name; u["last"] = int(time.time())
    json.dump(d, open(USERS, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

def _fit_telegram(path, limit_mb=48):
    """Telegram-бот не шлёт файлы >50МБ. Если ролик больше — ужимаем под лимит (NVENC)."""
    try:
        if os.path.getsize(path) <= limit_mb * 1024 * 1024:
            return path
        dur = pipeline.video_dur(path) or 40.0
        kbps = max(800, int(limit_mb * 8 * 1024 / dur * 0.9))
        out = path + ".fit.mp4"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", path,
                        "-c:v", "h264_nvenc", "-preset", "p5", "-b:v", f"{kbps}k",
                        "-maxrate", f"{int(kbps * 1.4)}k", "-bufsize", f"{kbps * 2}k",
                        "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", out], check=True)
        os.replace(out, path)
    except Exception:
        pass
    return path

def write_state():
    users = _load_users()
    data = {
        "current": CURRENT,
        "queue": [{"name": w["name"], "n": w["n"]} for w in WAITING],
        "queue_len": len(WAITING),
        "users_total": len(users),
        "videos_total": sum(u.get("done", 0) for u in users.values()),
        "uptime_sec": int(time.time()) - _started_at,
        "updated": int(time.time()),
    }
    try:
        json.dump(data, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    except Exception:
        pass

# ---------- хендлеры ----------
@dp.message(CommandStart())
async def start(m: Message):
    await m.answer(WELCOME)

@dp.message(Command("help"))
async def help_cmd(m: Message):
    await m.answer(HELP)

@dp.message(Command("admin"))
async def admin(m: Message):
    uid = str(m.from_user.id)
    if not ADMIN:
        await m.answer(f"Твой Telegram id: <code>{uid}</code>\nВпиши его в config.json как tg_admin_id — и тут будет статистика.")
        return
    if uid != ADMIN:
        return
    users = _load_users()
    cur = "—"
    if CURRENT:
        mins = (int(time.time()) - CURRENT["started"]) // 60
        cur = f"{CURRENT['name']} ({CURRENT['n']} роликов, идёт {mins} мин)"
    await m.answer(
        f"📊 <b>Статус</b>\n"
        f"Сейчас обрабатывается: {cur}\n"
        f"В очереди: {len(WAITING)}\n"
        f"Всего пользователей: {len(users)}\n"
        f"Нарезано видео: {sum(u.get('done',0) for u in users.values())}")

URL_RE = re.compile(r"https?://\S*(?:youtube\.com|youtu\.be)\S*")

@dp.message(F.text)
async def on_text(m: Message):
    if m.text.startswith("/"):
        return
    found = URL_RE.search(m.text)
    if not found:
        await m.answer("Пришли ссылку на YouTube-видео — и я нарежу шортсы 🎬\nИли жми /start.")
        return
    if TRIAL - _used(m.from_user.id) <= 0:
        await m.answer(f"Бесплатные нарезки закончились 🙌\nСкоро добавим оплату — пока загляни в канал @{CHANNEL}.")
        return
    _pending[m.from_user.id] = found.group(0)
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="3 ролика", callback_data="n:3"),
        InlineKeyboardButton(text="5 роликов", callback_data="n:5"),
        InlineKeyboardButton(text="10 роликов", callback_data="n:10")]])
    left = TRIAL - _used(m.from_user.id)
    await m.answer(f"Принял ссылку ✅ Осталось бесплатных: <b>{left}</b>.\nСколько роликов нарезать?",
                   reply_markup=kb)

@dp.callback_query(F.data.startswith("n:"))
async def chose_n(cq: CallbackQuery):
    uid = cq.from_user.id
    n = int(cq.data.split(":")[1])
    url = _pending.pop(uid, None)
    await cq.answer()
    if not url:
        await cq.message.answer("Пришли ссылку ещё раз 🙏"); return
    name = cq.from_user.full_name or cq.from_user.username or str(uid)
    job = {"uid": uid, "url": url, "n": n, "name": name}
    ahead = len(WAITING) + (1 if CURRENT else 0)
    WAITING.append(job)
    await JOBS.put(job)
    write_state()
    if ahead == 0:
        await cq.message.edit_text(f"Готовлю {n} роликов… ~5–10 минут ⏳")
    else:
        await cq.message.edit_text(f"Ты в очереди: перед тобой {ahead}. Начну примерно через ~{ahead*8} мин ⏳")

# ---------- воркер (одна задача за раз) ----------
async def worker():
    global CURRENT
    while True:
        job = await JOBS.get()
        if job in WAITING:
            WAITING.remove(job)
        CURRENT = {**job, "started": int(time.time())}
        write_state()
        uid, url, n = job["uid"], job["url"], job["n"]
        out = None
        try:
            out = await asyncio.to_thread(pipeline.run, url, n)
            clips = sorted(p for p in glob.glob(os.path.join(out, "*.mp4"))
                           if "_shorts" not in os.path.basename(p))
            if not clips:
                await bot.send_message(uid, "Не вышло нарезать это видео 😕 Нужны русские субтитры — попробуй другую ссылку.")
            else:
                await bot.send_message(uid, f"Готово! Лови {len(clips)} роликов файлами — полное качество, сохраняй и заливай 👇\nСверху — самые «горячие», дальше по убыванию 🔥")
                meta = {}
                try:
                    for mm in json.load(open(os.path.join(out, "selected.json"), encoding="utf-8-sig")):
                        meta[mm["id"]] = mm
                except Exception:
                    pass
                for rank, c in enumerate(clips, 1):
                    base = os.path.basename(c)
                    m = next((v for k, v in meta.items() if k in base), {})
                    sc = m.get("score"); hook = m.get("hook", "")
                    cap = f"#{rank}"
                    if sc:
                        cap += f" · 🔥 {int(sc)}/100"
                    if hook:
                        cap += f"\n{hook}"
                    try:
                        c = await asyncio.to_thread(_fit_telegram, c)
                        await bot.send_document(uid, FSInputFile(c), caption=cap)
                    except Exception:
                        try:
                            await bot.send_message(uid, "⚠️ Один ролик не отправился (слишком большой) — пропустил.")
                        except Exception:
                            pass
                _inc(uid, job["name"])
                left = max(0, TRIAL - _used(uid))
                await bot.send_message(uid, f"Осталось бесплатных: <b>{left}</b>. Кидай следующую ссылку 🎬")
        except Exception as e:
            err = "".join(traceback.format_exception_only(type(e), e)).strip()[:300]
            try:
                await bot.send_message(uid, "Ошибка обработки 😕\n" + err)
            except Exception:
                pass
        finally:
            # чистим место: доставленные ролики и исходник на ПК больше не нужны
            try:
                if out and os.path.isdir(out):
                    shutil.rmtree(out, ignore_errors=True)
            except Exception:
                pass
            for f in glob.glob(os.path.join(pipeline.INPUT_DIR, "*")):
                try:
                    os.remove(f)
                except Exception:
                    pass
            CURRENT = None
            write_state()
            JOBS.task_done()

async def main():
    write_state()
    asyncio.create_task(worker())
    print("Бот запущен. Очередь активна. Останови Ctrl+C.")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
