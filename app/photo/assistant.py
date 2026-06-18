# assistant.py — разговорный помощник в боте: отвечает на вопросы (Claude по подписке) и
# распознаёт «заявки» (просьбы что-то подключить/добавить/починить — задачи для разработчика).
# Используется bot_photo.on_text для свободного текста (не команд). Заявки кладутся в store.requests.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import brain

_SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "is_request": {"type": "boolean"},
        "request_summary": {"type": "string"},
    },
    "required": ["reply", "is_request", "request_summary"],
}

_SYS = (
    "Ты — ассистент владельца «контент-завода»: это автоматизация коротких видео (нарезки с YouTube) "
    "и фото-постов (рецепты + психология) для Telegram и VK, на Python, крутится на боевом VPS. "
    "Владелец пишет тебе в Telegram-бота. Отвечай по-русски, дружелюбно, КОРОТКО и по делу.\n"
    "Определи тип сообщения:\n"
    "1) Если это ПРОСЬБА что-то сделать в системе (подключить/добавить/починить/изменить — то, что "
    "требует работы разработчика), поставь is_request=true и в request_summary дай ОДНУ ёмкую "
    "формулировку задачи (повелительно, по сути). В reply подтверди, что записал заявку и передашь "
    "разработчику; если не хватает детали для выполнения — коротко уточни её.\n"
    "2) Иначе (вопрос, обсуждение, благодарность) — is_request=false, request_summary=\"\", "
    "в reply дай полезный ответ по сути.\n"
    "Не выдумывай, что ты сам что-то уже подключил или задеплоил — реальные изменения делает разработчик."
)


def ask(text, log=print):
    """Вернуть {reply, is_request, request_summary}. При сбое мозга — безопасный фоллбэк."""
    text = (text or "").strip()
    try:
        data = brain.ask_claude(_SYS + "\n\nСообщение владельца:\n" + text,
                                schema=_SCHEMA, model="sonnet", log=log, tag="assistant")
    except Exception as e:
        log(f"[assistant] мозг недоступен: {e}")
        data = None
    if not isinstance(data, dict):
        # фоллбэк: считаем сообщение заявкой, чтобы ничего не потерять
        return {"reply": "Принял, записал в заявки — разработчик разберёт. (Подробный ответ сейчас недоступен.)",
                "is_request": True, "request_summary": text}
    return {
        "reply": (data.get("reply") or "Принял.").strip()[:3500],
        "is_request": bool(data.get("is_request")),
        "request_summary": (data.get("request_summary") or text).strip(),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(ask(" ".join(sys.argv[1:]) or "подключи пожалуйста твич как источник нарезок"),
                     ensure_ascii=False, indent=2))
