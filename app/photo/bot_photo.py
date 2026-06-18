# bot_photo.py — бот-листенер модерации фото-завода (ОТДЕЛЬНЫЙ процесс/бот).
# Постоянно живёт. Показывает посты из очереди и даёт кнопки ✅/❌/🔁.
# В approve-режиме публикует только после твоего ✅. Тяжёлые шаги — в отдельных потоках.
#
# Запуск:  python "<...>\app\photo\bot_photo.py"
# Нужен в локальном конфиге: tg_bot_token, tg_admin_id (только ты управляешь ботом).
import os, sys, asyncio, glob

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cfg
from photo import store, flow, budget, credit_meter, reports, assistant

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (Message, CallbackQuery, FSInputFile, InputMediaPhoto,
                           InlineKeyboardMarkup, InlineKeyboardButton)

ADMIN = str(cfg.get("tg_admin_id") or "")


def _is_admin(uid) -> bool:
    return ADMIN and str(uid) == ADMIN


def _kb(cid: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Опубликовать", callback_data=f"p:approve:{cid}"),
         InlineKeyboardButton(text="❌ Отклонить", callback_data=f"p:reject:{cid}")],
        [InlineKeyboardButton(text="🔁 Текст", callback_data=f"p:regen_text:{cid}"),
         InlineKeyboardButton(text="🔁 Фото", callback_data=f"p:regen_image:{cid}"),
         InlineKeyboardButton(text="🔁 Оба", callback_data=f"p:regen:{cid}")],
    ])


def _kb_travel(cid: str) -> InlineKeyboardMarkup:
    """Клавиатура travel-поста: подтвердить или заменить (место/фото). Без «Отклонить»."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"p:approve:{cid}")],
        [InlineKeyboardButton(text="🔁 Другое место", callback_data=f"p:regen_place:{cid}"),
         InlineKeyboardButton(text="🔁 Другие фото", callback_data=f"p:regen_photos:{cid}")],
    ])


def _kb_for(post: dict) -> InlineKeyboardMarkup:
    """Клавиатура под пост по нише: travel → travel-кнопки, иначе общая."""
    cid = post["content_id"]
    return _kb_travel(cid) if post.get("niche") == "travel" else _kb(cid)


def _clip_kb() -> InlineKeyboardMarkup:
    """Кнопка под видео-клипом: заменить на следующий из очереди одним тапом."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔁 Другой клип", callback_data="vc:next")]])


async def _send_next_clip(bot: Bot, chat_id) -> str:
    """Шлёт следующий pending видео-клип с кнопкой «🔁 Другой». Метит sent, удаляет файл.
    Возвращает: empty|sent|error|missing. Та же логика, что у drip, но через бота (для кнопки)."""
    clip = store.next_pending_clip()
    if not clip:
        return "empty"
    path = clip["clip_path"]
    if not path or not os.path.exists(path):
        store.mark_clip_sent(clip["id"])      # файла нет — закрываем, чтоб очередь не залипла
        return "missing"
    try:
        await bot.send_video(chat_id, FSInputFile(path),
                             caption=(clip.get("caption") or "")[:1024],
                             reply_markup=_clip_kb())
    except Exception:
        return "error"                         # файл НЕ трогаем — повторим позже
    store.mark_clip_sent(clip["id"])
    try:
        os.remove(path)
    except OSError:
        pass
    return "sent"


async def _send_post(bot: Bot, chat_id, post: dict):
    """Шлёт превью поста: фото (или альбом) + подпись (как уйдёт в публикацию) + кнопки."""
    cid = post["content_id"]
    full = post.get("text") or ""   # ровно то, что уйдёт в пост (без техн. шапки)
    imgs = store.post_images(post)  # альбом травел-ниши или [image_path]
    try:
        if len(imgs) >= 2:
            # альбом: media_group нельзя с кнопками — шлём фото, затем подпись с кнопками
            media = [InputMediaPhoto(media=FSInputFile(p),
                                     caption=(full[:1024] if i == 0 else None))
                     for i, p in enumerate(imgs[:10])]
            await bot.send_media_group(chat_id, media)
            tail = ("Полная подпись:\n\n" + full[:4000]) if len(full) > 1024 else "👆 Альбом выше"
            await bot.send_message(chat_id, tail, reply_markup=_kb_for(post))
        elif imgs:
            await bot.send_photo(chat_id, FSInputFile(imgs[0]), caption=full[:1024], reply_markup=_kb_for(post))
            if len(full) > 1024:
                await bot.send_message(chat_id, "Полная подпись:\n\n" + full[:4000])
        else:
            await bot.send_message(chat_id, full[:4000] + "\n\n⚠️ нет картинки", reply_markup=_kb_for(post))
    except Exception as e:
        await bot.send_message(chat_id, f"Не смог показать пост {cid}: {e}")


