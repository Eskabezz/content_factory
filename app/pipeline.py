# pipeline.py — ЛЁГКИЙ пайплайн: ссылка -> ютуб-субтитры -> Claude выбирает моменты
# -> твой cut.py (вертикаль+стиль) -> субтитры (whisper, КАЖДЫЙ ролик отдельным процессом) -> хук.
# Сбой GPU на одном ролике НЕ валит весь пайплайн — ролик пропускается.
# Каждое видео — в своей папке. Промежуточные нарезки без субтитров удаляются.
# Запускается ТВОИМ Python 3.11. Ключ Claude — из ANTHROPIC_API_KEY.

import os, sys, re, json, glob, subprocess, tempfile
import cfg, brain, signals
from video.utils import get_encoder_args
from video import yt_subs

# Пути и скрипты движка — платформо-зависимо. Windows: рабочий стол + faster-whisper (GPU),
# как было (НИЧЕГО не меняем у локального завода). Linux/сервер: app/video/ + Groq (нет CUDA).
_VIDEO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "video")
if os.name == "nt":
    SUBS = r"C:\Users\YOU\OneDrive\Desktop\готовые для загрузки\субтитры_инструкция"
    AUTO = os.path.join(SUBS, "auto_cut")
    CUTPY    = os.path.join(AUTO, "cut.py")
    MAKESUBS = os.path.join(SUBS, "make_subs.py")
    def _subs_cmd(py, short, jp):   # локально — faster-whisper (как раньше)
        return [py, os.path.join(SUBS, "faster_whisper_run.py"), short, jp, WHISPER, "ru"]
else:
    SUBS = AUTO = _VIDEO_DIR
    CUTPY    = os.path.join(_VIDEO_DIR, "cut.py")
    MAKESUBS = os.path.join(_VIDEO_DIR, "make_subs.py")
    def _subs_cmd(py, short, jp):   # сервер — Groq (нет GPU)
        return [py, os.path.join(_VIDEO_DIR, "groq_transcribe.py"), short, jp, "ru"]
PY   = sys.executable
TMP  = tempfile.gettempdir()
LOG  = os.path.join(TMP, "zavod_run.log")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# Заставляем ЛЮБОЙ дочерний Python печатать/читать в UTF-8.
# Иначе при перенаправленном stdout он берёт cp1251 и падает на Кириллице/эмодзи в путях
# (например, на названии видео в имени папки) — UnicodeEncodeError.
_ENV = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
_SI = None
if os.name == "nt":
    _SI = subprocess.STARTUPINFO()
    _SI.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    _SI.wShowWindow = 0  # SW_HIDE — прятать окно консоли любого подпроцесса

if os.name == "nt":
    HOME      = os.environ.get("USERPROFILE", os.path.expanduser("~"))
    INPUT_DIR = os.path.join(HOME, "Videos", "Завод_вход")
    OUT_DIR   = os.path.join(HOME, "Videos", "Завод_готовое")   # сюда — папки по видео
else:
    _VBASE    = os.path.join(cfg.data_dir(), "video")
    INPUT_DIR = os.path.join(_VBASE, "_in")
    OUT_DIR   = os.path.join(_VBASE, "out")

MODEL = "claude-sonnet-4-6"    # по умолчанию; переопределяется в config.json ("model"). Haiku — ещё дешевле
WHISPER = "large-v3"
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

