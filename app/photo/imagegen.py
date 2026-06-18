# imagegen.py — обёртка генерации картинок через Flux API (по умолчанию fal.ai).
# Поток: проверить бюджет → сгенерировать у провайдера → скачать файл → списать траты.
# Провайдер изолирован в _gen_fal(), чтобы легко сменить на другой бэкенд.
import os, time, base64

import requests

import cfg
from photo import budget, store

# Маппинг модель → endpoint fal.ai. Ключи — в нижнем регистре.
FAL_ENDPOINTS = {
    "flux-dev": "https://fal.run/fal-ai/flux/dev",
    "flux-schnell": "https://fal.run/fal-ai/flux/schnell",
    "flux-pro": "https://fal.run/fal-ai/flux-pro/v1.1",
    "flux-1.1-pro": "https://fal.run/fal-ai/flux-pro/v1.1",
    # Kontext — редактирование/перенос персонажа по референсу (для маскота деда Петра)
    "flux-pro/kontext": "https://fal.run/fal-ai/flux-pro/kontext",
    "flux-kontext": "https://fal.run/fal-ai/flux-pro/kontext",
}

DEFAULT_MODEL = "flux-dev"
DEFAULT_SIZE = "square_hd"
DEFAULT_PROVIDER = "fal"

GEN_TIMEOUT = 180      # таймаут запроса генерации, с
DL_TIMEOUT = 120       # таймаут скачивания картинки, с
MAX_TRIES = 3          # сколько раз пытаться при сетевых/5xx ошибках


def _photo_cfg(c=None):
    c = c or cfg.load()
    return c.get("photo") or {}


def _call_fal(url, body, api_key, log=print):
    """POST к fal.ai с ретраями. Возвращает URL готовой картинки (images[0].url).
    Ретраи только на сетевых/5xx; на 401/402/403 (ключ/баланс) — сразу ошибка."""
    headers = {"Authorization": f"Key {api_key}", "Content-Type": "application/json"}
    last_err = None
    for attempt in range(1, MAX_TRIES + 1):
        try:
            r = requests.post(url, json=body, headers=headers, timeout=GEN_TIMEOUT)
            if r.status_code in (401, 402, 403):
                raise RuntimeError(
                    f"fal отклонил запрос ({r.status_code}): проверь flux_api_key/баланс. {r.text[:200]}")
            if r.status_code >= 500:
                raise requests.RequestException(f"fal {r.status_code}: {r.text[:200]}")
            r.raise_for_status()
            data = r.json()
            images = (data or {}).get("images") or []
            if not images or not images[0].get("url"):
                raise RuntimeError(f"fal: в ответе нет images[0].url — {str(data)[:200]}")
            return images[0]["url"]
        except RuntimeError:
            raise
        except (requests.RequestException, ValueError) as e:
            last_err = e
            if attempt < MAX_TRIES:
                delay = 2 ** attempt
                log(f"[imagegen] попытка {attempt} не удалась: {e}; повтор через {delay}с")
                time.sleep(delay)
            else:
                break
    raise RuntimeError(f"fal: генерация не удалась после {MAX_TRIES} попыток: {last_err}")


def _gen_fal(prompt, size, model, api_key, log=print):
    """Обычная text-to-image генерация у fal.ai."""
    url = FAL_ENDPOINTS.get((model or "").lower())
    if not url:
        raise RuntimeError(f"неизвестная модель для fal: {model}")
    body = {"prompt": prompt, "image_size": size, "num_images": 1, "enable_safety_checker": True}
    return _call_fal(url, body, api_key, log=log)


