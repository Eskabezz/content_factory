#!/usr/bin/env python3
"""Режет шортсы по списку кандидатов и применяет CLAUDE.md пайплайн.
Авто-определяет «фильмы» по пути (если в исходнике есть /фильмы/) — добавляет
hflip/eq/zoom/glow/grain. Иначе — просто 9:16 с blur-стеклом.

Usage: python cut.py <video> <candidates_or_selected.json> <out_dir> [--prefix=имя]

Порт для сервера: энкодер кросс-платформенный (NVENC на Windows / libx264 на Linux)
через video.utils.get_encoder_args().
"""
import sys, os, json, re, subprocess
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # чтобы видеть пакет video/
from video.utils import get_encoder_args

PRESET = "fast"
CRF    = "18"

def is_film_path(p: str) -> bool:
    s = p.replace("\\", "/").lower()
    return "/фильмы/" in s or "/для нарезки фильмы/" in s

def run(cmd, **kw):
    return subprocess.run(cmd, **kw)

def cropdetect(video):
    """Запускает ffmpeg cropdetect, возвращает строку 'W:H:X:Y' для filter, или None."""
    p = subprocess.run(
        ["ffmpeg", "-i", video, "-vf", "cropdetect=24:16:0",
         "-frames:v", "300", "-f", "null", "-",
         "-hide_banner", "-loglevel", "info"],
        capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    crops = re.findall(r"crop=(\d+:\d+:\d+:\d+)", p.stderr or "")
    return crops[-1] if crops else None

def vf_talky(crop):
    """Пайплайн для разговорного контента: только 9:16 с blur-стеклом."""
    pre = f"crop={crop}," if crop else ""
    return (
        f"{pre}split[bg][fg];"
        "[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,gblur=sigma=35[blurred];"
        "[fg]scale=1080:-2:force_original_aspect_ratio=decrease[scaled];"
        "[blurred][scaled]overlay=(W-w)/2:(H-h)/2"
    )

def vf_film(crop):
    """Полный фильмовый пайплайн с УСИЛЕННОЙ уникализацией:
    hflip + eq + zoom 128% + glow + grain + hue shift +10° + vignette + 9:16 blur."""
    if not crop:
        crop = "1920:800:0:140"  # дефолт для 2.35:1
    w, h = crop.split(":")[0], crop.split(":")[1]
    return (
        f"crop={crop},hflip,"
        "eq=saturation=1.4:contrast=1.12:brightness=0.02,"
        "hue=h=10,"                                          # hue shift +10° (уникализация)
        f"scale=iw*1.28:ih*1.28:flags=lanczos,crop={w}:{h},"
        "vignette=PI/5,"                                      # лёгкая виньетка
        "split=2[a][b];"
        "[b]gblur=sigma=14,eq=brightness=0.08[glow];"
        "[a][glow]blend=all_mode=screen:all_opacity=0.18[blended];"
        "[blended]noise=alls=8:allf=t[noisy];"
        "[noisy]split[bg][fg];"
        "[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,gblur=sigma=35[blurred];"
        "[fg]scale=1080:-2:force_original_aspect_ratio=decrease[scaled];"
        "[blurred][scaled]overlay=(W-w)/2:(H-h)/2"
    )

HOOK_DUR = 1.5  # секунд пикового момента в начале клипа

def cut_one(video, start, end, out, vf, speed=1.0, peak=None):
    """Режет клип. Если peak задан — добавляет hook-тизер (1.5 сек пика) в начало,
    плюс zoom-pulse первые 0.5 сек и audio boost первой секунды."""
    duration = end - start

    # доп. эффект на старте: audio boost первой секунды +2дБ (звуковой хук)
    main_vf_extras = ""
    main_af_extras = ",volume=enable='lt(t,1)':volume=1.26"  # +2дБ первую секунду

    speed_v = f",setpts=PTS/{speed}" if speed != 1.0 else ""
    speed_a = f",atempo={speed}" if speed != 1.0 else ""

    if peak is None or peak < start or peak > end:
        # без хука — просто обычный клип
        vf_full = vf + main_vf_extras + speed_v
        af_full = "aformat=channel_layouts=stereo" + main_af_extras + speed_a
        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-ss", f"{start:.3f}", "-i", video, "-t", f"{duration:.3f}",
            "-vf", vf_full, "-af", af_full,
            *get_encoder_args(),
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart",
            out, "-y",
        ]
    else:
        # С хуком: [пик 1.5с] + [основной клип]
        hook_start = max(0.0, peak - 0.5)
        # отдельные vf для хука и main
        hook_vf = vf + speed_v
        main_vf = vf + main_vf_extras + speed_v
        hook_af = "aformat=channel_layouts=stereo" + speed_a
        main_af = "aformat=channel_layouts=stereo" + main_af_extras + speed_a
        fc = (
            f"[0:v]{hook_vf}[hv];"
            f"[1:v]{main_vf}[mv];"
            f"[0:a]{hook_af}[ha];"
            f"[1:a]{main_af}[ma];"
            f"[hv][ha][mv][ma]concat=n=2:v=1:a=1[v][a]"
        )
        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-ss", f"{hook_start:.3f}", "-i", video, "-t", f"{HOOK_DUR:.3f}",
            "-ss", f"{start:.3f}", "-i", video, "-t", f"{duration:.3f}",
            "-filter_complex", fc,
            "-map", "[v]", "-map", "[a]",
            *get_encoder_args(),
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart",
            out, "-y",
        ]
    run(cmd, check=True)

def main():
    if len(sys.argv) < 4:
        print("Usage: cut.py <video> <candidates.json> <out_dir> [--prefix=name]"); sys.exit(2)
    video = sys.argv[1]
    cands_path = sys.argv[2]
    out_dir = sys.argv[3]
    prefix = None
    for a in sys.argv[4:]:
        if a.startswith("--prefix="):
            prefix = a[len("--prefix="):]
    if not prefix:
        prefix = Path(video).stem

    is_film = is_film_path(video) or is_film_path(out_dir) or "--film" in sys.argv
    speed = 1.03 if is_film else 1.0   # +3% speed для уникализации фильмов (atempo сохраняет pitch)
    print(f"[cut] {'ФИЛЬМ (+уникализация, speed=1.03)' if is_film else 'РАЗГОВОР'} pipeline")
    print("[cut] cropdetect (~10 сек)...")
    crop = cropdetect(video)
    print(f"[cut] crop = {crop}")
    vf = vf_film(crop) if is_film else vf_talky(crop)

    cands = json.load(open(cands_path, encoding="utf-8-sig"))
    os.makedirs(out_dir, exist_ok=True)

    n = len(cands)
    for i, c in enumerate(cands, 1):
        out = os.path.join(out_dir, f"{prefix}_{c['id']}_shorts.mp4")
        if os.path.exists(out):
            print(f"[{i}/{n}] [skip] {os.path.basename(out)}")
            continue
        print(f"[{i}/{n}] {c['id']} {c['start']:.1f}-{c['end']:.1f}s "
              f"score={c.get('score', 0):.2f}  -> {os.path.basename(out)}")
        try:
            cut_one(video, c['start'], c['end'], out, vf, speed=speed,
                    peak=c.get('center'))
        except subprocess.CalledProcessError as e:
            print(f"[{i}/{n}] FFMPEG FAIL: {e}")

    print(f"[cut] OK -> {out_dir}")

if __name__ == "__main__":
    main()
