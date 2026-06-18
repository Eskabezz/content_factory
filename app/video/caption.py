# caption.py — описание (подпись) к видео-клипу через Claude по подписке (как мозг).
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import brain

_PROMPT = ("Ты SMM-редактор. По расшифровке фрагмента ролика придумай подпись для вертикального "
           "клипа (Shorts/Reels/TikTok):\n"
           "- строка 1: цепляющий заголовок-хук (без кавычек),\n"
           "- далее 1-2 коротких предложения,\n"
           "- в конце 3-5 хэштегов через пробел.\n"
           "Выдай ТОЛЬКО текст подписи, без пояснений. Фрагмент:\n\n{text}")


def from_moment(m):
    """Готовая подпись из полей момента (hook/description/tags) — Claude уже выдал их при отборе
    в select_moments, второй раз спрашивать незачем. Пусто → вернёт '' (вызвавший сделает фоллбэк)."""
    if not m:
        return ""
    hook = (m.get("hook") or "").strip()
    desc = (m.get("description") or "").strip()
    tags = m.get("tags") or []
    parts = [p for p in (hook, desc) if p]
    if tags:
        parts.append(" ".join("#" + str(t).lstrip("#").strip().replace(" ", "_") for t in tags if str(t).strip()))
    return "\n\n".join(parts).strip()[:1024]


def make_caption(text, log=print):
    """Описание клипа. При сбое Claude — безопасный фоллбэк. Длина ≤1024 (лимит подписи TG)."""
    text = (text or "").strip()[:4000]
    try:
        out = brain._run_claude_code(_PROMPT.format(text=text), model="sonnet", log=log, tag="video_caption")
        out = (out or "").strip()
        if out:
            return out[:1024]
    except Exception as e:
        log(f"[caption] фоллбэк ({e})")
    first = (text.split(".")[0][:120].strip() if text else "") or "Смотри до конца"
    return (first + "\n\n#shorts #нарезка #смешное").strip()[:1024]


if __name__ == "__main__":
    print(make_caption(" ".join(sys.argv[1:]) or "тестовый фрагмент про заброшку"))