async def _regen_and_resend(bot, chat_id, cid, what) -> None:
    """Перегенерировать пост (what) и переотправить превью. Используется кнопками 🔁."""
    await asyncio.to_thread(flow.regenerate, cid, what)
    fresh = store.get_post(cid)
    await bot.send_message(chat_id, f"🔁 Готово ({what}), новая версия:")
    await _send_post(bot, chat_id, fresh)


_awaiting_video = set()   # id админов, от кого ждём ссылку на видео (кнопочный флоу /cut)


def _parse_cut(text):
    """Из текста («/cut <url> [N]» или просто «<url> [N]») достаёт (url|None, N=8)."""
    parts = (text or "").split()
    url = next((p for p in parts if p.startswith("http")), None)
    nums = [int(p) for p in parts if p.isdigit()]
    return url, (nums[0] if nums else 8)


async def _send_clips(bot, chat_id, out_dir):
    """Шлёт готовые клипы (без `_shorts`) в чат как видео. Возвращает (всего, отправлено)."""
    clips = sorted(p for p in glob.glob(os.path.join(out_dir, "*.mp4"))
                   if "_shorts" not in os.path.basename(p))
    sent = 0
    for i, c in enumerate(clips, 1):
        try:
            await bot.send_video(chat_id, FSInputFile(c), caption=f"Клип {i}/{len(clips)}")
            sent += 1
        except Exception as e:
            await bot.send_message(chat_id, f"Клип {i}/{len(clips)}: не отправился ({e}).\nНа сервере: {c}")
    return len(clips), sent


async def _run_cut(bot, chat_id, url, n):
    """Полный цикл: нарезка (в потоке) → отправка клипов в Telegram → отчёт.
    Исходное видео удаляется самим pipeline (config video_keep_source); клипы остаются на сервере."""
    await bot.send_message(chat_id, f"🎬 Нарезаю до {n} клипов… это несколько минут "
                           "(скачивание → выбор моментов → нарезка → субтитры Groq). Дождись отчёта.")
    try:
        import pipeline
        out = await asyncio.to_thread(pipeline.run, url, n)
    except Exception as e:
        await bot.send_message(chat_id, f"❌ Ошибка нарезки: {e}")
        return
    total, sent = await _send_clips(bot, chat_id, out)
    await bot.send_message(chat_id, f"✅ Готово: {total} клип(ов), отправил {sent} в Telegram.\n"
                           "Исходное видео удалено с сервера (диск чист). Клипы лежат и на сервере.")


