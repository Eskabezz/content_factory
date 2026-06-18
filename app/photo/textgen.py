# textgen.py — генерация текста поста под нишу через мозг (brain.ask_claude).
# Две схемы: recipes (рецепт + аппетитное фото блюда) и psychology (мысль на карточке
# + спокойный фон). Картиночный промпт всегда АНГЛИЙСКИЙ и без текста на картинке.
import brain

# схема под рецепты: заголовок + полная подпись + англ. промпт для Flux.
_SCHEMA_RECIPES = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "caption": {"type": "string"},
        "image_prompt": {"type": "string"},
    },
    "required": ["title", "caption", "image_prompt"],
    "additionalProperties": False,
}

# схема под психологию: заголовок + текст карточки + подпись + англ. промпт.
_SCHEMA_PSY = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "card_text": {"type": "string"},
        "caption": {"type": "string"},
        "image_prompt": {"type": "string"},
    },
    "required": ["title", "card_text", "caption", "image_prompt"],
    "additionalProperties": False,
}

# схема под путешествия: название места + готовая подпись + АНГЛ. поисковый запрос для Pexels.
_SCHEMA_TRAVEL = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "caption": {"type": "string"},
        "search_query": {"type": "string"},
    },
    "required": ["title", "caption", "search_query"],
    "additionalProperties": False,
}


def _prompt_recipes(topic, locale):
    return (
        f"Ты — фуд-блогер. Сделай пост-рецепт на тему «{topic}». Язык контента — {locale}.\n"
        "Верни JSON с полями:\n"
        "- title: короткое название блюда (без кавычек);\n"
        "- caption: ПОЛНАЯ подпись поста: 1-2 предложения интро, затем блок «Ингредиенты:» "
        "списком (каждый с новой строки), затем блок «Приготовление:» нумерованными шагами, "
        "в конце 5-8 хэштегов;\n"
        "- image_prompt: АНГЛИЙСКИЙ промпт для Flux — фотореалистичное аппетитное фото готового "
        "блюда, professional food photography, natural light, shallow depth of field; "
        'ОБЯЗАТЕЛЬНО добавь в конце "no text, no letters, no watermark".\n'
        "Верни СТРОГО JSON по схеме — без markdown и пояснений."
    )


def _prompt_psy(topic, locale):
    return (
        f"Ты — автор бережных постов про психологию. Тема: «{topic}». Язык — {locale}.\n"
        "Без медицинских диагнозов и советов по лечению. Верни JSON с полями:\n"
        "- title: короткий заголовок (без кавычек);\n"
        "- card_text: афоризм/мысль для карточки, до ~120 символов, БЕЗ приписывания реальным "
        "людям — только безымянная формулировка, без кавычек-приписок;\n"
        "- caption: подпись поста — 1-3 предложения, раскрывающие мысль, в конце 5-8 хэштегов;\n"
        "- image_prompt: АНГЛИЙСКИЙ промпт для Flux — атмосферный спокойный фон, минимализм, "
        "природа/абстракция, мягкий свет; "
        'ОБЯЗАТЕЛЬНО добавь в конце "no text, no letters, no people, no watermark".\n'
        "Верни СТРОГО JSON по схеме — без markdown и пояснений."
    )


def _prompt_travel(topic, locale):
    return (
        f"Ты — travel-редактор. Место: «{topic}». Язык подписи — {locale}.\n"
        "Верни JSON с полями:\n"
        "- title: название места (без кавычек), можно с эмодзи-флагом;\n"
        "- caption: ГОТОВАЯ подпись поста в формате:\n"
        "    🏛 <Название> · 📍 <страна/регион>\n"
        "    <1-2 предложения, чем знаменито>\n"
        "    • <факт 1>\n    • <факт 2>\n    • <факт 3>\n"
        "    🗓 Когда лучше ехать: <сезон/месяцы>\n"
        "    <5-8 хэштегов, включая #путешествия и страну>;\n"
        "- search_query: КОРОТКИЙ английский запрос для фотостока (место + страна/ориентир, "
        "например \"Santorini Greece island\") — без кавычек, без слова photo.\n"
        "Верни СТРОГО JSON по схеме — без markdown и пояснений."
    )


def make_post(niche, topic, locale="ru", model=None, log=print):
    """Генерит текст поста под нишу. Возвращает dict с полями схемы ниши.
    Если мозг недоступен — исключение пробрасывается наверх (вызвавший обработает)."""
    if niche == "recipes":
        prompt, schema = _prompt_recipes(topic, locale), _SCHEMA_RECIPES
    elif niche == "psychology":
        prompt, schema = _prompt_psy(topic, locale), _SCHEMA_PSY
    elif niche == "travel":
        prompt, schema = _prompt_travel(topic, locale), _SCHEMA_TRAVEL
    else:
        raise ValueError(f"неизвестная ниша: {niche}")

    data = brain.ask_claude(prompt, schema=schema, model=model, log=log, tag="textgen")
    if not isinstance(data, dict):
        raise RuntimeError(f"мозг вернул не объект: {type(data).__name__}")
    return data


if __name__ == "__main__":
    try:
        print(make_post("recipes", "борщ"))
    except Exception as e:
        print("ошибка:", e)
