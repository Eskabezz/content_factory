# store.py — запись и валидация channels.json / niches.json (пишет только веб-пульт).
# Чтение — через cfg.load_channels()/load_niches(). Атомарная запись через temp+replace.
import os, json, tempfile
import cfg

# Дефолты канала (плоская схема, совместимая с flow/паблишерами).
_CH_DEFAULTS = {
    "enabled": True, "locale": "ru", "mode": "auto",
    "posts_per_run": 2, "posts_per_day": 5,
    "target_tg": "", "vk_group_id": "", "vk_token": "", "brand": "",
    "platforms": [],
    "review_push": False,
    "pinterest_board_id": "",
    "pinterest_token": "",
}
_CH_KEYS = set(_CH_DEFAULTS) | {"name", "niche"}


def _infer_platforms(ch, out):
    """Площадки публикации. Явный список — уважаем; иначе выводим из заполненных
    целей: tg при target_tg, vk при vk_group_id, pinterest при pinterest_board_id."""
    pf = ch.get("platforms")
    if isinstance(pf, list) and pf:
        return [p for p in pf if p in ("tg", "vk", "pinterest")]
    inferred = []
    if (out.get("target_tg") or "").strip():
        inferred.append("tg")
    if str(out.get("vk_group_id") or "").strip():
        inferred.append("vk")
    if str(out.get("pinterest_board_id") or "").strip():
        inferred.append("pinterest")
    return inferred


def _atomic_write_json(path, data):
    """Пишем JSON в temp в той же папке, затем os.replace — без частичных файлов.
    Сериализуем ДО создания temp, чтобы ошибка не оставила пустышку."""
    text = json.dumps(data, ensure_ascii=False, indent=2)  # бросит TypeError до файла
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def validate_channel(ch):
    """Проверяет обязательные поля и проставляет дефолты. Возвращает нормализованный dict.
    Бросает ValueError при отсутствии name/niche."""
    name = (ch.get("name") or "").strip()
    niche = (ch.get("niche") or "").strip()
    if not name:
        raise ValueError("у канала обязателен name")
    if not niche:
        raise ValueError("у канала обязательна niche")
    out = dict(_CH_DEFAULTS)
    out.update({k: v for k, v in ch.items() if k in _CH_KEYS})
    out["name"] = name
    out["niche"] = niche
    out["platforms"] = _infer_platforms(ch, out)
    return out


def validate_niche(n):
    """Проверяет id+prompt ниши, проставляет дефолты. Бросает ValueError."""
    nid = (n.get("id") or "").strip()
    prompt = (n.get("prompt") or "").strip()
    if not nid:
        raise ValueError("у ниши обязателен id")
    if not prompt:
        raise ValueError("у ниши обязателен prompt")
    return {
        "id": nid, "title": (n.get("title") or nid).strip(),
        "prompt": prompt, "constraints": (n.get("constraints") or "").strip(),
        "image_style": (n.get("image_style") or "").strip(),
        "active": bool(n.get("active", True)),
    }


def save_channels(channels):
    _atomic_write_json(cfg.channels_path(), [validate_channel(c) for c in channels])


def save_niches(niches):
    _atomic_write_json(cfg.niches_path(), [validate_niche(n) for n in niches])


def upsert_channel(ch):
    """Добавить или заменить канал по name."""
    ch = validate_channel(ch)
    chans = cfg.load_channels() or []
    chans = [c for c in chans if c.get("name") != ch["name"]]
    chans.append(ch)
    save_channels(chans)
    return ch


def delete_channel(name):
    chans = cfg.load_channels() or []
    save_channels([c for c in chans if c.get("name") != name])


def upsert_niche(n):
    n = validate_niche(n)
    niches = cfg.load_niches() or []
    niches = [x for x in niches if x.get("id") != n["id"]]
    niches.append(n)
    save_niches(niches)
    return n


def import_channels_from_config(c=None):
    """Разовый импорт каналов из config.json (photo.channels) в channels.json.
    Возвращает число импортированных. Не перезаписывает, если channels.json уже есть."""
    if cfg.load_channels() is not None:
        return 0
    c = c or cfg.load()
    chans = ((c.get("photo") or {}).get("channels")) or []
    if not chans:
        return 0
    save_channels(chans)
    return len(chans)