WM_TPL = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Wm,Impact,76,&H005EC522,&H00101010,&H80000000,1,0,0,0,100,100,0,0,1,6,2,8,0,0,160,204

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:02.50,0:30:00.00,Wm,,0,0,0,,{\\fad(400,0)\\t(0,600,\\fscx112\\fscy112)\\t(600,1200,\\fscx100\\fscy100)}@@TEXT@@
"""

def _model():
    """Модель Claude: из конфига ("model"), иначе MODEL по умолчанию."""
    try:
        return cfg.load().get("model") or MODEL
    except Exception:
        return MODEL

def _model_for(transcript, n=10):
    """Роутинг моделей: лёгкая задача (короткое видео) — base-модель (Sonnet, дешевле),
    тяжёлая (длинная расшифровка ИЛИ много нарезок) — hard-модель (Opus, умнее выбирает
    моменты). Модели и пороги — из config.json: model / model_hard / hard_chars / hard_n."""
    c = {}
    try:
        c = cfg.load()
    except Exception:
        pass
    base = c.get("model") or MODEL
    hard = c.get("model_hard") or "claude-opus-4-8"
    try:
        hard_chars = int(c.get("hard_chars") or 20000)
    except Exception:
        hard_chars = 20000
    try:
        hard_n = int(c.get("hard_n") or 999)
    except Exception:
        hard_n = 999
    if len(transcript or "") >= hard_chars or n >= hard_n:
        return hard
    return base

def _wm_text(handle):
    """Двустрочный водяной знак: оффер сверху (config "watermark_title") + ник снизу (мельче).
    Если оффер не задан — показываем только ник (как раньше)."""
    title = ""
    try:
        title = (cfg.load().get("watermark_title") or "").strip()
    except Exception:
        pass
    handle = (handle or "@narezkivid").strip()
    if title:
        return f"{title}\\N{{\\fs56}}{handle}"   # \N — перенос строки, ник мельче
    return handle

def _logline(s):
    try:
        with open(LOG, "a", encoding="utf-8", errors="replace") as f:
            f.write(s + "\n")
    except Exception:
        pass

def _esc(p):
    return p.replace("\\", "/").replace(":", "\\:")

def _ts(v):
    if isinstance(v, (int, float)):
        return float(v)
    parts = [float(x) for x in str(v).split(":")]
    if len(parts) == 3: return parts[0]*3600 + parts[1]*60 + parts[2]
    if len(parts) == 2: return parts[0]*60 + parts[1]
    return parts[0]

def _safe_name(s):
    s = re.sub(r'[<>:"/\\|?*\n\r\t]+', " ", s or "")
    s = re.sub(r"\s+", " ", s).strip()
    return s[:80].strip() or "видео"

def _run(cmd, check=True, timeout=None):
    with open(LOG, "a", encoding="utf-8", errors="replace") as f:
        f.write("\n$ " + " ".join(str(c) for c in cmd) + "\n"); f.flush()
        try:
            r = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, creationflags=NOWIN,
                               startupinfo=_SI, env=_ENV, timeout=timeout)
        except subprocess.TimeoutExpired:
            f.write(f"\n[timeout] процесс висел дольше {timeout}с — остановлен\n")
            if check:
                raise RuntimeError(f"Шаг завис (>{timeout}с) и был остановлен.")
            return subprocess.CompletedProcess(cmd, -1)
    if check and r.returncode != 0:
        try:
            tail = open(LOG, encoding="utf-8", errors="replace").read()[-700:]
        except Exception:
            tail = ""
        raise RuntimeError(f"Шаг не выполнился (код {r.returncode}).\n...{tail}")
    return r

def _cleanup_source(vid, log=None):
    """Удаляет исходное скачанное видео + субтитры (`INPUT_DIR/video_<vid>.*`) — освобождает диск.
    Зовётся ТОЛЬКО после успешной нарезки. Готовые клипы (OUT_DIR) не трогаются. Возвращает число удалённых."""
    log = log or _logline
    stem = os.path.join(INPUT_DIR, f"video_{vid}")
    removed = 0
    for p in glob.glob(stem + ".*"):
        try:
            os.remove(p); removed += 1
        except OSError as e:
            log(f"[cleanup] не удалил {os.path.basename(p)}: {e}")
    if removed:
        log(f"[cleanup] удалён исходник: {removed} файл(ов)")
    return removed


def _ytdlp_cookie_args():
    """Аргументы cookies для yt-dlp. На сервере (IP дата-центра) YouTube требует авторизацию
    («Sign in to confirm you're not a bot»). Путь к cookies.txt (формат Netscape) берём из
    config 'yt_cookies'. Не задан/файла нет → пусто (на Windows работает по browser-cookies)."""
    try:
        p = (cfg.get("yt_cookies") or "").strip()
    except Exception:
        p = ""
    return ["--cookies", p] if p and os.path.exists(p) else []


def _ytdlp(*args):
    """Команда yt-dlp с cookies (если заданы) перед остальными аргументами."""
    return [PY, "-m", "yt_dlp", *_ytdlp_cookie_args(), *args]


def get_meta(url):
    """Возвращает (id, title). id — уникальное имя ВХОДНОГО файла (без коллизий),
    title — имя ПАПКИ с готовыми роликами."""
    try:
        r = subprocess.run(_ytdlp("--skip-download", "--no-warnings",
                            "--print", "%(id)s\t%(title)s", url),
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           creationflags=NOWIN, startupinfo=_SI, env=_ENV)
        lines = [x for x in (r.stdout or "").splitlines() if x.strip() and "\t" in x]
        if lines:
            vid, title = lines[-1].split("\t", 1)
            return (_safe_name(vid) or "video", _safe_name(title))
    except Exception:
        pass
    return ("video", "видео")

def video_dur(path):
    """Длительность видео в секундах (0.0 если не удалось)."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=nokey=1:noprint_wrappers=1", path],
                           capture_output=True, text=True, creationflags=NOWIN,
                           startupinfo=_SI, env=_ENV)
        return float((r.stdout or "0").strip() or 0)
    except Exception:
        return 0.0

