# Травел-ниша (альбом из реальных фото) — план

**Goal:** новый тип контента — пост из 3 реальных фото места (Pexels) + факт-подпись, ниша `travel`, режим review.

**Решения:** фото — Pexels (ключ в секретном config.json, нужен браузерный User-Agent — Cloudflare); 3 фото; review-first (канал travel_ru, VK-only, mode=review, сейчас enabled=false). Ревью переиспользует `/pending` в боте.

**Архитектура:** travel-пост хранит список фото в `meta.images` (+ `image_path`=первое для превью). `flow.generate_one` для travel: тема→текст(travel)→3 фото Pexels→в очередь, БЕЗ рендера карточки. `flow.publish_one`: если есть `meta.images` (≥2) — публикуем альбомом. Публикаторы TG/VK получают `publish_album`.

**Шаги (каждый — коммит, TDD на моках):**
1. `photo/pexels.py` — `search(query,n)`→urls, `fetch_photos(query,cid,n)`→локальные пути. UA браузера, ключ `cfg pexels_api_key`.
2. ниша `travel` в niches.json (сид) + `textgen` travel-ветка: схема `{title, caption, search_query}`, подпись формата 🏛📍/факты/когда ехать, search_query — английский для Pexels.
3. `store`: travel-пост кладёт `meta.images=[пути]`, `image_path`=images[0]; хелпер `get_images(post)`.
4. `flow.generate_one`: ветка `niche=="travel"` — fetch_photos, без `_render_card`, QA по первому фото, дедуп по тексту.
5. публикаторы: `tg.publish_album(paths,caption,...)` (sendMediaGroup), `vk.publish_album(...)` (несколько attachments); `flow.publish_one` зовёт альбом при images≥2.
6. бот `/pending`: превью альбомом (sendMediaGroup), если у поста есть images.
7. деплой → niches travel + travel-ветки → включить travel_ru → живой пост на ревью админу.

**Тесты:** pexels (моки urlopen/_download), textgen travel (мок brain), store images roundtrip, flow travel (моки pexels+textgen+brain), publish album (моки API).
