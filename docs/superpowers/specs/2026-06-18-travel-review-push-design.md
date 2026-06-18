# Плановый пуш travel-постов на согласование в Telegram

Дата: 2026-06-18
Статус: согласован, готов к плану реализации

## Задача

Сейчас travel-посты (ниша `travel`, канал `travel_ru`) генерятся общим автопостером в
очередь `pending` (режим `review`) и **молча там копятся** — чтобы их увидеть, нужно вручную
звать `/pending` в боте. Юзер хочет, чтобы бот **сам в заданное время** присылал ему в Telegram
готовый travel-пост на согласование, и он одним тапом либо **подтверждал** (публикация в VK),
либо **заменял** — на другое место или на другие фото.

## Цели

- Бот сам, по расписанию, шлёт админу travel-пост (альбом 3 фото + подпись) с кнопками.
- Кнопки: `✅ Подтвердить` (опубликовать в VK), `🔁 Другое место` (новый пост целиком),
  `🔁 Другие фото` (тот же текст, перекачать фото). Кнопки «Отклонить» нет.
- Частота пуша = `posts_per_day` канала (для travel_ru сейчас **3**), в слотах **10:00 / 15:00 / 20:00 МСК**.
- Публикация — **только VK** (как сейчас, группа 239652111, глобальный user-токен).

## Не-цели (v1)

- Публикация travel в Telegram-канал (только VK).
- Авто-чистка старых неотработанных `pending`-кандидатов (отложено; см. «Отложено»).
- Обобщение на другие ниши помимо travel (механика общая через флаг канала, но в проде только travel_ru).

## Текущее состояние (что уже есть и переиспользуется)

- `flow.generate_one(ch)` → для travel зовёт `_generate_travel`: текст (`textgen.make_post`) +
  3 фото Pexels (`pexels.fetch_photos`), кладёт `pending`-пост (`meta.images` = альбом,
  `image_path` = первое фото). Тема выбирается `topics.next_topic` с дедупом мест.
- `flow.publish_one(cid)` публикует пост по платформам канала; для альбома — `ALBUM_PUBLISHERS["vk"]`.
  Это и есть действие кнопки `✅` (уже работает через `p:approve`).
- `flow.regenerate(cid, what)` — для travel **игнорирует `what`** и всегда делает «то же место,
  новый текст + новые фото».
- `bot_photo` — постоянно живущий бот (aiogram polling). `_send_post` умеет альбом
  (`sendMediaGroup` + отдельное сообщение с кнопками). `on_cb` (`F.data.startswith("p:")`)
  обрабатывает `approve`/`reject`/`regen`/`regen_text`/`regen_image`. Колбэки видео-дрипа
  (`vc:next`) — образец «толкач шлёт, бот ловит».
- Видео-дрип: `app/video/drip.py` шлёт сырым Telegram API (`requests`) + systemd-таймер на VPS —
  образец планового пуша.

## Архитектура (выбранный подход)

Выделенный пушер + systemd-таймер (как видео-дрип). Генерация происходит в момент пуша;
travel исключается из общего автопостера, чтобы не было дублей. Тапы по кнопкам ловит уже
работающий процесс `bot_photo`.

### Компоненты

**1. Флаг канала `review_push: bool` (на travel_ru = `true`).**
- Эффект А: `flow.generate_batch` пропускает каналы с `review_push=true` (их ведёт пушер).
- Эффект Б: пушер берёт только каналы с `review_push=true`.
- Дефолт `false` → поведение остальных каналов не меняется. Флаг выставляется в `channels.json`
  (через веб-пульт или вручную), схема канала в `control/store.py` дополняется дефолтом.

**2. `flow.regenerate` — новые travel-ветки** (обратная совместимость со старым `"all"` сохраняется):
- `what="place"` → `topics.next_topic(niche, locale)` даёт **новую** тему (дедуп мест),
  затем новый текст + новые фото; `update_post` с новым `topic`, `title`, `text`, `image_path`,
  `meta.images`, `meta.norm`.
- `what="photos"` → `topic`/`title`/`text` сохраняем; перекачиваем только 3 фото Pexels по
  `meta.search_query` (фолбэк на `topic`); `update_post` обновляет лишь `image_path` + `meta.images`.
- `what in ("all","text","image")` для travel остаётся как сейчас (то же место, новый текст+фото).

**3. `app/photo/review_push.py` — `push_round(c=None, log=print) -> dict`.**
Для каждого канала с `review_push=true`:
- проверка Credit Meter (`credit_meter.can_run_batch(1)`); при мягком стопе — лог + пропуск;
- `cid = flow.generate_one(ch)`; если итоговый статус не `pending` (QA/Pexels/дедуп) — лог,
  опц. короткий алерт админу «не смог собрать travel-пост, попробую в след. слот»;
