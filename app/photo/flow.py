# flow.py — связка шагов фото-завода в один конвейер.
# Используется и generator.py (пачка в очередь), и bot_photo.py (регенерация/постинг).
# Шаги: тема(дедуп) → текст(claude) → картинка(Flux) → рендер карточки(Pillow) → QA → очередь.
import os, uuid, random, time, json

import cfg
from photo import store, budget, topics, textgen, imagegen, qa, dedup, stock, pexels
from photo.render import quote_card, recipe_post
from photo.publishers import PUBLISHERS, ALBUM_PUBLISHERS


def _photo_cfg(c=None):
    return (c or cfg.load()).get("photo") or {}


def channels(c=None):
    """Список включённых каналов. Приоритет — channels.json (его пишет веб-пульт);
    фолбэк — photo.channels из config.json (миграция/совместимость)."""
    chans = cfg.load_channels()
    if chans is None:
        chans = _photo_cfg(c).get("channels") or []
    return [ch for ch in chans if ch.get("name") and ch.get("enabled", True)]


def channel_by_name(name, c=None):
    for ch in channels(c):
        if ch.get("name") == name:
            return ch
    return None


def _brand_for(ch, c=None):
    return ch.get("brand") or ch.get("target_tg") or _photo_cfg(c).get("brand") or ""


def _ai_label(c=None):
    """AI-лейбл на карточке. Для TG/VK не обязателен; включать для Meta/Pinterest."""
    return bool(_photo_cfg(c).get("ai_label", False))


# ---------- маскот (дед Пётр для рецептов) ----------
def _mascot_on(c=None):
    return bool(_photo_cfg(c).get("mascot", True))


def _mascot_ref(c=None):
    """Путь к референсу маскота. Из конфига photo.mascot_ref или дефолт в branding/."""
    p = _photo_cfg(c).get("mascot_ref") or ""
    if p and os.path.exists(p):
        return p
    cand = os.path.join(os.path.dirname(os.path.abspath(__file__)), "branding", "ded_petr_ref.png")
    return cand if os.path.exists(cand) else ""


def _mascot_scene(post):
    """Промпт для Kontext: тот же дед с референса подаёт это блюдо."""
    return ("The same elderly grandfather from the reference image (kind face, grey beard and mustache, "
            "mustard-yellow knitted sweater, linen apron) in his cozy rustic kitchen, smiling warmly at the camera, "
            "proudly holding and presenting a plate of the dish. Dish: " + (post.get("title") or "") + ". "
            + (post.get("image_prompt") or "") +
            " Keep his face, beard and clothes identical to the reference. Photorealistic, appetizing, warm soft light, "
            "no text, no letters, no watermark")


def _psy_bg_mode(c=None):
    """Источник фона психологии: "stock" (готовый пул CC0) или "flux" (генерация).
    По умолчанию stock — генерим только деда (рецепты), психология берёт спокойный пак."""
    return (_photo_cfg(c).get("psychology_bg") or "stock").lower()


def _gen_image(cid, niche, post, c, log):
    """Картинка-фон: рецепты — Kontext с дедом Петром; психология — стоковый пул (фоллбэк Flux)."""
    raw_path = os.path.join(store.MEDIA_DIR, f"{cid}_bg.png")
    ref = _mascot_ref(c)
    if niche == "recipes" and _mascot_on(c) and ref:
        imagegen.generate_kontext(_mascot_scene(post), ref, raw_path, log=log)
    elif niche == "psychology" and _psy_bg_mode(c) == "stock":
        if not stock.pick_bg(raw_path, niche="psychology", c=c, log=log):
            log("[flow] стоковый пул пуст — фоллбэк на Flux")
            imagegen.generate(post["image_prompt"], raw_path, log=log)
    else:
        imagegen.generate(post["image_prompt"], raw_path, log=log)
    return raw_path


def _render_card(cid, ch, niche, topic, post, raw_path, c, log):
    card_path = os.path.join(store.MEDIA_DIR, f"{cid}_card.png")
    brand = _brand_for(ch, c)
    if niche == "psychology":
        quote_card.render(post.get("card_text") or post.get("title", ""), card_path,
                          bg_path=raw_path, brand=brand, ai_label=_ai_label(c))
    else:  # recipes
        recipe_post.render(post.get("title", topic), card_path,
                           bg_path=raw_path, brand=brand, ai_label=_ai_label(c))
    return card_path


