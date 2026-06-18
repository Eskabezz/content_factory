# cfg.py — единый конфиг завода.
# Секреты (токены VK/TG, OAuth-токен Claude) лежат ВНЕ OneDrive:
#   %LOCALAPPDATA%\zavod\config.json
# Не-секреты (model, watermark, cta, флаги фич) — в config.json рядом с кодом.
# load() сливает оба словаря: локальный (секретный) перекрывает репозиторный.
import os, json, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_CONFIG = os.path.join(HERE, "config.json")


def _is_win():
    return os.name == "nt"


def config_dir():
    """Каталог СЕКРЕТОВ. Windows: %LOCALAPPDATA%\\zavod. Linux: $XDG_CONFIG_HOME/zavod (~/.config/zavod)."""
    if _is_win():
        base = os.environ.get("LOCALAPPDATA") or os.path.join(
            os.environ.get("USERPROFILE", os.path.expanduser("~")), "AppData", "Local")
        return os.path.join(base, "zavod")
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "zavod")


def data_dir():
    """Каталог ДАННЫХ (БД+медиа). Windows: как config_dir (единый %LOCALAPPDATA%\\zavod).
    Linux: $XDG_DATA_HOME/zavod (~/.local/share/zavod)."""
    if _is_win():
        return config_dir()
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "zavod")


def local_dir():
    """Обратная совместимость: store.py зовёт local_dir() ради каталога ДАННЫХ."""
    return data_dir()


LOCAL_CONFIG = os.path.join(config_dir(), "config.json")


def _read(path):
    if path and os.path.exists(path):
        try:
            return json.load(open(path, encoding="utf-8-sig"))
        except Exception:
            pass
    return {}


def _merge(base, over):
    """Рекурсивное слияние over (локальный) в base (репо).
    ВАЖНО: вложенные словари сливаются ПО КЛЮЧАМ, а не заменяются целиком — иначе локальный
    override одного под-ключа (напр. photo.psychology_bg) затирал бы весь под-словарь photo из
    репо (enabled/channels/budget…) и ломал завод. Пустые ("" / None) локальные значения не
    затирают непустые из репо (плейсхолдеры остаются, реальные секреты заходят)."""
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        elif v not in ("", None):
            out[k] = v
        elif k not in out:
            out[k] = v
    return out


def load():
    """Слитый конфиг: базовый (репо, не-секреты) + локальный (вне OneDrive, секреты).
    Локальный перекрывает репозиторный; вложенные словари сливаются глубоко (см. _merge)."""
    return _merge(_read(REPO_CONFIG), _read(LOCAL_CONFIG))


def get(key, default=None):
    return load().get(key, default)


def oauth_token():
    """Долгоживущий токен подписки Claude Code для мозга (brain.py).
    Берётся из локального конфига (claude_oauth_token) или окружения."""
    return (load().get("claude_oauth_token")
            or os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") or "")


def channels_path():
    """Путь к channels.json в каталоге данных (на VPS вне OneDrive)."""
    return os.path.join(data_dir(), "channels.json")


def niches_path():
    """Путь к niches.json в каталоге данных."""
    return os.path.join(data_dir(), "niches.json")


def load_channels():
    """Список каналов из channels.json. None — если файла нет или он битый
    (сигнал звену завода использовать фолбэк на config.json)."""
    path = channels_path()
    if not os.path.exists(path):
        return None
    try:
        data = json.load(open(path, encoding="utf-8-sig"))
        return data if isinstance(data, list) else None
    except Exception:
        return None


def load_niches():
    """Список ниш из niches.json. None — если файла нет или он битый."""
    path = niches_path()
    if not os.path.exists(path):
        return None
    try:
        data = json.load(open(path, encoding="utf-8-sig"))
        return data if isinstance(data, list) else None
    except Exception:
        return None


def set_local(**kv):
    """Записать ключи в локальный (секретный) config.json (вне OneDrive), слив с существующим.
    Для персиста обновлённых токенов (напр. pinterest_token после рефреша). Атомарно."""
    path = LOCAL_CONFIG
    cur = _read(path)
    cur.update(kv)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = json.dumps(cur, ensure_ascii=False, indent=2)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return cur