def _build():
    # отдельный бот для фото (чтобы не конфликтовать с видео-ботом на одном токене);
    # если не задан — берём общий tg_bot_token (тогда видео-бот должен быть ВЫКЛючен).
    token = cfg.get("tg_photo_bot_token") or cfg.get("tg_bot_token")
    if not token:
        raise RuntimeError("Нет tg_bot_token в конфиге (создай бота у @BotFather).")
    if not ADMIN:
        raise RuntimeError("Нет tg_admin_id в конфиге — без него бот не примет команды.")
    bot = Bot(token=token)
    dp = Dispatcher()

    @dp.message(Command("start"))
    async def start(m: Message):
        if not _is_admin(m.from_user.id):
            return
        await m.answer("Фото-завод: модерация.\n"
                       "💬 Просто напиши мне текстом — отвечу. А если попросишь что-то "
                       "подключить/добавить/починить — запишу в заявки и передам разработчику.\n\n"
                       "/pending — показать очередь\n"
                       "/gen [N] | /gen <канал> [N] — сгенерить в очередь\n"
                       "/publish [канал] — опубликовать всю очередь\n"
                       "/cut <ссылка> [N] — нарезать видео-клипы (по умолч. 8)\n"
                       "/заявки — список заявок (/done <N> — закрыть)\n"
                       "/digest — что ушло/упало/ждёт\n"
                       "/status — прод-дашборд\n"
                       "/stats — статистика\n"
                       "/cost — расход «мозга» за месяц",
                       reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                           [InlineKeyboardButton(text="🎬 Нарезать видео", callback_data="vid:ask")]]))

    @dp.message(Command("stats"))
    async def stats(m: Message):
        if not _is_admin(m.from_user.id):
            return
        pend = len(store.list_posts(status="pending", limit=999))
        usd, imgs = budget.spent_today()
        st = credit_meter.status()
        credit_line = (f"Кредит мозга: ${st['used_cost']:.2f} / ${st['credit']:.2f} ({st['pct']:.0f}%)"
                       if st["credit"] > 0 else f"Мозг за месяц: {st['used_calls']} вызовов, ~${st['used_cost']:.2f}")
        await m.answer(f"В очереди (pending): {pend}\n"
                       f"Сегодня картинок (UTC): {imgs}, потрачено ${usd:.3f} / лимит ${budget.daily_budget():.2f}\n"
                       f"{credit_line}\n"
                       f"Завод включён: {budget.is_enabled()}")

    @dp.message(Command("cost"))
    async def cost(m: Message):
        if not _is_admin(m.from_user.id):
            return
        st = credit_meter.status()
        est = credit_meter.estimate_batch(5)
        lines = [f"💳 Расход «мозга» за {st['month']} (UTC):",
                 f"вызовов: {st['used_calls']}, ~${st['used_cost']:.2f}"]
        if st["credit"] > 0:
            lines.append(f"кредит: ${st['credit']:.2f} ({st['pct']:.0f}% израсходовано, "
                         f"осталось ~${st['remaining']:.2f})")
        else:
            lines.append("месячный кредит не задан (claude_monthly_credit_usd=0 → без лимита)")
        lines.append(f"оценка батча 5 постов: ~{est['calls']} вызовов "
                     f"(~{est['calls_per_post']}/пост), ~${est['cost_usd']:.2f}")
        await m.answer("\n".join(lines))

    @dp.message(Command("digest"))
    async def digest(m: Message):
        if not _is_admin(m.from_user.id):
            return
        await m.answer(reports.digest_text())

    @dp.message(Command("status"))
    async def status_cmd(m: Message):
        if not _is_admin(m.from_user.id):
            return
        await m.answer(reports.status_text())

    @dp.message(Command("publish"))
    async def publish(m: Message):
        if not _is_admin(m.from_user.id):
            return
        parts = (m.text or "").split()
        channel = parts[1] if len(parts) > 1 else None
        pend = store.list_posts(status="pending", channel=channel, limit=999)
        if not pend:
            await m.answer("Очередь пуста — нечего публиковать.")
            return
        await m.answer(f"Публикую {len(pend)} пост(ов){' из ' + channel if channel else ''}…")
        res = await asyncio.to_thread(flow.publish_pending, channel, False)
        ok = sum(1 for r in res.values() if isinstance(r, dict) and "_error" not in r
                 and any(v.get("ok") for v in r.values()))
        await m.answer(f"Готово: опубликовано {ok}/{len(res)}.")

    @dp.message(Command("cut"))
    async def cut(m: Message):
        if not _is_admin(m.from_user.id):
            return
        url, n = _parse_cut(m.text)
        if not url:
            await m.answer("Использование: /cut <ссылка> [N]\n"
                           "Нарежу N вертикальных клипов с субтитрами (по умолч. 8) и пришлю их сюда. "
                           "Или жми кнопку «🎬 Нарезать видео» в /start.")
            return
        _awaiting_video.discard(m.from_user.id)
        await _run_cut(bot, m.chat.id, url, n)

    @dp.message(Command("pending"))
    async def pending(m: Message):
        if not _is_admin(m.from_user.id):
            return
        posts = store.list_posts(status="pending", limit=10)
        if not posts:
            await m.answer("Очередь пуста. /gen чтобы сгенерить.")
            return
        await m.answer(f"В очереди {len(posts)} (показываю до 10):")
        for p in posts:
            await _send_post(bot, m.chat.id, p)

    @dp.message(Command("gen"))
    async def gen(m: Message):
        if not _is_admin(m.from_user.id):
            return
        if not budget.is_enabled():
            await m.answer("Завод выключен (photo.enabled=false). Включи в config.json.")
            return
        parts = (m.text or "").split()
        arg1 = parts[1] if len(parts) > 1 else None
        ch = flow.channel_by_name(arg1) if arg1 else None
        if arg1 and not ch and not arg1.isdigit():
            names = ", ".join(c["name"] for c in flow.channels())
            await m.answer(f"Канал «{arg1}» не найден. Доступные: {names}")
            return
        cap = budget.max_per_run()
        ok_credit, ci = credit_meter.can_run_batch(cap)
        est = ci["estimate"]
        if not ok_credit:
            await m.answer(f"🟡 Credit Meter: мягкий стоп. Прогноз ${ci['projected_cost']:.2f} "
                           f"≥ кредит ${ci['credit']:.2f}×{ci['soft_stop']:.0%}. "
                           f"Подними claude_monthly_credit_usd или жди следующего месяца.")
            return
        if ch:
            n = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else int(ch.get("posts_per_run", 1))
            await m.answer(f"Генерю {n} в «{arg1}»… (~${est['cost_usd']:.2f} оценка)")
            made = await asyncio.to_thread(flow.generate_for_channel, arg1, n)
        elif arg1 and arg1.isdigit():   # /gen N — пачка по каналам, но не больше N постов
            limit = int(arg1)
            await m.answer(f"Генерю пачку (до {limit} постов)… (~${est['cost_usd']:.2f} оценка)")
            made = await asyncio.to_thread(flow.generate_batch, None, print, limit)
        else:
            await m.answer(f"Генерю пачку… (оценка ~{est['calls']} вызовов мозга, ~${est['cost_usd']:.2f}; "
                           f"картинки через API)")
            made = await asyncio.to_thread(flow.generate_batch)
        await m.answer(f"Готово: создано {len(made)} постов. /pending для модерации.")

    @dp.callback_query(F.data.startswith("p:"))
    async def on_cb(cq: CallbackQuery):
        if not _is_admin(cq.from_user.id):
            await cq.answer("Не для тебя.", show_alert=True)
            return
        try:
            _, action, cid = cq.data.split(":", 2)
        except ValueError:
            await cq.answer("Битая кнопка."); return

        post = store.get_post(cid)
        if not post:
            await cq.answer("Пост не найден."); return

        if action == "reject":
            store.set_status(cid, "rejected")
            await cq.answer("Отклонён.")
            try:
                await cq.message.edit_reply_markup(reply_markup=None)
                await cq.message.reply("❌ Отклонён.")
            except Exception:
                pass

        elif action == "approve":
            await cq.answer("Публикую…")
            res = await asyncio.to_thread(flow.publish_one, cid, False, True)
            lines = [f"{k}: {'✅ '+str(v.get('link')) if v.get('ok') else '⚠️ '+str(v.get('error'))}"
                     for k, v in res.items()]
            try:
                await cq.message.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
            await cq.message.reply("Результат публикации:\n" + "\n".join(lines))

        elif action in ("regen", "regen_text", "regen_image"):
            what = {"regen": "all", "regen_text": "text", "regen_image": "image"}[action]
            await cq.answer({"all": "Перегенерю…", "text": "Новый текст…", "image": "Новое фото…"}[what])
            try:
                await asyncio.to_thread(flow.regenerate, cid, what)
                fresh = store.get_post(cid)
                await cq.message.reply(f"🔁 Готово ({what}), новая версия:")
                await _send_post(bot, cq.message.chat.id, fresh)
            except Exception as e:
                await cq.message.reply(f"Ошибка регенерации: {e}")

        elif action in ("regen_place", "regen_photos"):
            what = {"regen_place": "place", "regen_photos": "photos"}[action]
            await cq.answer({"place": "Другое место…", "photos": "Другие фото…"}[what])
            try:
                await _regen_and_resend(bot, cq.message.chat.id, cid, what)
            except Exception as e:
                await cq.message.reply(f"Ошибка регенерации: {e}")

    @dp.callback_query(F.data == "vid:ask")
    async def vid_ask(cq: CallbackQuery):
        if not _is_admin(cq.from_user.id):
            await cq.answer("Не для тебя.", show_alert=True)
            return
        _awaiting_video.add(cq.from_user.id)
        await cq.answer()
        await cq.message.answer("Пришли ссылку на YouTube-видео одним сообщением "
                                "(можно с числом клипов: «<ссылка> 6»). По умолчанию 8. /start — отмена.")

    @dp.callback_query(F.data == "vc:next")
    async def vc_next(cq: CallbackQuery):
        """«🔁 Другой клип» — этот не понравился, шлём следующий из очереди одним тапом."""
        if not _is_admin(cq.from_user.id):
            await cq.answer("Не для тебя.", show_alert=True)
            return
        await cq.answer("Ищу другой…")
        try:                                   # убираем кнопку у отклонённого, чтоб не тапать повторно
            await cq.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        res = await _send_next_clip(bot, cq.message.chat.id)
        if res == "empty":
            await cq.message.answer("📭 Очередь клипов пуста — новые пришлю, как нарежутся.")
        elif res in ("error", "missing"):
            await cq.message.answer("⚠️ Не смог достать следующий клип, попробуй чуть позже.")

    @dp.message(Command("inbox", "заявки"))
    async def inbox(m: Message):
        if not _is_admin(m.from_user.id):
            return
        import time as _t
        reqs = store.list_requests(status="open", limit=30)
        if not reqs:
            await m.answer("🗂 Открытых заявок нет. Напиши мне обычным текстом, что нужно "
                           "подключить/добавить/починить — запишу и передам разработчику.")
            return
        lines = ["🗂 Открытые заявки:"]
        for r in reqs:
            when = _t.strftime("%d.%m %H:%M", _t.gmtime(r["ts"]))
            lines.append(f"#{r['id']} ({when}) — {r['summary'] or r['text']}")
        lines.append("\nЗакрыть: /done <номер>")
        await m.answer("\n".join(lines)[:4000])

    @dp.message(Command("done", "готово"))
    async def done(m: Message):
        if not _is_admin(m.from_user.id):
            return
        parts = (m.text or "").split()
        if len(parts) < 2 or not parts[1].lstrip("#").isdigit():
            await m.answer("Укажи номер заявки: /done 3")
            return
        store.set_request_status(int(parts[1].lstrip("#")), "done")
        await m.answer(f"✅ Заявка #{parts[1].lstrip('#')} закрыта.")

    # ВАЖНО: текстовый fallback регистрируется ПОСЛЕДНИМ — команды матчатся раньше.
    # Свободный текст: 1) ждём ссылку на видео (флоу /cut), иначе 2) разговорный помощник (Claude) +
    # запись «заявок» (просьб что-то подключить/добавить) в инбокс /заявки.
    @dp.message(F.text)
    async def on_text(m: Message):
        if not _is_admin(m.from_user.id):
            return
        if m.from_user.id in _awaiting_video:
            url, n = _parse_cut(m.text)
            if not url:
                await m.answer("Это не похоже на ссылку. Пришли URL видео или нажми /start для отмены.")
                return
            _awaiting_video.discard(m.from_user.id)
            await _run_cut(bot, m.chat.id, url, n)
            return
        # разговорный помощник: отвечаем через Claude (подписка) + ловим заявки
        try:
            await bot.send_chat_action(m.chat.id, "typing")
        except Exception:
            pass
        res = await asyncio.to_thread(assistant.ask, m.text)
        reply = res["reply"]
        if res.get("is_request"):
            rid = store.add_request(m.text, res.get("request_summary"))
            reply += f"\n\n🗂 Записал в заявки #{rid} — посмотреть все: /заявки"
        await m.answer((reply or "Принял.")[:4000])

    return bot, dp


async def _amain():
    store.init_db()
    bot, dp = _build()
    print("[bot_photo] запущен. Команды в Telegram: /pending, /gen, /stats")
    await dp.start_polling(bot)


def main():
    asyncio.run(_amain())


if __name__ == "__main__":
    main()