def _new_id():
    return uuid.uuid4().hex[:12]


# ---------- Дедуп-страж ----------
def _post_text_for_sig(post):
    """Текст поста для сигнатуры дедупа: заголовок + текст карточки + подпись."""
    return " ".join(p for p in (post.get("title"), post.get("card_text"),
                                post.get("caption")) if p)


def _dedup_eval(ch, niche, text, image_path, c, log=print):
    """Считает сигнатуру нового поста и ищет почти-дубль среди уже опубликованного.
    Возвращает (phash, text_sig, dup|None, mode)."""
    d = dedup.cfg_dedup(c)
    if not d.get("enabled"):
        return None, None, None, "off"
    phash, sig = dedup.signature(image_path, text, k=int(d["shingle_k"]))
    dup = dedup.find_duplicate(ch["name"], niche, phash, sig, c=c)
    if dup:
        log(f"[flow] {ch['name']}: похоже на дубль {dup}")
    return phash, sig, dup, d.get("mode", "warn")


# ---------- травел-ниша: альбом реальных фото (Pexels) ----------
def _generate_travel(ch, c, niche, locale, topic, t, log):
    """Травел-пост: текст (место/факты) + 3 реальных фото Pexels. Без рендера карточки.
    Альбом хранится в meta.images, image_path = первое фото (для превью)."""
    post = textgen.make_post(niche, topic, locale, log=log)
    cid = _new_id()
    query = post.get("search_query") or topic
    images = pexels.fetch_photos(query, cid, n=3, c=c, log=log)
    caption = post.get("caption") or ""
    base_meta = {"images": images, "search_query": query, "caption": caption,
                 "norm": t.get("norm")}
    if not images:
        store.add_post(cid, channel=ch["name"], niche=niche, locale=locale, topic=topic,
                       title=post.get("title"), text=caption, image_path=None,
                       meta=base_meta, status="failed")
        log(f"[flow] travel {cid}: фото не найдены по «{query}» → failed")
        return cid
    # QA — технический по первому фото (ловит битую/пустую загрузку)
    ok, issues = qa.run(images[0], expectation=f"travel: {topic}", card_text=None, cfg_=c, log=log)
    status = "pending" if ok else "failed"
    phash, sig, dup, mode = _dedup_eval(ch, niche, caption or topic, images[0], c, log)
    if dup and mode == "skip" and status == "pending":
        status = "rejected"
    base_meta.update({"qa_issues": issues, "phash": phash, "text_sig": sig, "dedup": dup})
    store.add_post(cid, channel=ch["name"], niche=niche, locale=locale, topic=topic,
                   title=post.get("title"), text=caption, image_path=images[0],
                   meta=base_meta, status=status)
    log(f"[flow] travel пост {cid} → {status} ({len(images)} фото)")
    return cid


# ---------- генерация одного поста ----------
def generate_one(ch, c=None, log=print):
    """Полный конвейер для одного поста выбранного канала. Кладёт пост в очередь (pending).
    Возвращает content_id или кидает исключение."""
    c = c or cfg.load()
    niche = ch["niche"]; locale = ch.get("locale", "ru")

    # 1) тема с дедупом
    t = topics.next_topic(niche, locale, log=log)
    topic = t["topic"]
    log(f"[flow] {ch['name']}: тема = {topic}")

    # травел-ниша — отдельный конвейер (реальные фото вместо генерации карточки)
    if niche == "travel":
        return _generate_travel(ch, c, niche, locale, topic, t, log)

    # 2) текст поста
    post = textgen.make_post(niche, topic, locale, log=log)

    # 3) картинка (Flux/Kontext) — киллсвитч/бюджет внутри imagegen
    cid = _new_id()
    raw_path = _gen_image(cid, niche, post, c, log)

    # 4) рендер карточки под нишу
    card_path = _render_card(cid, ch, niche, topic, post, raw_path, c, log)

    # 5) QA (технический всегда; VLM — если включён в конфиге)
    ok, issues = qa.run(card_path, expectation=f"{niche}: {topic}",
                        card_text=post.get("card_text"), cfg_=c, log=log)
    status = "pending" if ok else "failed"
    if not ok:
        log(f"[flow] QA не прошёл для {cid}: {issues}")

    # 5b) Дедуп-страж: сверяем картинку (по фону) и текст с уже опубликованным
    phash, sig, dup, mode = _dedup_eval(ch, niche, _post_text_for_sig(post), raw_path, c, log)
    if dup and mode == "skip" and status == "pending":
        status = "rejected"   # автопостер сочтёт как неудачу и перегенерит свежий пост

    # 6) в очередь
    store.add_post(
        cid, channel=ch["name"], niche=niche, locale=locale, topic=topic,
        title=post.get("title"), text=post.get("caption"), image_path=card_path,
        meta={"image_prompt": post["image_prompt"], "raw_image": raw_path,
              "card_text": post.get("card_text"), "qa_issues": issues, "norm": t.get("norm"),
              "phash": phash, "text_sig": sig, "dedup": dup},
        status=status)
    log(f"[flow] пост {cid} → {status}")
    return cid