def _data_uri(path):
    """Локальный файл → data-URI для передачи как image_url в fal."""
    ext = os.path.splitext(path)[1].lower()
    mt = "image/png" if ext == ".png" else "image/jpeg"
    with open(path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    return f"data:{mt};base64,{b64}"


def _download(url, out_path, log=print):
    """Скачать картинку по URL в out_path (бинарно), с ретраями."""
    last_err = None
    for attempt in range(1, MAX_TRIES + 1):
        try:
            r = requests.get(url, timeout=DL_TIMEOUT)
            r.raise_for_status()
            with open(out_path, "wb") as f:
                f.write(r.content)
            return out_path
        except (requests.RequestException, OSError) as e:
            last_err = e
            if attempt < MAX_TRIES:
                delay = 2 ** attempt
                log(f"[imagegen] скачивание, попытка {attempt}: {e}; повтор через {delay}с")
                time.sleep(delay)
            else:
                break
    raise RuntimeError(f"не удалось скачать картинку после {MAX_TRIES} попыток: {last_err}")


def generate(prompt, out_path, model=None, size=None, log=print):
    """Сгенерировать одну картинку по prompt и сохранить в out_path. Возвращает out_path.
    Бюджет проверяется ДО генерации, траты списываются ПОСЛЕ успеха."""
    c = cfg.load()
    pc = _photo_cfg(c)
    model = model or pc.get("flux_model") or DEFAULT_MODEL
    size = size or pc.get("image_size") or DEFAULT_SIZE
    provider = (pc.get("flux_provider") or DEFAULT_PROVIDER).lower()

    # 1) киллсвитч и дневной лимит
    ok, reason = budget.can_spend(model)
    if not ok:
        raise RuntimeError(reason)

    # 2) ключ
    api_key = c.get("flux_api_key") or ""
    if not api_key:
        raise RuntimeError("нет flux_api_key в конфиге — генерация невозможна")

    # 3) генерация у провайдера
    if provider == "fal":
        img_url = _gen_fal(prompt, size, model, api_key, log=log)
    else:
        raise RuntimeError(f"неизвестный провайдер flux_provider={provider}")

    # 4) скачивание
    out_dir = os.path.dirname(out_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    _download(img_url, out_path, log=log)

    # 5) списать траты и залогировать
    usd = budget.charge(model)
    log(f"[imagegen] готово: model={model} size={size} ~${usd:.3f} → {out_path}")
    return out_path


def generate_kontext(prompt, ref_path, out_path, model=None, log=print):
    """Kontext-генерация: тот же персонаж с референса (ref_path) в новой сцене по prompt.
    Используется для маскота (дед Пётр + блюдо). Возвращает out_path."""
    c = cfg.load()
    pc = _photo_cfg(c)
    model = model or pc.get("kontext_model") or "flux-pro/kontext"
    provider = (pc.get("flux_provider") or DEFAULT_PROVIDER).lower()
    if provider != "fal":
        raise RuntimeError(f"kontext поддержан только для fal, а flux_provider={provider}")

    ok, reason = budget.can_spend(model)
    if not ok:
        raise RuntimeError(reason)
    api_key = c.get("flux_api_key") or ""
    if not api_key:
        raise RuntimeError("нет flux_api_key в конфиге — генерация невозможна")
    if not ref_path or not os.path.exists(ref_path):
        raise RuntimeError(f"нет файла-референса для kontext: {ref_path}")

    url = FAL_ENDPOINTS.get((model or "").lower())
    if not url:
        raise RuntimeError(f"неизвестная kontext-модель для fal: {model}")
    body = {"prompt": prompt, "image_url": _data_uri(ref_path), "num_images": 1}
    img_url = _call_fal(url, body, api_key, log=log)

    out_dir = os.path.dirname(out_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    _download(img_url, out_path, log=log)
    usd = budget.charge(model)
    log(f"[imagegen] kontext готово: model={model} ~${usd:.3f} → {out_path}")
    return out_path


if __name__ == "__main__":
    # Без сети: показать разрешённые модели и текущие настройки из cfg.
    pc = _photo_cfg()
    print("Провайдеры: fal")
    print("Разрешённые модели (fal):", ", ".join(FAL_ENDPOINTS.keys()))
    print("Текущие настройки:")
    print("  flux_provider:", pc.get("flux_provider") or DEFAULT_PROVIDER)
    print("  flux_model:   ", pc.get("flux_model") or DEFAULT_MODEL)
    print("  image_size:   ", pc.get("image_size") or DEFAULT_SIZE)
    print("  flux_api_key: ", "задан" if cfg.get("flux_api_key") else "НЕ задан")
