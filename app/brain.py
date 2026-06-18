# brain.py — "мозг": выбор моментов для нарезки.
# По умолчанию через Claude Code ПО ПОДПИСКЕ (headless `claude -p`), без оплаты API.
# Фоллбэк — старый путь через Anthropic API (anthropic SDK), если подписка недоступна.
#
# Контракт совпадает с прежним select_moments: возвращает список словарей moments
# с полями start (ЧЧ:ММ:СС) / duration (int) / score (int) / hook / description / tags.
#
# Как идёт по подписке, а не по платному API:
#   у дочернего `claude` из окружения УБИРАЕТСЯ ANTHROPIC_API_KEY (иначе ключ
#   приоритетнее подписки и пойдёт оплата). Авторизация — токеном подписки
#   (cfg.oauth_token()/CLAUDE_CODE_OAUTH_TOKEN) или активной сессией `claude /login`.
import os, re, json, shutil, subprocess
import cfg

# та же JSON-схема момента, что раньше уходила в API
SCHEMA = {
    "type": "object",
    "properties": {"moments": {"type": "array", "items": {
        "type": "object", "properties": {
            "start": {"type": "string"}, "duration": {"type": "integer"},
            "score": {"type": "integer"}, "hook": {"type": "string"},
            "description": {"type": "string"},
            "tags": {"type": "array", "items": {"type": "string"}}},
        "required": ["start", "duration", "score", "hook", "description", "tags"],
        "additionalProperties": False}}},
    "required": ["moments"], "additionalProperties": False}


def _prompt(transcript, n, signals=None):
    extra = ""
    if signals:
        hot = ", ".join(str(s) for s in signals[:40])
        extra = ("\nПОДСКАЗКА (по звуку): самые сильные места — смех/крик/всплеск — рядом с "
                 f"таймкодами: {hot}. При прочих равных предпочитай моменты возле них.\n")
    return (
        "Ты — монтажёр вирусных вертикальных шортсов для русскоязычной аудитории. "
        f"Ниже расшифровка видео с таймкодами. Выбери {n} САМЫХ сильных самостоятельных "
        "моментов (15–40 сек): смешных, неожиданных, эмоциональных. Каждый понятен без контекста.\n"
        "Для каждого: start (таймкод ИЗ расшифровки ЧЧ:ММ:СС), duration (сек, 15–40), "
        "score (целое 1–100 — ЧЕСТНЫЙ прогноз виральности; ставь РАЗНЫЕ оценки, не завышай всем), "
        "hook (короткая цепляющая надпись сверху, рус, до ~40 символов, без кавычек), "
        "description (подпись под роликом, рус, без кавычек: ПЕРВОЕ предложение — короткий хук-интрига "
        "без спойлера концовки; второе — короткий контекст; всего до ~150 символов), "
        "tags (5–8 коротких тегов-слов БЕЗ символа #, рус, по теме момента).\n"
        'Верни СТРОГО JSON по схеме {"moments":[{...}]} — без markdown и пояснений.'
        f"{extra}\nРасшифровка:\n{transcript}"
    )


def _record_call(tag, model, wrapper):
    """Записать расход вызова в Credit Meter. Ленивый импорт + глушим всё —
    учёт не должен ронять генерацию и не нужен в видео-only контексте без photo."""
    try:
        from photo import credit_meter
        usage = (wrapper or {}).get("usage") or {}
        credit_meter.record(tag=tag, model=model,
                            input_tokens=usage.get("input_tokens", 0),
                            output_tokens=usage.get("output_tokens", 0),
                            cost_usd=(wrapper or {}).get("total_cost_usd") or 0.0)
    except Exception:
        pass


def _record_api(tag, model, usage, cost_usd=0.0):
    try:
        from photo import credit_meter
        credit_meter.record(tag=tag, model=model,
                            input_tokens=getattr(usage, "input_tokens", 0),
                            output_tokens=getattr(usage, "output_tokens", 0),
                            cost_usd=cost_usd)
    except Exception:
        pass


