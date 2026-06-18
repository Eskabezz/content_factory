# dedup.py — Дедуп-страж фото-завода.
# Перед публикацией сверяет КАРТИНКУ (перцептивный dHash) и ТЕКСТ (шинглы + Жаккар)
# нового поста с тем, что уже УШЛО в этот канал. Похожие помечает/пропускает (config),
# чтобы завод не выкладывал почти-дубли.
#
# Зависимостей сверх проекта НЕ добавляет: хэш картинки — на Pillow (он и так есть для
# рендера карточек), близость текста — чистый питон. Дёшево для 1-vCPU сервера.
import json

from PIL import Image

from photo import store

# ---------- дефолты (можно переопределить в config photo.dedup) ----------
DEFAULTS = {
    "enabled": True,
    "mode": "warn",            # "warn" (пометить+отчёт, но опубликовать) | "skip" (не публиковать) | "off"
    "image_hamming_max": 6,    # ≤6 различающихся бит из 64 → почти одинаковые картинки
    "text_jaccard_min": 0.8,   # ≥0.8 сходства шинглов → почти один и тот же текст
    "scope": "channel",        # сравнивать в пределах "channel" или "niche"
    "history_limit": 500,      # сколько последних сигнатур канала держать в сравнении
    "shingle_k": 3,            # размер словного шингла
}

_STOP = {
    "и", "в", "во", "на", "с", "со", "по", "из", "для", "от", "до", "за",
    "о", "об", "про", "как", "что", "это", "а", "но", "или", "же", "бы",
    "the", "a", "an", "of", "for", "to", "with", "how",
}


def cfg_dedup(c=None):
    d = dict(DEFAULTS)
    try:
        user = ((c or {}).get("photo") or {}).get("dedup") or {}
        d.update({k: v for k, v in user.items() if v is not None})
    except AttributeError:
        pass
    return d


# ---------- перцептивный хэш картинки (dHash) ----------
def dhash(image_path, size=8):
    """64-битный difference-hash. None, если файла нет / картинка не читается."""
    try:
        img = Image.open(image_path).convert("L").resize((size + 1, size), Image.LANCZOS)
    except Exception:
        return None
    px = img.load()
    bits = 0
    for y in range(size):
        for x in range(size):
            bits = (bits << 1) | (1 if px[x, y] > px[x + 1, y] else 0)
    return bits


def hamming(a, b):
    """Число различающихся бит между двумя целыми."""
    return bin(a ^ b).count("1")


def image_duplicate(phash, candidates, max_dist):
    """candidates: список (id, phash:int). Возвращает (id, dist) ближайшего в пределах
    max_dist или None. phash=None → None (нечего сравнивать)."""
    if phash is None:
        return None
    best = None
    for cid, ph in candidates:
        if ph is None:
            continue
        dist = hamming(phash, ph)
        if dist <= max_dist and (best is None or dist < best[1]):
            best = (cid, dist)
    return best


# ---------- близость текста (шинглы + Жаккар) ----------
def normalize_text(s):
    """нижний регистр, ё→е, пунктуация→пробел, схлопнуть пробелы."""
    s = (s or "").lower().replace("ё", "е")
    out = []
    for ch in s:
        out.append(ch if (ch.isalnum() or ch.isspace()) else " ")
    return " ".join("".join(out).split())


def _tokens(text):
    return [w for w in normalize_text(text).split() if w and w not in _STOP]


def shingles(text, k=3):
    """Множество словных k-шинглов. Если слов меньше k — берём сами токены."""
    toks = _tokens(text)
    if len(toks) < k:
        return set(toks)
    return {" ".join(toks[i:i + k]) for i in range(len(toks) - k + 1)}


def jaccard(a, b):
    """|A∩B| / |A∪B|. Пустые множества → 0.0."""
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def text_signature(text, k=3):
    """JSON-сохранимая сигнатура текста (отсортированный список шинглов)."""
    return sorted(shingles(text, k=k))


def text_duplicate(sig, candidates, min_sim):
    """sig: список шинглов. candidates: список (id, sig_list). Возвращает (id, sim)
    самого похожего ≥min_sim или None."""
    a = set(sig or [])
    if not a:
        return None
    best = None
    for cid, other in candidates:
        sim = jaccard(a, set(other or []))
        if sim >= min_sim and (best is None or sim > best[1]):
            best = (cid, sim)
    return best


# ---------- сигнатура поста + поиск/запоминание ----------
def signature(image_path, text, k=3):
    """(phash:int|None, text_sig:list) для пары картинка+текст."""
    return dhash(image_path) if image_path else None, text_signature(text, k=k)


def find_duplicate(channel, niche, phash, text_sig, c=None):
    """Ищет уже опубликованный почти-дубль в истории сигнатур канала/ниши.
    Возвращает {dup_of, by, image_dist|text_sim} или None."""
    d = cfg_dedup(c)
    scope_channel = channel if d["scope"] == "channel" else None
    scope_niche = niche if d["scope"] == "niche" else None
    rows = store.recent_content_sigs(channel=scope_channel, niche=scope_niche,
                                     limit=int(d["history_limit"]))

    img_cands = [(r["content_id"], r["phash"]) for r in rows]
    hit = image_duplicate(phash, img_cands, int(d["image_hamming_max"]))
    if hit:
        return {"dup_of": hit[0], "by": "image", "image_dist": hit[1]}

    txt_cands = [(r["content_id"], json.loads(r["text_sig"] or "[]")) for r in rows]
    hit = text_duplicate(text_sig, txt_cands, float(d["text_jaccard_min"]))
    if hit:
        return {"dup_of": hit[0], "by": "text", "text_sim": round(hit[1], 3)}
    return None


def remember(content_id, channel, niche, phash, text_sig):
    """Зафиксировать сигнатуру опубликованного поста для будущих сверок."""
    store.add_content_sig(content_id, channel, niche, phash, text_sig)
