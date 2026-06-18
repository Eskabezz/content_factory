# reports.py — лёгкие ОФЛАЙН-сводки для контрол-бота (/digest, /status).
# Без сети: всё берётся из локальной БД + файловой системы. Время — UTC (как и весь учёт).
import os, shutil, time

import cfg
from photo import store, budget, credit_meter


def _channels(c=None):
    return ((c or cfg.load()).get("photo") or {}).get("channels") or []


def _channel_rows(c=None):
    """По каждому каналу: выложено сегодня / норма / в очереди (pending)."""
    rows = []
    for ch in _channels(c):
        name = ch.get("name")
        if not name:
            continue
        rows.append({
            "name": name,
            "niche": ch.get("niche"),
            "posted_today": store.count_status_today("posted", name),
            "norm": int(ch.get("posts_per_day", 5)),
            "pending": store.count_by_status("pending", name),
        })
    return rows


# ---------- /digest: что ушло / упало / ждёт ----------
def digest(c=None):
    c = c or cfg.load()
    return {
        "date": time.strftime("%Y-%m-%d", time.gmtime()),   # UTC
        "channels": _channel_rows(c),
        "pending_total": store.count_by_status("pending"),
        "failed_today": store.count_status_today("failed"),
        "rejected_today": store.count_status_today("rejected"),
    }


def digest_text(c=None):
    d = digest(c)
    lines = [f"📊 Дайджест за {d['date']} (UTC):"]
    for ch in d["channels"]:
        lines.append(f"• {ch['name']}: ушло {ch['posted_today']}/{ch['norm']}, ждёт {ch['pending']}")
    lines.append(f"Всего в очереди: {d['pending_total']} | "
                 f"упало сегодня: {d['failed_today']} | отклонено: {d['rejected_today']}")
    return "\n".join(lines)


# ---------- /status: прод-дашборд ----------
def _db_size_mb():
    total = 0
    for suffix in ("", "-wal", "-shm"):
        try:
            total += os.path.getsize(store.DB_PATH + suffix)   # -wal/-shm может исчезнуть (checkpoint)
        except OSError:
            pass
    return round(total / (1024 * 1024), 2)


def _disk_free_gb():
    try:
        return round(shutil.disk_usage(store.DATA_DIR).free / (1024 ** 3), 1)
    except Exception:
        return None


def _loadavg():
    try:
        return round(os.getloadavg()[0], 2)   # только Linux/Mac; на Windows нет
    except (OSError, AttributeError):
        return None


def status(c=None):
    c = c or cfg.load()
    usd, imgs = budget.spent_today()
    return {
        "channels": _channel_rows(c),
        "pending_total": store.count_by_status("pending"),
        "failed_today": store.count_status_today("failed"),
        "rejected_today": store.count_status_today("rejected"),
        "enabled": budget.is_enabled(c),
        "spent_today_usd": round(usd, 2),   # совпадает с форматом вывода (.2f)
        "images_today": imgs,
        "daily_budget_usd": budget.daily_budget(c),
        "db_size_mb": _db_size_mb(),
        "disk_free_gb": _disk_free_gb(),
        "loadavg": _loadavg(),
        "credit": credit_meter.status(c),
    }


def status_text(c=None):
    st = status(c)
    lines = ["🖥 Статус прода (UTC):",
             f"завод включён: {st['enabled']}"]
    for ch in st["channels"]:
        lines.append(f"• {ch['name']}: сегодня {ch['posted_today']}/{ch['norm']}, ждёт {ch['pending']}")
    lines.append(f"очередь: {st['pending_total']} | упало: {st['failed_today']} | "
                 f"отклонено: {st['rejected_today']}")
    lines.append(f"картинки сегодня: {st['images_today']}, "
                 f"${st['spent_today_usd']:.2f}/${st['daily_budget_usd']:.2f}")
    cr = st["credit"]
    if cr["credit"] > 0:
        lines.append(f"кредит мозга: ${cr['used_cost']:.2f}/${cr['credit']:.2f} ({cr['pct']:.0f}%)")
    else:
        lines.append(f"мозг: {cr['used_calls']} вызовов/мес, ~${cr['used_cost']:.2f}")
    disk = f"{st['disk_free_gb']} ГБ" if st["disk_free_gb"] is not None else "?"
    load = f", load {st['loadavg']}" if st["loadavg"] is not None else ""
    lines.append(f"БД: {st['db_size_mb']} МБ | диск свободно: {disk}{load}")
    return "\n".join(lines)
