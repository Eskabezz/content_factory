# Фото-контент-завод (модуль `photo/`)

Фабрика фото-постов с AI-картинками (Flux) для Telegram + VK. Ниши: рецепты, психология.
Режим на старте — **очередь на подтверждение** (бот с кнопками ✅/🔁/❌), потом автопилот.

## Архитектура (два процесса)
- `generator.py` — по расписанию (Task Scheduler / cron): генерит пачку постов в очередь.
- `bot_photo.py` — постоянно живёт: модерация и постинг.

Поток: тема (дедуп) → текст (claude) → картинка (Flux API) → карточка (Pillow) → QA → очередь → ✅ → площадки.
Единое состояние — SQLite (`%LOCALAPPDATA%\zavod\photo\photo.db`), картинки — рядом в `media/`.

## Модули
ядро: `store.py` (SQLite+идемпотентность), `budget.py` (бюджет-киллсвитч), `topics.py` (идеи+дедуп),
`qa.py` (технич.+VLM); конвейер: `textgen.py`, `imagegen.py`, `render/` (quote_card, recipe_post),
`publishers/` (tg, vk); связка: `flow.py`; входы: `generator.py`, `bot_photo.py`.
Мозг — общий `brain.ask_claude()` (claude по подписке). Рендер — Pillow (`gen_branding.py`).

## Что нужно вписать, чтобы запустить (СЕКРЕТЫ — в `%LOCALAPPDATA%\zavod\config.json`, плоско)
- `flux_api_key` — ключ fal.ai (https://fal.ai, картинки Flux dev).
- `vk_token` — ПОЛЬЗОВАТЕЛЬСКИЙ токен со scope **`photos,wall,groups,offline`** (старый видео-токен без `photos` не подойдёт — перевыпусти).
- `tg_bot_token`, `tg_admin_id` — бот (@BotFather) и твой Telegram id (только ты управляешь ботом).

В `app/config.json` (не-секреты, секция `photo`):
- `"enabled": true` — ГЛАВНЫЙ рубильник (по умолчанию `false`, ничего не генерит).
- по каждому каналу заполнить `target_tg` (напр. `@my_channel`, бот — админ канала), `vk_group_id`, `brand`.
- лимиты: `daily_budget_usd`, `max_images_per_run`, `posts_per_run`.

## Запуск
```
# проверка (без сети/секретов):
python app/photo/selftest.py

# сгенерить пачку в очередь:
set PYTHONPATH=...\app && python app/photo/generator.py

# бот-модерация (держать запущенным):
python app/photo/bot_photo.py        # в TG: /pending, /gen, /stats
```
Интерпретатор: `C:\Users\YOU\AppData\Local\Programs\Python\Python311\python.exe`.

## Перенос на сервер (VPS, без GPU)
Картинки через API → видеокарта не нужна, хватит дешёвого Linux-VPS.
Скопировать папку → поставить Claude Code CLI + `claude setup-token` (в `claude_oauth_token`) →
заменить Task Scheduler на `cron`/systemd для `generator.py`, `bot_photo.py` держать через systemd.

## Автопилот (волна 2 — сделано)
- `autopost.py` — один «срез»: генерит пост с QA-ретраями и постит вживую в TG+VK; дневная норма `posts_per_day` на канал; бюджет/киллсвитч в `budget.py`.
- Планировщик Windows: задача **ZavodPhotoAutopost** — ежедневно 10:00, повтор каждые 150 мин в течение 11ч (≈10:00–20:00) → 5 рецептов + 5 психологии в день. Перерегистрация: `python tmp/register_task.py` или `schtasks /query /tn ZavodPhotoAutopost`.
- `notify.py` — алерты/сводка админу в Telegram после каждого среза.
- `stats.py` — сбор VK просмотров/лайков/подписчиков + TG подписчиков в SQLite (вызывается из autopost).
- `dashboard_web.py` — локальный дашборд `http://127.0.0.1:8765` (запуск: `run_dashboard.bat`). Показывает посты, просмотры VK, подписчиков, бюджет.
- Лаунчеры: `run_autopost.bat`, `run_dashboard.bat`, `run_photo_bot.bat` (ручная модерация при желании).
- Конфиг автопилота: `photo.channels[].mode="auto"`, `posts_per_day`, `photo.daily_budget_usd`, `photo.max_images_per_run`.

## Дальше (волны 2-3, заложено, выключено)
EN-локаль (перевод подписи), Дзен/Pinterest/Meta/X (новые публикаторы), карусели рецептов,
VLM-QA (`photo.vlm_qa: true`) перед включением полного автопилота (`mode: auto`).
