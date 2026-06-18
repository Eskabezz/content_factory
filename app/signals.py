# signals.py — быстрый аудио-анализ исходника: находит "горячие" места
# (громкость + онсеты + всплески энергии) и отдаёт их таймкоды ЧЧ:ММ:СС.
# Это ПОДСКАЗКА мозгу (brain): где смех/крик/реакция. Whisper НЕ нужен —
# транскрипт уже есть из субтитров; тут только звуковой сигнал, потому быстро.
import os, subprocess, tempfile

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _extract_wav(video, sr=16000):
    wav = os.path.join(tempfile.gettempdir(), "zavod_signals.wav")
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", video, "-ac", "1", "-ar", str(sr), "-vn", wav],
                   check=True, creationflags=NOWIN)
    return wav


def _hhmmss(sec):
    sec = int(sec)
    return f"{sec // 3600:02d}:{(sec % 3600) // 60:02d}:{sec % 60:02d}"


def hot_timestamps(video, top=20, sr=16000, min_gap=8):
    """Список 'ЧЧ:ММ:СС' — самые сильные по звуку моменты (всплески энергии).
    Возвращает [] при любой проблеме (вызывающий просто работает без подсказки)."""
    try:
        import numpy as np
        import librosa
    except Exception:
        return []
    wav = None
    try:
        wav = _extract_wav(video, sr)
        y, sr = librosa.load(wav, sr=sr, mono=True)
    except Exception:
        return []
    finally:
        if wav:
            try:
                os.remove(wav)
            except Exception:
                pass
    if y is None or y.size == 0:
        return []

    import numpy as np
    hop = sr  # 1 кадр = 1 секунда
    try:
        rms = librosa.feature.rms(y=y, frame_length=sr, hop_length=hop)[0]
        onset = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    except Exception:
        return []
    n = min(len(rms), len(onset))
    if n == 0:
        return []
    rms, onset = np.asarray(rms[:n], float), np.asarray(onset[:n], float)

    def norm(a):
        return (a - a.min()) / (a.max() - a.min() + 1e-9)

    score = 0.5 * norm(rms) + 0.5 * norm(onset)
    # всплеск = насколько секунда выше локального среднего предыдущих 4 сек
    burst = np.zeros(n)
    for t in range(n):
        base = score[max(0, t - 4):t]
        burst[t] = score[t] - (base.mean() if base.size else 0)
    final = score + np.clip(burst, 0, None)

    order = np.argsort(final)[::-1]
    picked = []
    for i in order:
        i = int(i)
        if all(abs(i - j) >= min_gap for j in picked):
            picked.append(i)
        if len(picked) >= top:
            break
    picked.sort()
    return [_hhmmss(i) for i in picked]  # индекс кадра == секунда (hop=sr)
