# Публикация пина в Pinterest (API v5). Картинка уходит как base64 файла — хостинг не нужен.
# Нужны (в локальном config): pinterest_token (+ refresh_token/app_id/app_secret для авто-рефреша),
# pinterest_board_id (дефолтная доска). Возвращает {post_id, link}; при ошибке бросает RuntimeError.
import base64
import requests
import cfg

API = "https://api.pinterest.com/v5"


def _access_token(cfg_=None, force=False):
    """Access-токен Pinterest. При force (или отсутствии) — рефреш по refresh_token и персист."""
    cfg_ = cfg_ or cfg
    tok = cfg_.get("pinterest_token")
    if tok and not force:
        return tok
    rt = cfg_.get("pinterest_refresh_token")
    aid = cfg_.get("pinterest_app_id")
    sec = cfg_.get("pinterest_app_secret")
    if not (rt and aid and sec):
        if tok:
            return tok
        raise RuntimeError("Pinterest: нет pinterest_token и нечем рефрешить "
                           "(нужны pinterest_refresh_token/app_id/app_secret).")
    basic = base64.b64encode(f"{aid}:{sec}".encode()).decode()
    r = requests.post(f"{API}/oauth/token",
                      headers={"Authorization": f"Basic {basic}",
                               "Content-Type": "application/x-www-form-urlencoded"},
                      data={"grant_type": "refresh_token", "refresh_token": rt}, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"Pinterest refresh не вышел: {r.status_code} {r.text[:200]}")
    new = (r.json() or {}).get("access_token")
    if not new:
        raise RuntimeError(f"Pinterest refresh без access_token: {r.text[:200]}")
    cfg.set_local(pinterest_token=new)
    return new


def _create_pin(token, body, cfg_):
    """POST v5/pins. На 401 — один авто-рефреш токена и повтор. Возвращает JSON ответа."""
    def _do(t):
        return requests.post(f"{API}/pins",
                             headers={"Authorization": f"Bearer {t}",
                                      "Content-Type": "application/json"},
                             json=body, timeout=120)
    r = _do(token)
    if r.status_code == 401:
        token = _access_token(cfg_, force=True)
        r = _do(token)
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Pinterest pin не создан: {r.status_code} {r.text[:300]}")
    return r.json()


def publish_photo(image_path, caption, board_id=None, cfg_=None, draft=False,
                  token=None, title=None, link=None):
    """Создаёт пин из фото (base64). board_id — доска (канал или cfg pinterest_board_id).
    Возвращает {post_id, link}. draft=True — не публикует."""
    cfg_ = cfg_ or cfg
    board = board_id or cfg_.get("pinterest_board_id")
    if not board:
        raise RuntimeError("Pinterest: не задан board_id (pinterest_board_id у канала или в cfg).")
    if draft:
        return {"post_id": None, "link": "(черновик: пин не опубликован)"}
    tok = token or _access_token(cfg_)
    with open(image_path, "rb") as f:
        data_b64 = base64.b64encode(f.read()).decode()
    body = {
        "board_id": str(board),
        "description": (caption or "")[:800],
        "media_source": {"source_type": "image_base64",
                         "content_type": "image/jpeg", "data": data_b64},
    }
    if title:
        body["title"] = title[:100]
    if link:
        body["link"] = link
    res = _create_pin(tok, body, cfg_)
    pin_id = res.get("id")
    return {"post_id": pin_id, "link": f"https://www.pinterest.com/pin/{pin_id}/"}


def publish_album(image_paths, caption, **kw):
    """Pinterest = одна картинка на пин: пиним ПЕРВОЕ фото поста."""
    if not image_paths:
        raise RuntimeError("Pinterest: пустой список фото.")
    return publish_photo(image_paths[0], caption, **kw)
