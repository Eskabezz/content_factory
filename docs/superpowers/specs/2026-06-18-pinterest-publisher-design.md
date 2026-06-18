# DIY-публикация в Pinterest (EN-травел)

Дата: 2026-06-18
Статус: согласован подход (Вариант 2 — ростовой задел), готов к ревью спеки

## Задача

Свой паблишер в Pinterest (без Metricool): EN-травел-посты генерятся заводом, по расписанию
приходят админу в Telegram на согласование (как travel-review-пуш) и по `✅` публикуются пином
в Pinterest. Цель сейчас — **наращивание вечнозелёного актива/аудитории**, НЕ монетизация
(приём денег из-за рубежа пока не решён — см. «Не-цели»).

## Цели

- Новый паблишер `pinterest` в существующей схеме `publishers/` (как `vk`/`tg`).
- Новый канал `travel_en` (niche=travel, locale=en, platform=pinterest, `review_push=true`).
- Переиспользовать уже задеплоенный `review_push`-пушер + TG-согласование (`✅`/`🔁 место`/`🔁 фото`).
- Публикация пина из фото поста (base64 файла — хостинг НЕ нужен) на заданную доску.
- Авто-обновление access-токена по refresh-токену (чтобы не ловить «протух токен» руками).
- Задел: per-channel `pinterest_board_id`/`pinterest_token` под будущие доски/аккаунты/ниши.

## Не-цели (этот спек)

- Threads, Instagram, рецепты (Flux) — отдельно позже (Threads требует публичный URL медиа + ревью Meta).
- Любая монетизация: affiliate-ссылки, баннеры, лендинги, приём денег. Это ростовой задел.
- Свой хостинг медиа (для Pinterest не нужен — base64).
- Мульти-картиночные карусели-пины (v1 = один пин из первого фото поста).
- Аналитика Pinterest (insights) — позже.
- Отдельная таблица `scheduled_posts` — НЕ нужна, переиспользуем очередь posts + `review_push`.

## Текущее состояние (переиспользуем)

- `publishers/__init__.py`: `PUBLISHERS={"tg":...,"vk":...}`, `ALBUM_PUBLISHERS={...}`; каждый паблишер —
  `publish_photo(image_path, caption, ...)` / `publish_album(image_paths, caption, ...)`.
- `flow.publish_one(content_id)` берёт `ch["platforms"]`, для альбома зовёт `ALBUM_PUBLISHERS[plat]`,
  иначе `PUBLISHERS[plat]`; идемпотентно (`already_posted`/`record_target`).
- `review_push.push_round` (задеплоен 2026-06-18): для каналов с `review_push=true` генерит пост и шлёт
  админу альбом + кнопки; `✅`→`publish_one`. См. `2026-06-18-travel-review-push-design.md`.
- `_generate_travel` (flow.py): текст (`textgen.make_post`) + 3 фото Pexels (локальные пути в `meta.images`).
- Секреты — в локальном `%LOCALAPPDATA%\zavod\config.json` (на VPS — вне OneDrive), не в репо.

## Архитектура

Pinterest = ещё один паблишер + новый канал `travel_en` с `review_push=true`. Никакой новой механики
расписания/согласования — только коннектор, канал и EN-подписи.

### Компоненты

**1. `app/photo/publishers/pinterest.py`**
- `publish_photo(image_path, caption, board_id=None, cfg_=None, draft=False, token=None, title=None, link=None) -> dict`
  - Резолв токена: `token` (per-channel) → `cfg pinterest_token`. Резолв доски: `board_id` → `cfg pinterest_board_id`.
  - `draft=True` → не публиковать, вернуть `{"ok": True, "link": "(draft)"}` (как у других паблишеров).
  - Тело пина: `board_id`, `title` (≤100, опц.), `description`=caption (≤800), опц. `link`,
    `media_source={"source_type":"image_base64","content_type":"image/jpeg","data":<base64 файла>}`.
  - POST `https://api.pinterest.com/v5/pins`, заголовок `Authorization: Bearer <token>`.
  - На 401 → один авто-рефреш токена (`_access_token(cfg, force=True)`) и повтор.
  - Возврат: `{"ok":True,"post_id":<id>,"link":"https://pinterest.com/pin/<id>"}` или `{"ok":False,"error":...}`.
- `publish_album(image_paths, caption, **kw) -> dict` — пинит ПЕРВОЕ фото (`image_paths[0]`) через `publish_photo`
  (Pinterest API = одна картинка на пин; мульти-пин — отложено).
