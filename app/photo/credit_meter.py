# credit_meter.py — учёт расхода «мозга» (Agent SDK / Claude Code) и мягкий стоп.
# Каждый вызов мозга пишется строкой в store.ai_calls (модель, токены, оценка $).
# Перед батчем умеем оценить расход из истории (вызовов/пост × N) и сравнить с
# месячным кредитом из конфига (claude_monthly_credit_usd). При превышении порога —
# мягкий стоп (caller сам решает, что делать; генерацию не ломаем).
import time

import cfg
from photo import store

# Дефолтная прикидка, пока нет истории: тема (1-2) + текст (1) ≈ 3 вызова/пост.
DEFAULT_CALLS_PER_POST = 3
DEFAULT_COST_PER_POST = 0.0   # без истории цену не выдумываем (подписка → $0 по факту)
DEFAULT_SOFT_STOP = 0.9       # тормозим при 90% кредита — запас 10% на погрешность оценки

# Знаменатель для «вызовов/пост»: только УСПЕШНЫЕ генерации (стоимость неудачных
# попыток так размазывается на полезные посты → оценка консервативнее).
SUCCESS_STATUSES = ("posted", "pending", "approved")


def month_key(ts=None):
    """YYYY-MM в UTC (учёт ведётся по UTC боевого сервера, не по локальному времени админа)."""
    return time.strftime("%Y-%m", time.gmtime(ts) if ts else time.gmtime())


def _credit(c=None):
    c = c or cfg.load()
    return float(c.get("claude_monthly_credit_usd") or 0.0)


def _soft_stop(c=None):
    c = c or cfg.load()
    v = c.get("claude_credit_soft_stop")
    return float(v) if v not in (None, "") else DEFAULT_SOFT_STOP   # доля кредита


# ---------- запись расхода ----------
def record(tag=None, model=None, input_tokens=0, output_tokens=0, cost_usd=0.0):
    """Зафиксировать один вызов мозга. НИКОГДА не кидает — учёт не должен ронять генерацию."""
    try:
        store.record_ai_call(month_key(), tag=tag, model=model,
                             input_tokens=int(input_tokens or 0),
                             output_tokens=int(output_tokens or 0),
                             cost_usd=float(cost_usd or 0.0))
    except Exception:
        pass


def month_usage(month=None):
    """(calls, input_tokens, output_tokens, cost_usd) за месяц (по умолчанию текущий)."""
    return store.ai_usage_month(month or month_key())


# ---------- оценка батча ----------
def per_post(c=None):
    """(calls_per_post, cost_per_post) из истории текущего месяца; дефолты, если истории нет.
    Знаменатель — успешные генерации (см. SUCCESS_STATUSES)."""
    month = month_key()
    calls, _, _, cost = month_usage(month)
    posts = store.count_posts_month(month, statuses=SUCCESS_STATUSES)
    if posts > 0 and calls > 0:
        return calls / posts, cost / posts
    return DEFAULT_CALLS_PER_POST, DEFAULT_COST_PER_POST


def estimate_batch(n_posts, c=None):
    """Прогноз расхода на батч из n_posts постов: {calls, cost_usd}."""
    cpp, cost_pp = per_post(c)
    return {"calls": round(cpp * n_posts), "cost_usd": round(cost_pp * n_posts, 4),
            "calls_per_post": round(cpp, 2), "cost_per_post": round(cost_pp, 4)}


# ---------- статус и мягкий стоп ----------
def status(c=None):
    """Срез по текущему месяцу: использовано/кредит/процент."""
    c = c or cfg.load()
    calls, inp, outp, cost = month_usage()
    credit = _credit(c)
    pct = (cost / credit * 100.0) if credit > 0 else 0.0
    return {"month": month_key(), "used_calls": calls, "used_cost": round(cost, 4),
            "input_tokens": inp, "output_tokens": outp,
            "credit": credit, "pct": round(pct, 1),
            "remaining": round(credit - cost, 4) if credit > 0 else None}


def can_run_batch(n_posts, c=None):
    """(ok, info). Мягкий стоп: если прогноз месячного расхода превысит кредит×порог.
    Без кредита (=0) — всегда ok (учёт без лимита)."""
    c = c or cfg.load()
    credit = _credit(c)
    est = estimate_batch(n_posts, c)
    _, _, _, used = month_usage()
    projected = used + est["cost_usd"]
    info = {"used_cost": round(used, 4), "estimate": est,
            "projected_cost": round(projected, 4), "credit": credit,
            "soft_stop": _soft_stop(c)}
    if credit <= 0:
        return True, info
    return (projected <= credit * _soft_stop(c)), info