def parse_subs(path):
    raw = open(path, encoding="utf-8-sig").read()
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
            t = re.sub(r"<[^>]+>", "", l)
            t = re.sub(r"\s+", " ", t).strip()
            if t and t != last:
                out.append((start, t)); last = t
    return out

def download(url, vid, progress):
    os.makedirs(INPUT_DIR, exist_ok=True)
    stem = os.path.join(INPUT_DIR, f"video_{vid}")   # уникально на каждое видео — без коллизий
    progress("Скачиваю субтитры с YouTube...", 0.05)
    _run(_ytdlp("--skip-download", "--write-auto-subs",
                "--sub-langs", "ru,ru-orig", "--convert-subs", "srt",
                "-o", stem + ".%(ext)s", url), check=False)
    progress("Скачиваю видео (720p)...", 0.12)
    _run(_ytdlp("-f", "bv*[height<=1080]+ba/b[height<=1080]/b",
                "--merge-output-format", "mp4", "-o", stem + ".%(ext)s", url), check=False)
    video = stem + ".mp4"
    if not os.path.exists(video):
        # типичная причина на сервере — протухли YouTube-cookies (ротация) → «Sign in to confirm».
        # Маркер YT_DOWNLOAD_FAILED ловит monitor и шлёт адресный TG-алерт «обнови cookies».
        raise RuntimeError("YT_DOWNLOAD_FAILED: видео не скачалось — вероятно, протухли YouTube-cookies "
                           "или YouTube требует авторизацию.")
    subs = None
    for ext in (".ru-orig.srt", ".ru.srt", ".ru-orig.vtt", ".ru.vtt"):
        if os.path.exists(stem + ext):
            subs = stem + ext; break
    return video, subs

def select_moments(subs_path, n, progress, signals=None):
    cues = parse_subs(subs_path)
    transcript = "\n".join(f"[{t}] {x}" for t, x in cues)
    # мозг: по умолчанию Claude Code по подписке (brain.py), фоллбэк — Anthropic API
    moments = brain.pick_moments(transcript, n, model=_model_for(transcript, n),
                                 signals=signals, log=_logline)
    # сортируем по прогнозу виральности — самый сильный момент станет clip_001
    moments.sort(key=lambda m: m.get("score", 0), reverse=True)
    sel = []
    for i, m in enumerate(moments, 1):
        s = _ts(m["start"]); d = float(m["duration"])
        sel.append({"id": f"clip_{i:03d}", "start": s, "end": s + d,
                    "score": int(m.get("score", 0)),
                    "hook": m["hook"], "description": m.get("description", ""),
                    "tags": m.get("tags", [])})
    return sel

