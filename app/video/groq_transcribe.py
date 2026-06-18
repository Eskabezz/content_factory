#!/usr/bin/env python3
# groq_transcribe.py — транскрипция аудио через Groq API (whisper-large-v3).
# Замена faster_whisper_run.py (тот на CUDA — на сервере без GPU не идёт).
# Выдаёт ТОТ ЖЕ JSON, что ел make_subs.py: {"segments":[{start,end,text,words:[{word,start,end}]}],"language"}.
# Без SDK groq — обычный multipart POST через requests (без новой зависимости, легко для 1 vCPU).
#
# Usage: python -m video.groq_transcribe input.mp4 output.json [language]
import os, sys, json, subprocess, tempfile, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # видеть cfg при запуске как скрипт

import requests

import cfg

GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
MODEL = "whisper-large-v3"
LANG = "ru"
MAX_TRIES = 3
GEN_TIMEOUT = 300          # с
MAX_FILE_MB = 25           # лимит Groq на размер файла


def to_whisper_json(groq_resp, language=None):
    """Groq verbose_json → формат faster-whisper, который потребляет make_subs.load_words().
    Groq при timestamp_granularities=["word"] кладёт слова в TOP-LEVEL "words"; make_subs
    ждёт segments[].words[] и всё равно плющит их в один поток — поэтому собираем все слова
    в ОДИН сегмент (порядок сохраняется, что и нужно субтитрам)."""
    resp = groq_resp or {}
    src = resp.get("words")
    if not src:   # фоллбэк: слова вложены в сегменты
        src = [w for seg in resp.get("segments", []) for w in seg.get("words", [])]
    words = []
    for w in src or []:
        txt = w.get("word") or w.get("text") or ""
        if "start" not in w or "end" not in w:
            continue
        words.append({"word": txt, "start": float(w["start"]), "end": float(w["end"])})
    seg = {
        "start": words[0]["start"] if words else 0.0,
        "end": words[-1]["end"] if words else 0.0,
        "text": resp.get("text", ""),
        "words": words,
    }
    return {"segments": [seg], "language": language or resp.get("language") or LANG}


def _extract_audio(src, wav_path, sr=16000):
    """Извлечь моно-WAV 16кГц из видео/аудио (Groq хватает компактного аудио)."""
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
           "-i", src, "-ac", "1", "-ar", str(sr), "-acodec", "pcm_s16le", wav_path]
    subprocess.run(cmd, check=True, timeout=GEN_TIMEOUT)
    return wav_path


def _post_groq(wav_path, api_key, language, log=print):
    """Multipart POST к Groq с ретраями. Возвращает распарсенный verbose_json."""
    size_mb = os.path.getsize(wav_path) / (1024 * 1024)
    if size_mb > MAX_FILE_MB:
        raise RuntimeError(f"аудио {size_mb:.1f} МБ > лимита Groq {MAX_FILE_MB} МБ — нужен клип короче")
    last = None
    for attempt in range(1, MAX_TRIES + 1):
        try:
            with open(wav_path, "rb") as f:
                r = requests.post(
                    GROQ_URL,
                    headers={"Authorization": f"Bearer {api_key}"},
                    files={"file": (os.path.basename(wav_path), f, "audio/wav")},
                    data={"model": MODEL, "language": language,
                          "response_format": "verbose_json",
                          "timestamp_granularities[]": ["word", "segment"]},
                    timeout=GEN_TIMEOUT)
            if r.status_code in (401, 403):
                raise RuntimeError(f"Groq отклонил ключ ({r.status_code}) — проверь groq_api_key. {r.text[:200]}")
            if r.status_code == 429 or r.status_code >= 500:
                raise requests.RequestException(f"Groq {r.status_code}: {r.text[:200]}")
            r.raise_for_status()
            return r.json()
        except RuntimeError:
            raise
        except (requests.RequestException, ValueError) as e:
            last = e
            if attempt < MAX_TRIES:
                delay = 2 ** attempt
                log(f"[groq] попытка {attempt} не удалась: {e}; повтор через {delay}с")
                time.sleep(delay)
    raise RuntimeError(f"Groq: транскрипция не удалась после {MAX_TRIES} попыток: {last}")


def transcribe(input_path, output_json, language=LANG, log=print):
    """Извлечь аудио → Groq → сохранить JSON в формате make_subs. Возвращает output_json."""
    api_key = cfg.get("groq_api_key") or ""
    if not api_key:
        raise RuntimeError("нет groq_api_key в конфиге — субтитры через Groq невозможны")
    wav = os.path.join(tempfile.gettempdir(), os.path.basename(output_json) + ".wav")
    try:
        log(f"[groq] извлекаю аудио из {os.path.basename(input_path)}…")
        _extract_audio(input_path, wav)
        resp = _post_groq(wav, api_key, language, log=log)
        data = to_whisper_json(resp, language=language)
        out_dir = os.path.dirname(output_json)
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        json.dump(data, open(output_json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        log(f"[groq] готово: {len(data['segments'][0]['words'])} слов → {output_json}")
        return output_json
    finally:
        try:
            if os.path.exists(wav):
                os.remove(wav)
        except OSError:
            pass


def main():
    if len(sys.argv) < 3:
        print("Usage: python -m video.groq_transcribe input.mp4 output.json [language]")
        sys.exit(2)
    lang = sys.argv[3] if len(sys.argv) > 3 else LANG
    try:
        transcribe(sys.argv[1], sys.argv[2], language=lang)
    except Exception as e:
        print(f"[groq] ОШИБКА: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
