# utils.py — кросс-платформенные хелперы видео-движка.
import os


def get_encoder_args(os_name=None, cfg_encoder=None):
    """Аргументы ffmpeg-энкодера видео.
    Windows → NVENC (GPU), Linux/прочее → libx264 (CPU, настроен на слабый сервер 1 vCPU).
    cfg_encoder ("nvenc"|"libx264") — явное переопределение из конфига (photo→video).
    os_name — для тестов; по умолчанию os.name."""
    name = (os_name or os.name)
    choice = (cfg_encoder or "").lower().strip()
    if choice in ("nvenc", "h264_nvenc"):
        use_nvenc = True
    elif choice in ("libx264", "x264", "cpu"):
        use_nvenc = False
    else:
        use_nvenc = (name == "nt")   # авто: NVENC только на Windows
    if use_nvenc:
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "20", "-b:v", "0"]
    # libx264: veryfast + crf 21 — приемлемое качество при 1 vCPU
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p"]
