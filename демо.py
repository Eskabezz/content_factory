# демо.py — лёгкий пайплайн на ОДНОМ скачанном видео, ТВОИМ движком:
#   1) выбранные мной 3 момента -> selected.json (их формат)
#   2) твой cut.py -> вертикаль + твой стиль
#   3) твой faster_whisper_run.py + make_subs.py -> караоке-субтитры (whisper только по коротким клипам)
#   4) хук в твоём стиле (Impact, жёлтый, без плашки) -> прожиг
# Запуск ТВОИМ python 3.11 (там faster-whisper + CUDA):
#   & "C:\Users\YOU\AppData\Local\Programs\Python\Python311\python.exe" "демо.py"

import os, sys, subprocess, json, tempfile

ROOT  = r"c:\Users\YOU\OneDrive\Документы\контент завод"
VIDEO = os.path.join(ROOT, "исходники", "video1.mp4")
OUT   = os.path.join(ROOT, "готовое", "демо")
AUTO  = r"C:\Users\YOU\OneDrive\Desktop\готовые для загрузки\субтитры_инструкция\auto_cut"
SUBS  = r"C:\Users\YOU\OneDrive\Desktop\готовые для загрузки\субтитры_инструкция"
PY    = sys.executable
TMP   = tempfile.gettempdir()

MOMENTS = [
    {"id": "clip_001", "start": 88.0,   "end": 110.0,  "score": 1.0, "hook": "Шоу за 100 млн за 5 секунд"},
    {"id": "clip_002", "start": 485.0,  "end": 503.0,  "score": 1.0, "hook": "Хочу пандемию, но без смертей"},
    {"id": "clip_003", "start": 1194.0, "end": 1225.0, "score": 1.0, "hook": "Папич в 35 узнал про дуршлаг"},
]

# Хук в стиле твоего hook_overlay.py: Impact, жёлтый, обводка 6, БЕЗ плашки (BorderStyle=1), сверху.
HOOK_TPL = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Hook,Impact,100,&H0033FFFF,&H00000000,&H00000000,1,0,0,0,100,100,0,0,1,6,0,8,60,60,150,204

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:02.50,Hook,,0,0,0,,{text}
"""

def esc(p):
    return p.replace("\\", "/").replace(":", "\\:")

def run(cmd, **kw):
    subprocess.run(cmd, check=True, **kw)

def main():
    os.makedirs(OUT, exist_ok=True)
    sel = os.path.join(OUT, "selected.json")
    json.dump(MOMENTS, open(sel, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("[1/3] selected.json готов")

    # cut.py — твой стиль (разговорный 9:16 blur-стекло)
    print("[2/3] cut.py — режу 3 ролика твоим стилем...", flush=True)
    run([PY, os.path.join(AUTO, "cut.py"), VIDEO, sel, OUT, "--prefix=демо"])

    print("[3/3] субтитры (whisper по коротким) + хук...", flush=True)
    for m in MOMENTS:
        short = os.path.join(OUT, f"демо_{m['id']}_shorts.mp4")
        if not os.path.exists(short):
            print("  нет файла:", short); continue
        jpath = os.path.join(TMP, f"{m['id']}.json")
        kass  = os.path.join(TMP, f"{m['id']}_k.ass")
        hass  = os.path.join(TMP, f"{m['id']}_h.ass")
        final = os.path.join(OUT, f"демо_{m['id']}_sub.mp4")
        # whisper по короткому ролику
        run([PY, os.path.join(SUBS, "faster_whisper_run.py"), short, jpath, "large-v3", "ru"])
        # караоке-ass твоим make_subs
        run([PY, os.path.join(SUBS, "make_subs.py"), jpath, kass])
        # хук-ass
        open(hass, "w", encoding="utf-8").write(HOOK_TPL.format(text=m["hook"]))
        # прожиг: караоке снизу + хук сверху
        vf = f"ass='{esc(kass)}',ass='{esc(hass)}'"
        run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", short,
             "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
             "-c:a", "copy", "-movflags", "+faststart", final])
        print("  OK ->", os.path.basename(final), flush=True)

    print("ГОТОВО. Папка:", OUT)

if __name__ == "__main__":
    main()