def generate_batch(c=None, log=print, limit=None):
    """Обходит все каналы, генерит posts_per_run постов на каждый (с учётом max_images_per_run).
    limit — опц. потолок на ОБЩЕЕ число постов за вызов (для бот-команды /gen N)."""
    c = c or cfg.load()
    if not budget.is_enabled(c):
        log("[flow] фото-завод выключен (photo.enabled=false) — нечего генерить")
        return []
    made, cap = [], budget.max_per_run(c)
    if limit is not None:
        cap = min(cap, int(limit))
    for ch in channels(c):
        if ch.get("review_push"):          # ведётся пушером review_push.py, не автопостером
            continue
        n = int(ch.get("posts_per_run", 1))
        for _ in range(n):
            if len(made) >= cap:
                log(f"[flow] достигнут max_images_per_run={cap} — стоп")
                return made
            try:
                made.append(generate_one(ch, c, log=log))
            except Exception as e:
                log(f"[flow] ошибка генерации в {ch['name']}: {e}")
    return made


# ---------- конвейер-хелперы (для бот-команд) ----------
def generate_for_channel(channel_name, n, c=None, log=print):
    """Сгенерить n постов в очередь конкретного канала (учитывая max_images_per_run).
    Возвращает список content_id."""
    c = c or cfg.load()
    ch = channel_by_name(channel_name, c)
    if not ch:
        raise RuntimeError(f"канал {channel_name} не найден в конфиге")
    made, cap = [], budget.max_per_run(c)
    for _ in range(int(n)):
        if len(made) >= cap:
            log(f"[flow] достигнут max_images_per_run={cap} — стоп")
            break
        try:
            made.append(generate_one(ch, c, log=log))
        except Exception as e:
            log(f"[flow] ошибка генерации в {channel_name}: {e}")
    return made


def publish_pending(channel=None, draft=False, c=None, log=print):
    """Опубликовать ВСЕ посты из очереди (status=pending), опц. только для канала.
    Возвращает {content_id: results}."""
    c = c or cfg.load()
    out = {}
    for p in store.list_posts(status="pending", channel=channel, limit=999):
        try:
            out[p["content_id"]] = publish_one(p["content_id"], draft=draft, c=c, log=log)
        except Exception as e:
            out[p["content_id"]] = {"_error": str(e)}
            log(f"[flow] публикация {p['content_id']} ОШИБКА: {e}")
    return out


