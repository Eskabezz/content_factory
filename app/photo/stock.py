# stock.py — пул спокойных стоковых фонов (CC0) для психологии вместо Flux-генерации.
#
# Идея: дед (рецепты) генерится Flux/Kontext, а психология берёт фон из готового пула
# спокойных картинок (природа/абстракция/текстуры). Пул собирается РАЗОВО с Openverse
# (keyless API, фильтр license=cc0,pdm — атрибуция не требуется) и лежит на диске.
# Рантайм только выбирает случайный файл без повторов — без сети, без ключей, без расходов.
#
# Сборка пула:   python -m photo.stock fetch [niche] [target]
# Рантайм:       stock.pick_bg(out_path, niche="psychology") -> out_path | None
import io
import json
import os
import random
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from photo import store

_OPENVERSE = "https://api.openverse.org/v1/images/"
_UA = {"User-Agent": "zavod-stock/1.0 (+calm backgrounds)"}

# Спокойные темы для фона психологии. Каждая даёт несколько CC0-картинок.
_QUERIES = {
    "psychology": [
        "calm fog forest", "misty mountains", "calm sea horizon", "still lake reflection",
        "soft clouds sky", "pastel sunset sky", "autumn leaves bokeh", "snow winter landscape",
        "desert sand dunes", "lavender field", "green rolling hills", "warm bokeh lights",
        "abstract soft gradient", "smooth pastel texture", "zen stones water", "candle warm light",
        "rain on window", "starry night sky", "calm ocean waves", "minimal pampas grass",
        "soft morning light meadow", "blurred forest light",
    ],
}


def pool_dir(niche="psychology"):
    return os.path.join(store.DATA_DIR, "stock", niche)


def _used_path(niche):
    return os.path.join(pool_dir(niche), "_used.json")


def list_pool(niche="psychology"):
    d = pool_dir(niche)
    if not os.path.isdir(d):
        return []
    return sorted(f for f in os.listdir(d)
                  if f.lower().endswith((".jpg", ".jpeg", ".png")))


# ---------------- рантайм: выбор фона без повторов ----------------
def pick_bg(out_path, niche="psychology", c=None, log=print):
    """Скопировать случайный неиспользованный фон из пула в out_path.
    Возвращает out_path или None (если пул пуст — вызвавший сделает фоллбэк)."""
    pool = list_pool(niche)
    if not pool:
        return None
    d = pool_dir(niche)
    # недавно использованные держим в _used.json, чтобы не повторяться, пока пул не отыграет
    try:
        used = json.load(open(_used_path(niche), encoding="utf-8"))
        if not isinstance(used, list):
            used = []
    except Exception:
        used = []
    avoid = set(used[-min(len(pool) - 1, max(15, len(pool) // 2)):]) if len(pool) > 1 else set()
    choices = [f for f in pool if f not in avoid] or pool
    pick = random.choice(choices)
    used.append(pick)
    used = used[-200:]
    try:
        os.makedirs(d, exist_ok=True)
        json.dump(used, open(_used_path(niche), "w", encoding="utf-8"))
    except Exception as e:
        log(f"[stock] не записал _used.json: {e}")
    # копируем в out_path (downstream рендер ждёт обычный файл-картинку)
    try:
        with open(os.path.join(d, pick), "rb") as src, open(out_path, "wb") as dst:
            dst.write(src.read())
        log(f"[stock] фон из пула: {pick} ({len(pool)} в пуле)")
        return out_path
    except Exception as e:
        log(f"[stock] не скопировал фон {pick}: {e}")
        return None


# ---------------- сборка пула (разово) ----------------
def _search(query, page_size=20, page=1):
    qs = urllib.parse.urlencode({
        "q": query, "license": "cc0,pdm", "size": "large",
        "mature": "false", "page_size": page_size, "page": page,
    })
    req = urllib.request.Request(_OPENVERSE + "?" + qs, headers=_UA)
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r).get("results", [])


def _download(url, timeout=60):
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _to_square(data, size=1080):
    from PIL import Image
    im = Image.open(io.BytesIO(data)).convert("RGB")
    w, h = im.size
    s = min(w, h)
    left, top = (w - s) // 2, (h - s) // 2
    im = im.crop((left, top, left + s, top + s)).resize((size, size), Image.LANCZOS)
    return im


def fetch(niche="psychology", target=100, per_query=20, log=print):
    """Разово собрать пул фонов с Openverse (CC0). Идемпотентно: пропускает уже скачанные id."""
    queries = _QUERIES.get(niche)
    if not queries:
        log(f"[stock] нет запросов для ниши {niche}")
        return 0
    d = pool_dir(niche)
    os.makedirs(d, exist_ok=True)
    meta_path = os.path.join(d, "_meta.json")
    try:
        meta = json.load(open(meta_path, encoding="utf-8"))
    except Exception:
        meta = {}
    have = {os.path.splitext(f)[0] for f in list_pool(niche)}
    saved = 0
    for q in queries:
        if len(have) >= target:
            break
        try:
            results = _search(q, page_size=per_query)
        except Exception as e:
            log(f"[stock] поиск «{q}» упал: {e}")
            continue
        for r in results:
            if len(have) >= target:
                break
            fid = (r.get("id") or "").replace("/", "_")
            url = r.get("url")
            if not fid or not url or fid in have:
                continue
            try:
                im = _to_square(_download(url))
            except Exception as e:
                log(f"[stock] {fid[:8]} пропуск: {e}")
                continue
            try:
                im.save(os.path.join(d, f"{fid}.jpg"), quality=88)
            except Exception as e:
                log(f"[stock] {fid[:8]} не сохранил: {e}")
                continue
            have.add(fid)
            saved += 1
            meta[fid] = {"q": q, "license": r.get("license"),
                         "source": r.get("source"), "url": r.get("foreign_landing_url")}
            log(f"[stock] +{saved}: {fid[:10]} ({q})")
    try:
        json.dump(meta, open(meta_path, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    except Exception:
        pass
    log(f"[stock] готово: {len(have)} в пуле ниши {niche} (+{saved} новых)")
    return saved


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "fetch"
    nm = sys.argv[2] if len(sys.argv) > 2 else "psychology"
    if cmd == "fetch":
        tgt = int(sys.argv[3]) if len(sys.argv) > 3 else 100
        fetch(nm, target=tgt)
    elif cmd == "list":
        print(len(list_pool(nm)), "files in", pool_dir(nm))
    else:
        print("usage: python -m photo.stock [fetch|list] [niche] [target]")