- `_access_token(cfg_, force=False) -> str` — отдаёт `cfg pinterest_token`; при `force` (или истёк) — рефреш:
  POST `https://api.pinterest.com/v5/oauth/token` (Basic-auth `app_id:app_secret`,
  `grant_type=refresh_token`, `refresh_token=cfg pinterest_refresh_token`) → новый access-токен,
  сохранить в локальный config (`cfg.set`/перезапись). При провале — `notify` админу + RuntimeError.

**2. `app/photo/publishers/__init__.py`** — `PUBLISHERS["pinterest"]=pinterest.publish_photo`,
   `ALBUM_PUBLISHERS["pinterest"]=pinterest.publish_album`.

**3. Конфиг** (локальный `config.json`, секреты): `pinterest_token`, `pinterest_refresh_token`,
   `pinterest_app_id`, `pinterest_app_secret`, `pinterest_board_id` (дефолтная доска).
   Per-channel (задел): `pinterest_board_id`, `pinterest_token` в записи канала переопределяют глобальные.

**4. Канал `travel_en`** (channels.json): `{name:"travel_en", niche:"travel", locale:"en",
   platforms:["pinterest"], review_push:true, pinterest_board_id:"<id>", posts_per_day:N, enabled:true}`.
   `store._infer_platforms`: добавить — pinterest, если задан board_id (или явный список). `flow.publish_one`
   для pinterest читает `ch.get("pinterest_board_id")`/`ch.get("pinterest_token")` и прокидывает в паблишер.

**5. EN-подписи** — `textgen` travel-ветка под `locale="en"`: английская `caption` + английский `search_query`
   (для Pexels). Проверить/дополнить, чтобы при locale=en промпт требовал English.

### Поток данных

```
zavod-travel-review.timer → review_push.push_round()
  → для travel_en: generate_one (EN-текст + 3 фото Pexels, pending)
  → альбом + кнопки админу в TG
  ── ✅ Подтвердить ──→ publish_one → ALBUM_PUBLISHERS["pinterest"]
       → pinterest.publish_photo(images[0], caption, board_id, token)
       → POST v5/pins (base64) → пин создан, ссылка в ответе админу
  ── 🔁 место/фото ──→ regenerate (как есть) → перепоказ
```

## Пререквизиты (чек-лист для юзера — Фаза 0, без них код не поедет)

1. Pinterest **бизнес-аккаунт** (конвертировать личный или завести).
2. developer.pinterest.com → создать app → получить `app_id` + `app_secret`.
3. OAuth-авторизация приложения со scope `pins:write, boards:read, user_accounts:read, pins:read`
   → получить `access_token` + `refresh_token`.
4. Создать доску под травел → узнать `board_id` (через UI или GET `v5/boards`).
5. Передать в локальный config: `pinterest_token`, `pinterest_refresh_token`, `pinterest_app_id`,
   `pinterest_app_secret`, `pinterest_board_id`.
   - Для постинга в СВОЙ аккаунт хватает trial-доступа; тяжёлое app-review (как у Threads) НЕ требуется.

## Обработка ошибок

- 401/протух токен → авто-рефреш и один повтор; рефреш не вышел → алерт админу (`photo/notify.py`) + понятная ошибка.
- Пин не создался (4xx/5xx) → `{"ok":False,"error":...}`; `publish_one` уже репортит ошибку платформы в ответе на `✅`.
- Нет токена/доски в конфиге → `{"ok":False,"error":"нет pinterest_token/board_id"}`, без краша.
- Pexels/мозг при генерации — как в существующем travel-флоу (pending/failed), пушер не падает.

## Тестирование (unittest, по образцу `test_publish_guard.py`/`test_review_push.py`)

- `test_pinterest.py`: `publish_photo` строит верный payload (board_id, `media_source.image_base64`,
  description=caption, Bearer-заголовок) — мок `requests`; `draft=True` не шлёт; 401→рефреш→повтор;
  отсутствие токена/доски → `{ok:False}` без исключения. `publish_album` пинит `image_paths[0]`.
- `publish_one` роутит платформу `pinterest` (мок `ALBUM_PUBLISHERS["pinterest"]`), прокидывает board_id/token из канала.
- `review_push`/`generate_batch` — travel_en подхватывается пушером (review_push=true) и пропускается автопостером.
- textgen travel при locale=en возвращает английскую caption (мок мозга — проверка, что в промпт ушёл English).

## Отложено (следующие шаги)

- Threads (нужен публичный URL медиа + ревью Meta; и Meta заблокирована в РФ — постинг через VPN/иностр. аккаунт).
- Рецепты на Pinterest (Flux-картинки — base64 тоже сработает; вопрос только EN-подписей).
- Мульти-пин/карусель, аналитика Pinterest, мульти-аккаунт.
- Монетизация (affiliate/лендинг/приём денег из-за рубежа) — отдельный трек, см. обсуждение.
