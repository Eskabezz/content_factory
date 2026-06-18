#!/usr/bin/env python3
"""whisper word-level JSON -> ASS karaoke subtitles + AI hook text + emoji enrichment.

Usage:
    python3 make_subs.py input.json output.ass
Если ANTHROPIC_API_KEY задан — добавит сверху клипа цепляющий hook-текст через Haiku.
"""
import json, sys, os, re

# Эмодзи к словам-реакциям (рендерятся в ASS если шрифт поддерживает).
EMOJI_MAP = {
    'охуеть': '😱', 'охуенно': '🔥', 'охренеть': '😱', 'офигеть': '😱',
    'пиздец': '💀', 'пизда': '💀', 'нихуя': '🤯', 'нифига': '🤯',
    'жесть': '😨', 'жестко': '😨', 'жёстко': '😨',
    'ого': '😲', 'ничосе': '😲', 'ничоси': '😲',
    'блядь': '💢', 'блять': '💢', 'бля': '💢',
    'бомба': '💣', 'круто': '💯', 'класс': '💯',
    'ха-ха': '😂', 'хаха': '😂', 'хах': '😂',
    'давай': '🚀', 'смотри': '👀',
    'нет': '🙅', 'нееет': '🙅', 'неееет': '🙅',
    'дурак': '🤡', 'тупой': '🤡', 'дебил': '🤡', 'мудак': '🤡',
    'хуй': '🍌', 'хуйня': '🚮',
    'ебать': '🔨', 'ёб': '🔨',
    'сука': '🐶',
    'долбоеб': '🤡', 'долбоёб': '🤡',
    'обалдеть': '😱', 'афигеть': '😱',
}

# Маскируем мат звёздочками: "блядь" -> "б***ь", "хуй" -> "х*й".
MAT_RE = re.compile(
    r'('
    r'ху[йяеёиюйёв]|хуёв|хуев|охуе|нахуй|похуй|похую|нихуя|нихуё|'
    r'пизд|'
    r'ебал|ебан|ебат|ебут|ебуч|еблан|ёбан|ёбат|ёбн|ебн|ебло|охуе|заеб|заёб|въеб|въёб|выеб|выёб|'
    r'блят|бляд|'
    r'мудак|мудил|мудоз|'
    r'манда|манде|манду|'
    r'сука|сук[еию]|'
    r'пидор|пидар|педик|долбоёб|долбоеб|'
    r'залуп|дроч|хер[ня]'
    r')',
    re.IGNORECASE
)

def censor(word: str) -> str:
    """Если слово содержит мат — оставляем первый и последний символ, середину на *."""
    stripped = word.strip()
    if not stripped:
        return word
    if MAT_RE.search(stripped.lower()):
        if len(stripped) <= 2:
            masked = stripped[0] + '*'
        else:
            masked = stripped[0] + '*' * (len(stripped) - 2) + stripped[-1]
        # сохранить ведущие/хвостовые пробелы из оригинала
        lead = word[:len(word) - len(word.lstrip())]
        tail = word[len(word.rstrip()):]
        return lead + masked + tail
    return word

# ---------- НАСТРОЙКИ СТИЛЯ (подкручивай при необходимости) ----------
FONT          = "Inter"          # если нет — поменяй на "Arial Black"
FONT_SIZE     = 76
COLOR_PAST    = "&H00FFFFFF"     # белый (BGR + alpha)
COLOR_NOW     = "&H00B43CD8"     # пурпурный (как в референсе)
OUTLINE_COLOR = "&H64000000"     # чёрная полупрозрачная обводка
SHADOW        = 0
OUTLINE       = 3
MARGIN_V      = 320              # отступ снизу
MARGIN_LR     = 80               # отступы по бокам, чтобы не вылезало
WORDS_PER_LINE = 3               # сколько слов держать в строке одновременно
MAX_LINE_DUR  = 4.0              # макс длительность одной "строки", сек
# --------------------------------------------------------------------

ASS_HEADER = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Karaoke,{FONT},{FONT_SIZE},{COLOR_PAST},{COLOR_NOW},{OUTLINE_COLOR},&H00000000,1,0,0,0,100,100,0,0,1,{OUTLINE},{SHADOW},2,{MARGIN_LR},{MARGIN_LR},{MARGIN_V},204

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

def fmt_time(sec):
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec - h*3600 - m*60
    return f"{h}:{m:02d}:{s:05.2f}"

def load_words(json_path):
    """Поддерживает оба формата: openai-whisper (--word_timestamps True) и
    faster-whisper (вручную сохранённые segments с words)."""
    data = json.load(open(json_path, 'r', encoding='utf-8'))
    words = []
    for seg in data.get('segments', []):
        for w in seg.get('words', []):
            # openai-whisper: {'word': ' слово', 'start': ..., 'end': ...}
            txt = (w.get('word') or w.get('text') or '').strip()
            if not txt:
                continue
            txt = censor(txt)
            words.append({'text': txt, 'start': w['start'], 'end': w['end']})
    return words

def group_lines(words):
    """Разбивает поток слов на 'строки' по WORDS_PER_LINE и MAX_LINE_DUR."""
    lines = []
    cur = []
    for w in words:
        if cur and (len(cur) >= WORDS_PER_LINE or (w['end'] - cur[0]['start']) > MAX_LINE_DUR):
            lines.append(cur)
            cur = []
        cur.append(w)
    if cur:
        lines.append(cur)
    return lines

def line_to_events(line):
    """Для каждой строки делаем N event'ов: на каждое слово — кадр где оно подсвечено."""
    events = []
    for i, focus in enumerate(line):
        # текст: слова до focus — белые, focus — пурпурный, после — белые но «бледнее» можно опустить
        parts = []
        for j, w in enumerate(line):
            if j == i:
                parts.append(f"{{\\c{COLOR_NOW}}}{w['text']}{{\\c{COLOR_PAST}}}")
            else:
                parts.append(w['text'])
        text = ' '.join(parts)
        start = focus['start']
        # конец = начало следующего слова, либо конец focus
        end = line[i+1]['start'] if i+1 < len(line) else focus['end']
        if end <= start:
            end = start + 0.1
        events.append((start, end, text))
    return events

def main(in_json, out_ass):
    words = load_words(in_json)
    if not words:
        print("Нет слов в JSON", file=sys.stderr); sys.exit(1)
    lines = group_lines(words)
    out = [ASS_HEADER]
    for line in lines:
        for start, end, text in line_to_events(line):
            out.append(f"Dialogue: 0,{fmt_time(start)},{fmt_time(end)},Karaoke,,0,0,0,,{text}")
    open(out_ass, 'w', encoding='utf-8').write('\n'.join(out))
    print(f"OK: {out_ass} ({len(lines)} строк, {len(words)} слов)")

if __name__ == '__main__':
    if len(sys.argv) != 3:
        print("Usage: python3 make_subs.py input.json output.ass"); sys.exit(2)
    main(sys.argv[1], sys.argv[2])
