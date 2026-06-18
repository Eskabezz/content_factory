# enrich.py — добавляет к ГОТОВОМУ ролику:
#   • фоновую музыку с дакингом (музыка тише под голосом, sidechaincompress)
#   • мем-SFX (vine boom / airhorn / record-scratch) в "панчи" — по реакц-словам whisper
# Трогает ТОЛЬКО звук → видео копируется (-c:v copy): быстро и без потери качества.
# Нет ассетов в папках музыка/ и звуки/ → тихий no-op, ничего не ломает.
import os, json, glob, random, subprocess
import cfg

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # ...\контент завод

# слова-реакции, на которые ставим звук-стинг (одиночные токены)
PUNCH_WORDS = {
    "что", "нихуя", "охуеть", "ахуеть", "охуенно", "пиздец", "блять", "блядь",
    "жесть", "ого", "ничосе", "ничегосе", "ебать", "капец", "вау", "боже",
    "офигеть", "сука", "господи", "ужас", "класс", "огонь", "нифига",
}


def _si():
    if os.name != "nt":
        return None
    s = subprocess.STARTUPINFO()
    s.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    s.wShowWindow = 0
    return s


def _dur(path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=nokey=1:noprint_wrappers=1", path],
                           capture_output=True, text=True, creationflags=NOWIN, startupinfo=_si())
        return float((r.stdout or "0").strip() or 0)
    except Exception:
        return 0.0


def _glob_audio(d):
    return [p for ext in ("*.mp3", "*.wav", "*.m4a", "*.aac", "*.ogg", "*.flac")
            for p in glob.glob(os.path.join(d, ext))]


def _music_dir(c):
    return c.get("music_dir") or os.path.join(ROOT, "музыка")


def _sfx_dir(c):
    return c.get("sfx_dir") or os.path.join(ROOT, "звуки")


def _pick_music(c):
    files = _glob_audio(_music_dir(c))
    return random.choice(files) if files else None


def _sfx_map(c):
    return {os.path.splitext(os.path.basename(p))[0].lower(): p
            for p in _glob_audio(_sfx_dir(c))}


def _words(jp):
    """whisper-json -> [(word_lower, start_sec)]."""
    try:
        data = json.load(open(jp, encoding="utf-8-sig"))
    except Exception:
        return []
    out = []
    for seg in data.get("segments", []):
        for w in (seg.get("words") or []):
            t = w.get("start")
            txt = (w.get("word") or "").strip().lower().strip(".,!?…»«\"' ")
            if txt and t is not None:
                out.append((txt, float(t)))
    return out


def _punch_times(jp, clip_dur, max_n=3, gap=2.0):
    hits = sorted(t for (w, t) in _words(jp)
                  if w in PUNCH_WORDS and 0.3 < t < clip_dur - 0.3)
    picked = []
    for t in hits:
        if all(abs(t - p) >= gap for p in picked):
            picked.append(t)
        if len(picked) >= max_n:
            break
    return picked


def apply(clip, jp=None, log=print):
    """Накладывает музыку/SFX на готовый ролik (перезаписывает на месте). Возвращает путь."""
    c = cfg.load()
    music = _pick_music(c) if c.get("music", True) else None
    sfx_map = _sfx_map(c) if c.get("sfx", True) else {}
    if not music and not sfx_map:
        return clip  # ассетов нет — выходим тихо

    dur = _dur(clip)
    if dur <= 0:
        return clip

    AF = "aformat=sample_rates=44100:channel_layouts=stereo"  # единый формат всех дорожек
    inputs = ["-i", clip]
    idx = 1
    fc = []

    if music:
        inputs += ["-stream_loop", "-1", "-i", music]  # музыка в петле на длину ролика
        mvol = float(c.get("music_volume", 0.22))
        fc.append(f"[0:a]{AF},asplit=2[voc][vkey]")
        fc.append(f"[{idx}:a]{AF},volume={mvol}[mraw]")
        fc.append("[mraw][vkey]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=300[mduck]")
        amix = ["[voc]", "[mduck]"]
        idx += 1
    else:
        fc.append(f"[0:a]{AF}[voc]")
        amix = ["[voc]"]

    if sfx_map and jp:
        sfx = (sfx_map.get("boom") or sfx_map.get("vine") or sfx_map.get("vineboom")
               or sfx_map.get("bonk") or sfx_map.get("airhorn")
               or next(iter(sfx_map.values())))
        svol = float(c.get("sfx_volume", 0.9))
        for t in _punch_times(jp, dur):
            inputs += ["-i", sfx]
            d = int(t * 1000)
            fc.append(f"[{idx}:a]{AF},adelay={d}|{d},volume={svol}[s{idx}]")
            amix.append(f"[s{idx}]")
            idx += 1

    if len(amix) == 1:
        return clip  # нечего микшировать

    n = len(amix)
    fc.append("".join(amix) + f"amix=inputs={n}:duration=first:normalize=0,"
              "alimiter=limit=0.95,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]")
    out = clip + ".enr.mp4"
    cmd = (["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"] + inputs +
           ["-filter_complex", ";".join(fc), "-map", "0:v", "-map", "[a]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out])
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", creationflags=NOWIN, startupinfo=_si())
    if r.returncode != 0 or not os.path.exists(out):
        log(f"[enrich] ffmpeg ошибка: {(r.stderr or '')[-300:]}")
        try:
            os.remove(out)
        except Exception:
            pass
        return clip
    os.replace(out, clip)
    n_sfx = len([a for a in amix if a.startswith("[s")])
    log(f"[enrich] музыка={'да' if music else 'нет'} sfx={n_sfx} -> {os.path.basename(clip)}")
    return clip