def burn(short, hook, wm=None, yt_words=None):
    """Субтитры + хук. Слова берём из родных YT-сабов (yt_words, точный текст), иначе фоллбэк —
    Groq/whisper перераспознаванием. При сбое транскрипции кидает ошибку (её ловит вызывающий)."""
    d = os.path.dirname(short)
    base = os.path.splitext(os.path.basename(short))[0]            # ролик_clip_001_shorts
    final = os.path.join(d, base.replace("_shorts", "") + ".mp4")  # ролик_clip_001.mp4
    if os.path.exists(final):
        return final
    jp = os.path.join(TMP, base + ".json")
    kass = os.path.join(TMP, base + "_k.ass")
    hass = os.path.join(TMP, base + "_h.ass")
    try:
        if os.path.exists(jp): os.remove(jp)
    except Exception:
        pass
    # 1) родные YT-сабы (точные слова), 2) фоллбэк — Groq/whisper (отдельным процессом: краш
    #    транскрипции не убьёт пайплайн; Windows — faster-whisper/GPU, сервер — Groq API)
    if yt_words and yt_words.get("segments"):
        json.dump(yt_words, open(jp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        _logline(f"[subs] из YT-сабов: {len(yt_words['segments'][0]['words'])} слов")
    else:
        _run(_subs_cmd(PY, short, jp), check=False, timeout=300)
    if not os.path.exists(jp):
        raise RuntimeError("транскрипция не дала результат на этом ролике (whisper/Groq)")
    _run([PY, MAKESUBS, jp, kass])
    open(hass, "w", encoding="utf-8").write(HOOK_TPL.format(text=hook))
    parts = [f"ass='{_esc(kass)}'", f"ass='{_esc(hass)}'"]
    if wm and cfg.load().get("watermark_text", True) is not False:
        wass = os.path.join(TMP, base + "_w.ass")
        open(wass, "w", encoding="utf-8").write(WM_TPL.replace("@@TEXT@@", _wm_text(wm)))
        parts.append(f"ass='{_esc(wass)}'")
    ass_chain = ",".join(parts)
    enc = get_encoder_args() + ["-c:a", "copy", "-movflags", "+faststart"]  # NVENC(Win)/libx264(Linux)
    import watermark
    logo = watermark.logo()   # промо-баннер накладывается всегда, если задан watermark_image (не зависит от текст-знака)
    if logo:   # текст + лого-картинка: один проход через filter_complex
        _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", short, "-i", logo,
              "-filter_complex", watermark.filtergraph(ass_chain),
              "-map", "[v]", "-map", "0:a?"] + enc + [final])
    else:      # как раньше — только текст/субтитры
        _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", short,
              "-vf", ass_chain + ",setsar=1"] + enc + [final])
    try:
        os.remove(short)   # удалить промежуточную нарезку без субтитров
    except Exception:
        pass
    try:
        import enrich       # музыка + мем-SFX (только звук, видео копируется). No-op без ассетов.
        enrich.apply(final, jp=jp, log=_logline)
    except Exception as e:
        _logline(f"[enrich] пропуск: {e}")
    return final

def add_watermark_to(clip, wm):
    """Накладывает водяной знак на УЖЕ готовый ролик (перекодирует на месте)."""
    base = os.path.splitext(os.path.basename(clip))[0]
    text_on = bool(wm) and cfg.load().get("watermark_text", True) is not False
    ass_arg = ""
    if text_on:
        wass = os.path.join(TMP, base + "_wonly.ass")
        open(wass, "w", encoding="utf-8").write(WM_TPL.replace("@@TEXT@@", _wm_text(wm)))
        ass_arg = f"ass='{_esc(wass)}'"
    tmp_out = clip + ".wm.mp4"
    enc = get_encoder_args() + ["-c:a", "copy", "-movflags", "+faststart"]
    import watermark
    logo = watermark.logo()
    if not logo and not ass_arg:
        return clip   # нечего накладывать — ни баннера, ни текста
    if logo:
        _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", clip, "-i", logo,
              "-filter_complex", watermark.filtergraph(ass_arg),
              "-map", "[v]", "-map", "0:a?"] + enc + [tmp_out])
    else:
        _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", clip,
              "-vf", f"{ass_arg},setsar=1"] + enc + [tmp_out])
    os.replace(tmp_out, clip)
    return clip

def _subtitle_all(sel, out_dir, progress, watermark=None, cues=None):
    total = len(sel); done = 0
    for i, m in enumerate(sel, 1):
        short = os.path.join(out_dir, f"ролик_{m['id']}_shorts.mp4")
        final = os.path.join(out_dir, f"ролик_{m['id']}.mp4")
        if os.path.exists(final):
            done += 1; continue
        if not os.path.exists(short):
            continue
        yt_words = None
        if cues:                                  # родные YT-сабы под окно клипа (точные слова)
            try:
                yt_words = yt_subs.words_for_window(
                    cues, float(m["start"]), float(m["end"]),
                    lead=float(cfg.load().get("yt_subs_lead", 0.75) or 0.75))
            except Exception as e:
                _logline(f"[subs] {m['id']}: YT-окно не построилось ({e}) → Groq")
        progress(f"Субтитры и хук: {i}/{total}", 0.55 + 0.43 * (i / total))
        try:
            burn(short, m.get("hook", "СМОТРИ ДО КОНЦА"), watermark, yt_words=yt_words)
            done += 1
        except Exception as e:
            _logline(f"[skip] {m['id']}: {e}")
            progress(f"Пропустил {m['id']} (сбой GPU) — иду дальше", 0.55 + 0.43 * (i / total))
    return done