- если `pending` — отправка превью админу: `sendMediaGroup` (3 фото, подпись на первом) +
  `sendMessage` с travel-клавиатурой. Отправка сырым Telegram API (`requests`), как в `drip.py`.
- Возвращает сводку `{channel: status}`. Один пост за прогон на канал (`posts_per_run` не наращиваем —
  каденс задаёт таймер).

Токены: `tg_photo_bot_token or tg_bot_token`, `tg_admin_id` — те же, что у дрипа/бота.

**4. `bot_photo` — правки:**
- `_kb_travel(cid)`: ряд 1 `✅ Подтвердить` (`p:approve:{cid}`), ряд 2 `🔁 Другое место`
  (`p:regen_place:{cid}`) и `🔁 Другие фото` (`p:regen_photos:{cid}`). Без `reject`.
- `_send_post` выбирает клавиатуру по нише: travel → `_kb_travel`, иначе существующая `_kb`.
  (Следствие: `/pending` для travel тоже покажет новые кнопки — желаемо.)
- `on_cb`: добавить ветки `regen_place` → `regenerate(cid, "place")` и `regen_photos`
  → `regenerate(cid, "photos")`; обе после регена переотправляют превью через `_send_post`.
  `approve` не трогаем. Парсинг `_, action, cid = cq.data.split(":", 2)` уже поддерживает новые action.

**5. VPS (деплой, по образцу существующих юнитов):**
- `deploy/zavod-travel-review.service` (User=zavod, HOME=/var/lib/zavod, ExecStart →
  `run_travel_review.sh`, `OnFailure=zavod-alert@`).
- `deploy/zavod-travel-review.timer` — `OnCalendar`: `*-*-* 10:00 Europe/Moscow`,
  `15:00`, `20:00`. `Persistent=true` (с оговоркой: пропущенный слот наверстается — допускаем).
- Обёртка `run_travel_review.sh` (PATH с `~/.local/bin:/usr/local/bin` — иначе `claude` не найдётся,
  т.к. генерация дёргает мозг). Аналог `run_video_drip.sh`.
- travel_ru в `channels.json` на VPS получает `review_push: true`.

## Поток данных

```
zavod-travel-review.timer (10/15/20 МСК)
  → run_travel_review.sh → review_push.push_round()
      → credit_meter.can_run_batch(1)
      → flow.generate_one(travel_ru)  [topic дедуп → текст → 3 фото Pexels → pending]
      → Telegram sendMediaGroup + sendMessage(_kb_travel) админу
  ── юзер тапает ──
     ✅ Подтвердить  → (bot_photo on_cb approve) flow.publish_one → VK
     🔁 Другое место → regenerate(cid,"place")  → переотправка превью
     🔁 Другие фото  → regenerate(cid,"photos") → переотправка превью
```

## Обработка ошибок

- Сбой генерации (мозг/Pexels пустой/QA) → пост `failed`, в TG не уходит; лог + (опц.) короткое
  уведомление админу. `OnFailure` ловит только ненулевой код процесса.
- Мягкий стоп Credit Meter → пропуск прогона с логом (не падаем).
- Сбой отправки в TG → лог, без публикации; следующий слот пришлёт свежий.
- Куки YouTube тут ни при чём (Pexels по HTTP с браузерным UA).
- Фикс ретрая мозга (`brain.py`, коммит 36d2504) уже снижает риск разового таймаута при генерации.

## Тестирование (unittest, по образцу существующих тестов)

- `test_regen.py`: `regenerate(cid,"place")` берёт новую тему и обновляет topic/text/images;
  `regenerate(cid,"photos")` сохраняет title/text, меняет только `meta.images` (мок `topics.next_topic`,
  `textgen.make_post`, `pexels.fetch_photos`, `qa.run`).
- `test_flow_channels_source.py`/новый: `generate_batch` пропускает канал с `review_push=true`.
- Новый `test_review_push.py`: `push_round` зовёт `generate_one`, при `pending` шлёт альбом и строит
  callback_data `p:approve|p:regen_place|p:regen_photos` (мок `requests`/отправки, `flow.generate_one`).
- `bot_photo` (async, по образцу `test_clip_next.py`): `on_cb` с `regen_place`/`regen_photos` зовёт
  `regenerate` с верным `what` и переотправляет превью; `_send_post` для travel-поста использует
  `_kb_travel`.

## Отложено (возможные следующие шаги)

- Авто-чистка старых неотработанных `pending` travel-кандидатов + их фото на диске (TTL).
- Публикация travel в Telegram-канал (доп. платформа).
- Обобщение пушера на другие review-ниши при появлении.