def _alias(model):
    """Псевдоним модели для CLI Claude Code (opus/sonnet/haiku)."""
    m = (model or "").lower()
    if "opus" in m:
        return "opus"
    if "haiku" in m:
        return "haiku"
    if "fable" in m:
        return "fable"
    return "sonnet"


def _extract_json(text):
    """Достаёт {...} из ответа на случай обрамления текстом/markdown."""
    text = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if m:
        text = m.group(1)
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise
        return json.loads(m.group(0))


def pick_via_claude_code(transcript, n, model="sonnet", signals=None, log=print):
    """Headless `claude -p` по подписке. Возвращает список moments или кидает исключение."""
    claude = shutil.which("claude") or "claude"
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    env["PYTHONUTF8"] = "1"
    tok = cfg.oauth_token()
    if tok:
        env["CLAUDE_CODE_OAUTH_TOKEN"] = tok

    cmd = [claude, "-p",
           "--output-format", "json",
           "--json-schema", json.dumps(SCHEMA),
           "--tools", "",            # без инструментов — чистый текст→JSON
           "--model", _alias(model)]

    si = None
    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0

    # длинный транскрипт — через stdin (аргументом Windows обрежет командную строку)
    r = subprocess.run(
        cmd, input=_prompt(transcript, n, signals),
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, startupinfo=si,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=300)
    if r.returncode != 0:
        raise RuntimeError(f"claude -p код {r.returncode}: {(r.stderr or r.stdout or '')[-400:]}")

    wrapper = json.loads(r.stdout)
    if wrapper.get("is_error"):
        raise RuntimeError(f"claude вернул ошибку: {str(wrapper)[-300:]}")
    data = wrapper.get("structured_output")
    if data is None:
        data = _extract_json(wrapper.get("result", ""))
    try:
        cost = wrapper.get("total_cost_usd")
        mu = wrapper.get("usage", {}) or {}
        log(f"[brain] claude_code ok: модель={_alias(model)} "
            f"вход~{mu.get('input_tokens','?')} выход~{mu.get('output_tokens','?')} "
            f"(оценка ${cost})")
    except Exception:
        pass
    _record_call("brain", _alias(model), wrapper)
    return data["moments"]


def pick_via_api(transcript, n, model, signals=None, log=print):
    """Старый путь через платный Anthropic API (фоллбэк)."""
    import anthropic
    client = anthropic.Anthropic()
    resp = client.messages.create(
        model=model, max_tokens=4000,
        messages=[{"role": "user", "content": _prompt(transcript, n, signals)}],
        output_config={"format": {"type": "json_schema", "schema": SCHEMA}})
    text = next(b.text for b in resp.content if b.type == "text")
    log(f"[brain] api ok: модель={model} вход {resp.usage.input_tokens} выход {resp.usage.output_tokens}")
    _record_api("brain", model, resp.usage)
    return json.loads(text)["moments"]


def _brain_tries():
    """Сколько раз пытаться достучаться до claude_code (подписки) до фоллбэка/ошибки."""
    try:
        return max(1, int(cfg.get("brain_retries") or 3))
    except Exception:
        return 3


def _have_api_key():
    """Есть ли рабочий ключ Anthropic API для фоллбэка (без ключа фоллбэк бессмыслен)."""
    return bool(cfg.get("anthropic_api_key") or os.environ.get("ANTHROPIC_API_KEY"))


