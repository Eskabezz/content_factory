# topics.py — генератор идей постов с дедупом (чтобы завод не повторялся).
# Просит мозг выдать пачку конкретных тем под нишу, нормализует их и выбирает
# первую, которой ещё не было (store.topics). Найденную тему фиксирует в БД.
import re

import cfg
import brain
from photo import store

# мини-набор стоп-слов — выкидываем при нормализации, чтобы «борщ» == «вкусный борщ».
_STOP = {
    "и", "в", "во", "на", "с", "со", "по", "из", "для", "от", "до", "за",
    "о", "об", "про", "как", "что", "это", "а", "но", "или", "же", "бы",
    "the", "a", "an", "of", "for", "to", "with", "how",
    "рецепт", "блюдо", "пост", "тема", "вкусный", "вкусная", "вкусное",
    "простой", "простая", "лёгкий", "лёгкая", "топ",
}

# набор схем под нишу — мозгу проще выдать строго список строк.
_SCHEMA = {
    "type": "object",
    "properties": {
        "topics": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["topics"],
    "additionalProperties": False,
}


def _norm(s):
    """Нормализует тему для дедупа: нижний регистр, убрать пунктуацию,
    схлопнуть пробелы, выкинуть стоп-слова."""
    s = (s or "").lower().replace("ё", "е")
    s = re.sub(r"[^\w\s]", " ", s, flags=re.UNICODE)   # пунктуация → пробел
    words = [w for w in s.split() if w and w not in _STOP]
    return " ".join(words)


def _niche_prompt(niche):
    """Шаблон темы из niches.json по id ниши. None — если ниши нет/неактивна."""
    for n in (cfg.load_niches() or []):
        if n.get("id") == niche and n.get("active", True):
            return (n.get("prompt") or "").strip() or None
    return None


def _prompt(niche, locale, recent, harder=False):
    """Промпт под нишу. recent — список уже использованных тем (НЕ повторять).
    Шаблон берётся из niches.json (веб-пульт); фолбэк — зашитые ветки."""
    what = _niche_prompt(niche)
    if not what:
        if niche == "recipes":
            what = ("12 КОНКРЕТНЫХ и разнообразных блюд/рецептов для коротких постов "
                    "(конкретные блюда, а не категории: например «сырники с изюмом», "
                    "а не «завтраки»). Разные кухни, типы (супы, горячее, выпечка, салаты, напитки).")
        elif niche == "psychology":
            what = ("12 КОНКРЕТНЫХ и разнообразных тем коротких постов про психологию, "
                    "отношения и самочувствие (например «как ставить границы с близкими»). "
                    "БЕЗ медицинских диагнозов и без советов по лечению.")
        else:
            what = f"12 КОНКРЕТНЫХ и разнообразных тем коротких постов для ниши «{niche}»."

    harder_line = ""
    if harder:
        harder_line = ("\nПрошлый список не подошёл — дай БОЛЕЕ нишевые, необычные, "
                       "неочевидные варианты.")

    avoid = ""
    if recent:
        lst = "; ".join(recent[:200])
        avoid = f"\nНЕ повторять эти (уже были): {lst}"

    return (
        f"Ты — контент-редактор. Придумай {what} "
        f"Язык — {locale}. Каждая тема — короткая формулировка без кавычек и нумерации."
        f"{harder_line}{avoid}\n"
        'Верни СТРОГО JSON по схеме {"topics":[ ... ]} — без markdown и пояснений.'
    )


def _ask(niche, locale, model, log, harder=False):
    """Запрос пачки тем у мозга → список строк (может быть пустым)."""
    recent = store.recent_topics(niche, locale)
    data = brain.ask_claude(_prompt(niche, locale, recent, harder=harder),
                            schema=_SCHEMA, model=model, log=log, tag="topics")
    topics = (data or {}).get("topics") or []
    return [t for t in topics if isinstance(t, str) and t.strip()]


def _pick_unseen(niche, locale, topics):
    """Возвращает (topic, norm) первой невиданной темы или None."""
    for t in topics:
        norm = _norm(t)
        if not norm:
            continue
        if not store.topic_seen(niche, locale, norm):
            return t, norm
    return None


def next_topic(niche, locale="ru", model=None, log=print):
    """Выбирает свежую (не повторявшуюся) тему поста и фиксирует её в БД.
    Возвращает {"topic": <исходная>, "norm": <norm>, "meta": {...}}."""
    topics = _ask(niche, locale, model, log)
    found = _pick_unseen(niche, locale, topics)
    meta = {"reused": False}

    if found is None:
        # все 12 уже были — один повторный, более нишевый запрос.
        log("[topics] все темы повторяются — прошу более нишевые")
        topics2 = _ask(niche, locale, model, log, harder=True)
        found = _pick_unseen(niche, locale, topics2)
        topics = topics2 or topics

    if found is None:
        # опять всё занято — не падаем, берём первую (с пометкой).
        if not topics:
            raise RuntimeError("мозг не вернул ни одной темы")
        topic = topics[0]
        norm = _norm(topic) or topic.strip().lower()
        meta["reused"] = True
        log("[topics] свежих тем не нашлось — возвращаю первую с пометкой reused")
    else:
        topic, norm = found

    store.add_topic(niche, locale, norm, topic)
    return {"topic": topic, "norm": norm, "meta": meta}


if __name__ == "__main__":
    store.init_db()
    try:
        print(next_topic("psychology"))
    except Exception as e:
        print("ошибка:", e)
