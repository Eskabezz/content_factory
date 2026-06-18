# мозг.py — читает субтитры (.srt или .vtt, включая авто-субтитры YouTube) и выдаёт
# лучшие моменты для нарезки: тайм-код, длительность, готовый ХУК и подпись. Всё на русском.
#
# Запуск:
#   py мозг.py "исходники\файл.ru.vtt"                         # выбрать моменты через ИИ
#   py мозг.py "исходники\файл.ru.vtt" "исходники\видео.mp4"   # подставит имя видео в команды
#   py мозг.py --dry "исходники\файл.ru.vtt"                   # только почистить субтитры (без ИИ, бесплатно)
#
# Для режима с ИИ нужен ключ в переменной окружения ANTHROPIC_API_KEY (см. низ файла).

import os, re, sys, json

try:
    sys.stdout.reconfigure(encoding="utf-8")  # чтобы эмодзи/кириллица не падали в консоли Windows
except Exception:
    pass

# Модель. По умолчанию самая умная (Opus 4.8). Дешевле в ~5 раз — поставь "claude-haiku-4-5".
MODEL = "claude-opus-4-8"
N_MOMENTS = 8  # сколько моментов просить

def parse_subs(path):
    """Читает .srt/.vtt (вкл. авто-субтитры YouTube): чистит теги и убирает повторы
    прокрутки. Возвращает список (start 'ЧЧ:ММ:СС', строка)."""
    with open(path, encoding="utf-8-sig") as f:
        raw = f.read()
    blocks = re.split(r"\n\s*\n", raw.strip())
    ts = re.compile(r"(?:(\d+):)?(\d{2}):(\d{2})[.,]\d{3}\s*-->")
    out, last = [], None
    for b in blocks:
        m = ts.search(b)
        if not m:
            continue
        h = int(m.group(1) or 0)
        start = f"{h:02d}:{int(m.group(2)):02d}:{int(m.group(3)):02d}"
        lines = b.splitlines()
        ti = next((i for i, l in enumerate(lines) if "-->" in l), 0)
        for l in lines[ti+1:]:
            t = re.sub(r"<[^>]+>", "", l)          # убрать теги <c>, тайминги
            t = re.sub(r"\s+", " ", t).strip()
            if t and t != last:                     # убрать повтор прокрутки
                out.append((start, t))
                last = t
    return out

def main():
    argv = [a for a in sys.argv[1:] if a != "--dry"]
    dry = "--dry" in sys.argv
    if not argv:
        print('Использование: py мозг.py [--dry] "путь\\субтитры.vtt" ["путь\\видео.mp4"]')
        sys.exit(1)
    subs_path = argv[0]
    video = argv[1] if len(argv) > 1 else r"исходники\ИСХОДНИК.mp4"

    if not os.path.exists(subs_path):
        print(f"❌ Не нашёл субтитры: {subs_path}")
        sys.exit(1)

    cues = parse_subs(subs_path)
    if not cues:
        print("❌ В субтитрах не нашлось реплик с таймкодами.")
        sys.exit(1)
    transcript = "\n".join(f"[{t}] {txt}" for t, txt in cues)

    base = os.path.dirname(subs_path) or "."
    tpath = os.path.join(base, "транскрипт.txt")
    with open(tpath, "w", encoding="utf-8") as f:
        f.write(transcript)
    print(f"🧹 Чистый транскрипт: {tpath} ({len(cues)} реплик, {len(transcript)} символов)")
    if dry:
        return

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("❌ Не задан ключ. В своём терминале выполни один раз:")
        print('   setx ANTHROPIC_API_KEY "ВАШ-КЛЮЧ"')
        print("   потом ЗАКРОЙ и снова открой терминал.")
        sys.exit(1)

    import anthropic
    client = anthropic.Anthropic()

    prompt = (
        "Ты — монтажёр вирусных вертикальных шортсов для русскоязычной аудитории "
        "(YouTube Shorts, TikTok, Reels). Ниже расшифровка видео с таймкодами.\n"
        f"Найди до {N_MOMENTS} САМЫХ сильных самостоятельных моментов на короткие ролики "
        "(15–40 сек): смешные, неожиданные, эмоциональные или цепляющие. Момент должен быть "
        "понятен без контекста.\n"
        "Для каждого дай: start (таймкод начала ИЗ расшифровки в формате ЧЧ:ММ:СС), "
        "duration (длительность в секундах, 15–40), hook (короткая цепляющая фраза-надпись "
        "сверху ролика, на русском, до ~40 символов, без кавычек), caption (короткий заголовок "
        "ролика), reason (1 строка — почему зайдёт).\n\n"
        f"Расшифровка:\n{transcript}"
    )
    schema = {
        "type": "object",
        "properties": {
            "moments": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "start": {"type": "string"},
                        "duration": {"type": "integer"},
                        "hook": {"type": "string"},
                        "caption": {"type": "string"},
                        "reason": {"type": "string"},
                    },
                    "required": ["start", "duration", "hook", "caption", "reason"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["moments"],
        "additionalProperties": False,
    }

    print(f"🧠 Думаю над {len(cues)} репликами (модель {MODEL})...")
    resp = client.messages.create(
        model=MODEL, max_tokens=4000,
        messages=[{"role": "user", "content": prompt}],
        output_config={"format": {"type": "json_schema", "schema": schema}},
    )
    text = next(b.text for b in resp.content if b.type == "text")
    moments = json.loads(text)["moments"]

    lines_md = ["# 🎯 Лучшие моменты\n", f"Источник: `{os.path.basename(subs_path)}`\n"]
    print("\n=== НАЙДЕННЫЕ МОМЕНТЫ ===\n")
    for i, m in enumerate(moments, 1):
        cmd = f'.\\вертикаль.ps1 -In "{video}" -Start {m["start"]} -Dur {m["duration"]} -Hook "{m["hook"]}"'
        print(f"{i}. [{m['start']}] +{m['duration']}с — «{m['hook']}»\n   {m['caption']} ({m['reason']})\n   {cmd}\n")
        lines_md += [f"## {i}. {m['caption']}",
                     f"- Момент **{m['start']}**, длительность **{m['duration']}с**",
                     f"- Хук: **{m['hook']}** — {m['reason']}",
                     "```powershell", cmd, "```\n"]

    out = os.path.join(base, "моменты.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines_md))
    u = resp.usage
    print(f"💾 Сохранил: {out}\n📊 Токены: вход {u.input_tokens}, выход {u.output_tokens}")

if __name__ == "__main__":
    main()