def run(url, n=10, progress=lambda msg, frac=None: print(msg), watermark=None):
    progress("Старт...", 0.02)
    vid, title = get_meta(url)
    out_dir = os.path.join(OUT_DIR, title)
    os.makedirs(out_dir, exist_ok=True)
    video, subs = download(url, vid, progress)
    if not subs:
        raise RuntimeError("У видео нет русских субтитров на YouTube. Возьми ролик с русскими сабами.")
    hot = None
    if cfg.load().get("smart_select", True):
        try:
            progress("Анализ звука (где смех/крик/реакции)...", 0.27)
            hot = signals.hot_timestamps(video, top=max(20, n * 3))
            if hot:
                _logline(f"[signals] горячих точек по звуку: {len(hot)}")
        except Exception as e:
            _logline(f"[signals] пропуск анализа звука: {e}")
    progress("Claude выбирает лучшие моменты...", 0.30)
    sel = select_moments(subs, n, progress, signals=hot)
    # Защита: выкинуть моменты за пределами видео (субтитры бывают длиннее, чем сам ролик),
    # иначе ffmpeg делает пустые 0-байтные файлы.
    dur = video_dur(video)
    if dur > 0:
        good = []
        for m in sel:
            if m["start"] >= dur - 3:
                continue
            m["end"] = min(m["end"], dur - 0.2)
            if m["end"] - m["start"] >= 5:
                good.append(m)
        if len(good) < len(sel):
            progress(f"Отбросил {len(sel) - len(good)} момент(ов) за пределами видео", None)
        sel = good
    json.dump(sel, open(os.path.join(out_dir, "selected.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    progress(f"Режу {len(sel)} роликов твоим стилем...", 0.45)
    _run([PY, CUTPY, video,
          os.path.join(out_dir, "selected.json"), out_dir, "--prefix=ролик"])
    cues = None                                   # родные YT-сабы для прожига (точные слова, не Groq)
    try:
        cues = yt_subs.parse_srt(subs) if subs else None
        if cues:
            _logline(f"[subs] родных YT-реплик: {len(cues)} — субтитры из них, Groq только фоллбэком")
    except Exception as e:
        _logline(f"[subs] YT-сабы не разобрал ({e}) → Groq")
    done = _subtitle_all(sel, out_dir, progress, watermark, cues=cues)
    # Очистка диска: после успешной нарезки удалить исходное скачанное видео + субтитры
    # (готовые клипы в OUT_DIR не трогаем). Отключается флагом config "video_keep_source".
    if done > 0 and not bool(cfg.load().get("video_keep_source", False)):
        freed = _cleanup_source(vid)
        if freed:
            progress(f"Освободил диск: удалил исходник ({freed} файл(ов))", None)
    progress(f"Готово! Роликов: {done}", 1.0)
    return out_dir

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--subs-only":
        folder = sys.argv[2] if len(sys.argv) > 2 else OUT_DIR
        sel = json.load(open(os.path.join(folder, "selected.json"), encoding="utf-8-sig"))
        n = _subtitle_all(sel, folder, lambda msg, frac=None: print(msg, flush=True))
        print(f"Готово, роликов: {n}")
    elif len(sys.argv) > 1 and sys.argv[1] == "--watermark":
        folder = sys.argv[2]
        wm = "@narezkivid"
        try:
            wm = cfg.load().get("watermark") or wm
        except Exception:
            pass
        clips = [p for p in glob.glob(os.path.join(folder, "*.mp4")) if "_shorts" not in os.path.basename(p)]
        for c in clips:
            print("знак ->", os.path.basename(c), flush=True)
            add_watermark_to(c, wm)
        print(f"Готово, обработано: {len(clips)}")
    elif len(sys.argv) > 1:
        run(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 10)
    else:
        print('python pipeline.py "ССЫЛКА" [N]   |   python pipeline.py --subs-only [папка]')