# ---------- регенерация (кнопка 🔁) ----------
def regenerate(content_id, what="all", c=None, log=print):
    """Перегенерить пост (тема сохраняется). what:
       "all"   — текст + картинка (по умолчанию);
       "text"  — только текст, фон переиспользуется (картинку не тратим);
       "image" — только картинка, текст сохраняется."""
    c = c or cfg.load()
    if what not in ("all", "text", "image", "place", "photos"):
        raise ValueError(f"what должно быть all|text|image|place|photos, а не {what!r}")
    post = store.get_post(content_id)
    if not post:
        raise RuntimeError(f"пост {content_id} не найден")
    ch = channel_by_name(post["channel"], c)
    if not ch:
        raise RuntimeError(f"канал {post['channel']} не найден в конфиге")
    niche = post["niche"]; locale = post["locale"]; topic = post["topic"]
    meta = {}
    try:
        meta = json.loads(post.get("meta") or "{}")
    except Exception:
        meta = {}

    # травел: place — другое место (свежая тема), photos — те же факты/текст + новые фото,
    # остальное (all/text/image) — то же место, новый текст + новые фото.
    if niche == "travel":
        if what == "place":
            t = topics.next_topic(niche, locale, log=log)
            topic = t["topic"]
            meta["norm"] = t.get("norm")
            store.update_post(content_id, topic=topic)
            log(f"[flow] travel regen place: новая тема = {topic}")

        if what == "photos":
            query = meta.get("search_query") or topic
            images = pexels.fetch_photos(query, content_id, n=3, c=c, log=log)
            if not images:
                store.update_post(content_id, status="failed", meta=meta)
                return content_id
            ok, issues = qa.run(images[0], expectation=f"travel: {topic}", card_text=None, cfg_=c, log=log)
            status = "pending" if ok else "failed"
            meta.update({"images": images, "qa_issues": issues})
            store.update_post(content_id, image_path=images[0], status=status, meta=meta)
            return content_id

        new = textgen.make_post(niche, topic, locale, log=log)
        query = new.get("search_query") or topic
        images = pexels.fetch_photos(query, content_id, n=3, c=c, log=log)
        caption = new.get("caption") or ""
        meta.update({"images": images, "search_query": query, "caption": caption})
        if not images:
            store.update_post(content_id, title=new.get("title"), text=caption,
                              image_path=None, status="failed", meta=meta)
            return content_id
        ok, issues = qa.run(images[0], expectation=f"travel: {topic}", card_text=None, cfg_=c, log=log)
        status = "pending" if ok else "failed"
        phash, sig, dup, mode = _dedup_eval(ch, niche, caption or topic, images[0], c, log)
        if dup and mode == "skip" and status == "pending":
            status = "rejected"
        meta.update({"qa_issues": issues, "phash": phash, "text_sig": sig, "dedup": dup})
        store.update_post(content_id, title=new.get("title"), text=caption,
                          image_path=images[0], status=status, meta=meta)
        return content_id

    # --- текст: новый или сохранённый ---
    if what in ("all", "text"):
        new = textgen.make_post(niche, topic, locale, log=log)
    else:  # image — текст не трогаем
        new = {"title": post.get("title"), "caption": post.get("text"),
               "card_text": meta.get("card_text"), "image_prompt": meta.get("image_prompt")}

    # image-реролл требует исходный image_prompt — без него FAL получит мусор
    if what == "image" and not new.get("image_prompt"):
        raise RuntimeError(f"пост {content_id}: в meta нет image_prompt — нечем перегенерить картинку")

    # --- фон: переиспользуем (text + старый фон цел) или генерим заново ---
    old_raw = meta.get("raw_image")
    if what == "text" and old_raw and os.path.exists(old_raw):
        raw_path = old_raw
        new["image_prompt"] = meta.get("image_prompt")   # держим prompt в паре с фоном
    else:
        raw_path = _gen_image(content_id, niche, new, c, log)

    card_path = _render_card(content_id, ch, niche, topic, new, raw_path, c, log)
    ok, issues = qa.run(card_path, expectation=f"{niche}: {topic}",
                        card_text=new.get("card_text"), cfg_=c, log=log)
    status = "pending" if ok else "failed"
    phash, sig, dup, mode = _dedup_eval(ch, niche, _post_text_for_sig(new), raw_path, c, log)
    if dup and mode == "skip" and status == "pending":
        status = "rejected"
    # сохраняем неизвестные поля meta (norm/reused и т.п.), перетирая лишь свои
    meta.update({"image_prompt": new.get("image_prompt"), "raw_image": raw_path,
                 "card_text": new.get("card_text"), "qa_issues": issues,
                 "phash": phash, "text_sig": sig, "dedup": dup})
    store.update_post(content_id, title=new.get("title"), text=new.get("caption"),
                      image_path=card_path, status=status, meta=meta)
    return content_id