def pick_moments(transcript, n, model=None, signals=None, log=print):
    """Главная точка входа. Режим из config 'brain': 'claude_code' (по умолч.) | 'api'.
    Всегда возвращает список moments (как раньше select_moments до сортировки)."""
    model = model or "claude-sonnet-4-6"
    mode = (cfg.get("brain") or "claude_code").lower()
    if mode == "claude_code":
        last = None
        tries = _brain_tries()
        for attempt in range(1, tries + 1):
            try:
                return pick_via_claude_code(transcript, n, model=model, signals=signals, log=log)
            except Exception as e:
                last = e
                log(f"[brain] claude_code попытка {attempt}/{tries} не вышла ({e})")
        if not _have_api_key():
            raise RuntimeError(f"claude_code не ответил за {tries} попыт(ок); API-ключа нет: {last}")
        log("[brain] фоллбэк на API")
    return pick_via_api(transcript, n, model=model, signals=signals, log=log)


# ============================================================================
# Обобщённый вызов мозга — для фото-завода (photo/) и любых других задач.
# Тот же механизм подписки, что и pick_via_claude_code, но без хардкода схемы
# момента: даёшь любой промпт (+опц. JSON-схему) и получаешь dict или текст.
# ============================================================================
def _run_claude_code(prompt, schema=None, model="sonnet", log=print, tag="brain"):
    """Headless `claude -p` по подписке. schema=None → вернёт текст (result);
    schema=dict → вернёт распарсенный structured_output (dict)."""
    claude = shutil.which("claude") or "claude"
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    env["PYTHONUTF8"] = "1"
    tok = cfg.oauth_token()
    if tok:
        env["CLAUDE_CODE_OAUTH_TOKEN"] = tok

    cmd = [claude, "-p", "--output-format", "json", "--tools", ""]
    if schema is not None:
        cmd += ["--json-schema", json.dumps(schema)]
    cmd += ["--model", _alias(model)]

    si = None
    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0

    r = subprocess.run(
        cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
        errors="replace", env=env, startupinfo=si,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=300)
    if r.returncode != 0:
        raise RuntimeError(f"claude -p код {r.returncode}: {(r.stderr or r.stdout or '')[-400:]}")
    wrapper = json.loads(r.stdout)
    if wrapper.get("is_error"):
        raise RuntimeError(f"claude вернул ошибку: {str(wrapper)[-300:]}")
    _record_call(tag, _alias(model), wrapper)
    if schema is not None:
        data = wrapper.get("structured_output")
        if data is None:
            data = _extract_json(wrapper.get("result", ""))
        return data
    return wrapper.get("result", "")


def _ask_via_api(prompt, schema=None, model="claude-sonnet-4-6", log=print, tag="brain"):
    """Фоллбэк через платный Anthropic API."""
    import anthropic
    client = anthropic.Anthropic()
    kw = dict(model=model, max_tokens=4000, messages=[{"role": "user", "content": prompt}])
    if schema is not None:
        kw["output_config"] = {"format": {"type": "json_schema", "schema": schema}}
    resp = client.messages.create(**kw)
    text = next(b.text for b in resp.content if b.type == "text")
    _record_api(tag, model, resp.usage)
    return json.loads(text) if schema is not None else text


def ask_claude(prompt, schema=None, model=None, log=print, tag="brain"):
    """Универсальная точка входа в мозг. Режим из config 'brain'.
    schema=None → строка-ответ; schema=dict → распарсенный JSON-объект.
    tag — метка вызова для Credit Meter (topics/textgen/…)."""
    model = model or (cfg.get("model") or "claude-sonnet-4-6")
    mode = (cfg.get("brain") or "claude_code").lower()
    if mode == "claude_code":
        last = None
        tries = _brain_tries()
        for attempt in range(1, tries + 1):
            try:
                return _run_claude_code(prompt, schema=schema, model=model, log=log, tag=tag)
            except Exception as e:
                last = e
                log(f"[brain] ask_claude claude_code попытка {attempt}/{tries} не вышла ({e})")
        if not _have_api_key():
            raise RuntimeError(f"claude_code не ответил за {tries} попыт(ок); API-ключа нет: {last}")
        log("[brain] ask_claude фоллбэк на API")
    return _ask_via_api(prompt, schema=schema, model=model, log=log, tag=tag)
