# pexels.py — поиск и скачивание реальных фото места через Pexels API (травел-ниша).
# Ключ — cfg pexels_api_key (секретный config). Pexels за Cloudflare → нужен браузерный
# User-Agent, иначе 403 (error code 1010). Лицензия Pexels — свободная, атрибуция не нужна.
import json
import os
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cfg
from photo import store

_API = "https://api.pexels.com/v1/search"
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")


def _key(c=None):
    return (c or cfg.load()).get("pexels_api_key") or ""


def _get_json(query, n, key):
    """Запрос к Pexels search. Возвращает распарсенный JSON (или кидает)."""
    qs = urllib.parse.urlencode({"query": query, "per_page": max(int(n), 1),
                                 "orientation": "landscape"})
    req = urllib.request.Request(
        _API + "?" + qs,
        headers={"Authorization": key, "User-Agent": _UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.load(r)


def search(query, n=3, c=None, log=print):
    """Список URL крупных фото (landscape) по запросу. [] при ошибке/без ключа."""
    key = _key(c)
    if not key:
        log("[pexels] нет pexels_api_key — пропуск")
        return []
    try:
        data = _get_json(query, n, key)
    except Exception as e:
        log(f"[pexels] поиск «{query}» упал: {e}")
        return []
    urls = []
    for p in (data.get("photos") or [])[:n]:
        src = p.get("src") or {}
        u = src.get("large2x") or src.get("large") or src.get("original")
        if u:
            urls.append(u)
    return urls


def _download(url, dst, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
    with open(dst, "wb") as f:
        f.write(data)
    return dst


def fetch_photos(query, cid, n=3, c=None, log=print):
    """Скачать до n фото места в MEDIA_DIR как {cid}_travel_{i}.jpg. Список путей (может быть < n)."""
    urls = search(query, n=n, c=c, log=log)
    os.makedirs(store.MEDIA_DIR, exist_ok=True)
    paths = []
    for i, u in enumerate(urls):
        dst = os.path.join(store.MEDIA_DIR, f"{cid}_travel_{i}.jpg")
        try:
            _download(u, dst)
            paths.append(dst)
        except Exception as e:
            log(f"[pexels] скачивание {i} ({u[:40]}…) упало: {e}")
    log(f"[pexels] «{query}»: скачано {len(paths)} фото")
    return paths


if __name__ == "__main__":
    q = sys.argv[1] if len(sys.argv) > 1 else "Santorini Greece"
    print(search(q, n=3))
