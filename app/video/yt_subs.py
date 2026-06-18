# yt_subs.py — субтитры из РОДНЫХ YouTube-сабов (SRT), а не перераспознаванием Groq.
#
# Зачем: Groq (whisper) на быстрой/шумной речи комеди-шоу путает слова. А настоящие
# субтитры с ютуба мы и так скачиваем (по ним Claude выбирает моменты). Берём их текст —
# слова ровно как в видео. Тайминг у SRT пофразный, поэтому слова внутри реплики
# раскладываем равномерно — для караоке-подсветки этого достаточно, главное слова верные.
#
# pipeline.download уже кладёт SRT (ru/ru-orig). Клип режется простым [start,end] при speed=1.0
# (хук-тизер не добавляется — в моментах нет 'center'), поэтому время клипа = время_ориг − start.
# Если YT-сабов нет (Twitch и т.п.) — вызывающий откатывается на Groq.
import html
import re

_TS = re.compile(r"(\d+):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d+):(\d{2}):(\d{2})[,.](\d{3})")


def _sec(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def parse_srt(path):
    """SRT/VTT → [{start,end,text}] в секундах, с ДЕ-РОЛЛИНГОМ авто-сабов YouTube.

    YouTube auto-captions «катятся»: каждая реплика повторяет последнюю строку предыдущей
    и добавляет новую, плюс есть дубли-филлеры по ~10мс. Без чистки это даёт задвоенный
    текст и НАЛОЖЕННЫЕ караоке-события (два субтитра одновременно). Поэтому:
      • из каждой реплики берём только НОВЫЕ строки (которых не было в предыдущей);
      • чистые дубли/филлеры пропускаем;
      • гарантируем монотонный непересекающийся тайминг.
    Теги <...> вырезаются. На «чистых» (ручных) сабах поведение прежнее."""
    try:
        raw = open(path, encoding="utf-8-sig").read()
    except Exception:
        return []
    # 1) сырые реплики со СПИСКОМ текстовых строк (структуру строк сохраняем для де-роллинга)
    raw_cues, cur = [], None
    for line in raw.splitlines():
        m = _TS.search(line)
        if m:
            cur = {"start": _sec(*m.group(1, 2, 3, 4)),
                   "end": _sec(*m.group(5, 6, 7, 8)), "lines": []}
            raw_cues.append(cur)
        elif cur is not None:
            t = html.unescape(line)              # &gt;&gt; → >>, &amp; → &, &lt;c&gt; → <c>
            t = re.sub(r"<[^>]+>", "", t)         # вырезаем теги <c>, <00:00:..>, position и т.п.
            t = re.sub(r"\s*>{2,}\s*", " ", t)    # маркеры смены говорящего YouTube (>>, >>>)
            t = re.sub(r"\s+", " ", t).strip()
            if t and not t.isdigit():            # пропускаем строки-номера блоков
                cur["lines"].append(t)
    # 2) де-роллинг + монотонный тайминг
    out, prev_lines = [], []
    for c in raw_cues:
        new = [l for l in c["lines"] if l not in prev_lines]
        if c["lines"]:
            prev_lines = c["lines"]
        text = " ".join(new).strip()
        if not text:                              # чистый дубль/филлер — пропускаем
            continue
        start, end = c["start"], c["end"]
        if out and start < out[-1]["end"]:        # без перекрытия с предыдущей репликой
            start = out[-1]["end"]
        if end <= start:
            end = start + 0.3
        out.append({"start": start, "end": end, "text": text})
    return out


def words_for_window(cues, start, end, min_words=4, lead=0.0):
    """Слова из реплик, попадающих в окно [start,end] (сек, оригинал), в формате make_subs
    с временем ОТНОСИТЕЛЬНО начала клипа. Внутри реплики слова раскладываются равномерно.
    lead — сдвиг субтитров РАНЬШЕ речи (сек): авто-сабы YouTube запаздывают за звуком,
    поэтому время каждого слова уменьшаем на lead (клампим к 0). Дефолт 0.0 (без сдвига).
    Возвращает dict {"segments":[...],"language":"ru"} или None (мало слов → фоллбэк на Groq)."""
    if not cues:
        return None
    words = []
    for c in cues:
        if c["end"] <= start or c["start"] >= end:
            continue
        toks = c["text"].split()
        if not toks:
            continue
        dur = max(0.001, c["end"] - c["start"])
        step = dur / len(toks)
        for i, tok in enumerate(toks):
            ws = c["start"] + i * step
            we = c["start"] + (i + 1) * step
            if ws >= end or we <= start:
                continue
            rs = max(0.0, ws - start - lead)     # время относительно начала клипа (с лид-сдвигом)
            re_ = max(rs + 0.05, we - start - lead)
            words.append({"text": tok, "start": round(rs, 3), "end": round(re_, 3)})
    if len(words) < min_words:
        return None
    return {"segments": [{"start": words[0]["start"], "end": words[-1]["end"],
                          "text": " ".join(w["text"] for w in words), "words": words}],
            "language": "ru"}