# ---------- публикация (кнопка ✅ / авто) ----------
def publish_one(content_id, draft=False, jitter=True, c=None, log=print):
    """Публикует пост на площадки его канала. Идемпотентно: уже опубликованную площадку пропускает.
    Возвращает {platform: {ok, link|error}}."""
    c = c or cfg.load()
    post = store.get_post(content_id)
    if not post:
        raise RuntimeError(f"пост {content_id} не найден")
    ch = channel_by_name(post["channel"], c)
    if not ch:
        raise RuntimeError(f"канал {post['channel']} не найден в конфиге")

    image = post["image_path"]; caption = post.get("text") or ""
    images = store.post_images(post)          # альбом травел-ниши или [image_path]
    is_album = len(images) >= 2
    results = {}
    for plat in ch.get("platforms", []):
        if store.already_posted(content_id, plat):
            results[plat] = {"ok": True, "link": "(уже было)"}
            continue
        pub = ALBUM_PUBLISHERS.get(plat) if is_album else PUBLISHERS.get(plat)
        if not pub:
            results[plat] = {"ok": False, "error": f"нет публикатора '{plat}'"}
            continue
        try:
            if plat == "tg":
                if is_album:
                    res = pub(images, caption, target=ch.get("target_tg"), cfg_=c, draft=draft)
                else:
                    res = pub(image, caption, target=ch.get("target_tg"), cfg_=c, draft=draft)
            elif plat == "vk":
                # Защита от кросс-постинга: без явного vk_group_id канала НЕ публикуем —
                # иначе vk.py скатится на верхнеуровневый vk_group_id (это группа видео-завода).
                gid = ch.get("vk_group_id")
                if not gid:
                    results[plat] = {"ok": False, "error":
                                     f"у канала '{ch['name']}' не задан vk_group_id — VK пропущен "
                                     "(защита от постинга в чужую группу)"}
                    log(f"[flow] {content_id} → vk ПРОПУЩЕН: нет vk_group_id у {ch['name']}")
                    continue
                if is_album:
                    res = pub(images, caption, group_id=gid, cfg_=c,
                              draft=draft, token=ch.get("vk_token"))
                else:
                    res = pub(image, caption, group_id=gid, cfg_=c,
                              draft=draft, token=ch.get("vk_token"))
            elif plat == "pinterest":
                board = ch.get("pinterest_board_id") or c.get("pinterest_board_id")
                if not board:
                    results[plat] = {"ok": False, "error":
                                     f"у канала '{ch['name']}' не задан pinterest_board_id — Pinterest пропущен"}
                    log(f"[flow] {content_id} → pinterest ПРОПУЩЕН: нет board_id у {ch['name']}")
                    continue
                if is_album:
                    res = pub(images, caption, board_id=ch.get("pinterest_board_id"),
                              token=ch.get("pinterest_token"), cfg_=c, draft=draft, title=post.get("title"))
                else:
                    res = pub(image, caption, board_id=ch.get("pinterest_board_id"),
                              token=ch.get("pinterest_token"), cfg_=c, draft=draft, title=post.get("title"))
            else:
                res = pub(image, caption, cfg_=c, draft=draft)
            if not draft:
                store.record_target(content_id, plat, res.get("post_id"), res.get("link"))
            results[plat] = {"ok": True, "link": res.get("link")}
            log(f"[flow] {content_id} → {plat}: {res.get('link')}")
        except Exception as e:
            results[plat] = {"ok": False, "error": str(e)}
            log(f"[flow] {content_id} → {plat} ОШИБКА: {e}")
        if jitter and not draft:
            time.sleep(random.uniform(2, 8))  # анти-спам джиттер между площадками

    # Дедуп-страж: запоминаем сигнатуру реально опубликованного поста
    if not draft and any(v.get("ok") for v in results.values()):
        try:
            meta = json.loads(post.get("meta") or "{}")
            phash, sig = meta.get("phash"), meta.get("text_sig")
            if phash is None and sig is None:   # старый пост без сигнатуры — пересчитать
                text = " ".join(p for p in (post.get("title"), meta.get("card_text"),
                                            post.get("text")) if p)
                phash, sig = dedup.signature(meta.get("raw_image") or image, text)
            dedup.remember(content_id, post["channel"], post["niche"], phash, sig)
        except Exception as e:
            log(f"[flow] дедуп: не смог запомнить сигнатуру {content_id}: {e}")
    return results
