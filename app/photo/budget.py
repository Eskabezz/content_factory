# budget.py — контроль трат на генерацию картинок (Flux) + киллсвитч.
# Защита от «баг в цикле = счёт за ночь»: дневной лимит в $ и максимум картинок за прогон.
# Траты пишутся в SQLite (store.spend) по дням (UTC).
import time

import cfg
from photo import store

# Прикидочные цены за 1 картинку (1 МП), $. Уточняй под своего провайдера.
PRICES_USD = {
    "flux-dev": 0.025,
    "flux-schnell": 0.003,
    "flux-pro": 0.04,
    "flux-1.1-pro": 0.04,
    "flux-pro/kontext": 0.04,
    "flux-kontext": 0.04,
}

DEFAULT_DAILY_BUDGET = 1.0     # $/сутки по умолчанию
DEFAULT_MAX_PER_RUN = 30       # максимум картинок за один запуск генератора


def _photo_cfg(c=None):
    c = c or cfg.load()
    return c.get("photo") or {}


def today():
    return time.strftime("%Y-%m-%d", time.gmtime())


def price_per_image(model="flux-dev"):
    return PRICES_USD.get((model or "").lower(), 0.025)


def daily_budget(c=None):
    return float(_photo_cfg(c).get("daily_budget_usd", DEFAULT_DAILY_BUDGET))


def max_per_run(c=None):
    return int(_photo_cfg(c).get("max_images_per_run", DEFAULT_MAX_PER_RUN))


def is_enabled(c=None):
    """Главный рубильник фото-завода. По умолчанию ВЫКЛ — включаешь явно в конфиге."""
    return bool(_photo_cfg(c).get("enabled", False))


def spent_today():
    usd, images = store.spend_on(today())
    return usd, images


def can_spend(model="flux-dev", c=None):
    """(ok, reason). Проверяет рубильник и дневной лимит ПЕРЕД генерацией картинки."""
    c = c or cfg.load()
    if not is_enabled(c):
        return False, "фото-завод выключен (config photo.enabled=false)"
    cap = daily_budget(c)
    usd, _ = spent_today()
    nxt = usd + price_per_image(model)
    if nxt > cap:
        return False, f"дневной бюджет исчерпан: потрачено ${usd:.3f}, лимит ${cap:.2f}"
    return True, "ok"


def charge(model="flux-dev", images=1, c=None):
    """Записать траты после успешной генерации."""
    usd = price_per_image(model) * images
    store.add_spend(today(), usd, images)
    return usd


if __name__ == "__main__":
    store.init_db()
    print("enabled:", is_enabled(), "| daily $:", daily_budget(),
          "| spent today:", spent_today(), "| can_spend:", can_spend())
