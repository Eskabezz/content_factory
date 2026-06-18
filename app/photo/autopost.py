# autopost.py — один «срез» автопостинга (для планировщика Windows / cron).
# За запуск: по каждому auto-каналу, если за сегодня выложено меньше нормы (posts_per_day),
# генерит пост (с QA-ретраями) и публикует вживую в TG+VK. Затем обновляет статистику.
# Дневной лимит/киллсвитч — в budget. Анти-спам интервал обеспечивает РАСПИСАНИЕ (раз в ~2.5ч).
#
#   python "<...>\app\photo\autopost.py"        — боевой прогон (постит вживую)
#   python "<...>\app\photo\autopost.py" dry     — черновик (VK без поста, TG в личку админу)
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cfg
from photo import store, budget, flow, notify, stats, credit_meter

ATTEMPTS = 3   # попыток генерации, если QA не прошёл


def _make_ok_post(ch, c, log):
    """Генерит пост с ретраями, пока QA не ок. Возвращает content_id или None."""
    for i in range(ATTEMPTS):
        cid = flow.generate_one(ch, c, log=log)
        p = store.get_post(cid)
        if p and p["status"] == "pending":     # QA + дедуп пройдены
            return cid
        log(f"[autopost] QA/дедуп не прошёл ({ch['name']}), попытка {i + 1}/{ATTEMPTS}")
    return None


def _mode_of(ch):
    """Режим канала; по умолчанию 'auto' (новый канал без поля mode постится автоматически)."""
    return ch.get("mode") or "auto"


def run_once(per_channel=1, draft=False, log=print):
    c = cfg.load()
    if not budget.is_enabled(c):
        log("[autopost] выключено (photo.enabled=false)")
        return {"made": [], "errors": [], "skipped": "disabled"}

    # Credit Meter: мягкий стоп до батча (срабатывает только если задан месячный кредит)
    auto_chans = [ch for ch in flow.channels(c) if _mode_of(ch) == "auto"]
    review_chans = [ch for ch in flow.channels(c) if _mode_of(ch) == "review"]
    ok_credit, ci = credit_meter.can_run_batch(per_channel * (len(auto_chans) + len(review_chans)), c=c)
    if not ok_credit:
        msg = (f"🟡 Credit Meter: мягкий стоп. Прогноз ${ci['projected_cost']:.2f} "
               f"≥ кредит ${ci['credit']:.2f}×{ci['soft_stop']:.0%}. Автопостинг пропущен.")
        log("[autopost] " + msg)
        notify.notify(msg)
        return {"made": [], "errors": [], "skipped": "credit"}

    flux_model = c.get("photo", {}).get("flux_model", "flux-dev")
    # errors — КРИТИЧНЫЕ (живой автопостинг), review_errors — некритичные (черновики)
    made, errors, review_errors = [], [], []
    for ch in auto_chans:
        target = int(ch.get("posts_per_day", 5))
        for _ in range(per_channel):
            done = store.count_posted_today(ch["name"])   # свежий счёт из БД (без гонки)
            if done >= target:
                log(f"[autopost] {ch['name']}: норма дня выполнена ({done}/{target})")
                break
            ok, reason = budget.can_spend(flux_model, c)
            if not ok:
                errors.append((ch["name"], reason)); break
            try:
                cid = _make_ok_post(ch, c, log)
                if not cid:
                    errors.append((ch["name"], "QA не пройден после ретраев")); continue
                res = flow.publish_one(cid, draft=draft, c=c, log=log)
                bad = [f"{k}:{v.get('error')}" for k, v in res.items() if not v.get("ok")]
                if bad:
                    errors.append((ch["name"], "; ".join(bad)))
                made.append((ch["name"], cid, res))
            except Exception as e:
                errors.append((ch["name"], str(e)))
                log(f"[autopost] ошибка {ch['name']}: {e}")

    # review-каналы: генерим черновики В ОЧЕРЕДЬ (не публикуем) — админ модерирует в боте
    review_made = []
    for ch in review_chans:
        norm = int(ch.get("posts_per_day", 5))
        for _ in range(per_channel):
            pend = store.count_by_status("pending", ch["name"])   # свежий счёт из БД
            if pend >= norm:
                log(f"[autopost] {ch['name']}: очередь на ревью полна ({pend}/{norm})")
                break
            ok, reason = budget.can_spend(flux_model, c)
            if not ok:
                review_errors.append((ch["name"], reason)); break
            try:
                cid = _make_ok_post(ch, c, log)
                if not cid:
                    review_errors.append((ch["name"], "QA/дедуп не пройден после ретраев")); continue
                review_made.append((ch["name"], cid))
            except Exception as e:
                review_errors.append((ch["name"], str(e)))
                log(f"[autopost] ошибка ревью {ch['name']}: {e}")

    # статистика после постинга (не критично, если упадёт)
    try:
        stats.init(); stats.collect(c, log=log)
    except Exception as e:
        log(f"[autopost] stats.collect: {e}")

    # сводка/алерт
    usd, imgs = budget.spent_today()
    summary = (f"📦 Автопостинг: выложено {len(made)}, ошибок {len(errors)}. "
               f"Сегодня ${usd:.2f}, картинок {imgs}.")
    if errors:
        summary += "\n⚠️ ОШИБКИ ПОСТИНГА: " + " | ".join(f"{n}: {e}" for n, e in errors[:6])
    if review_made:
        summary += f"\n📝 На ревью: {len(review_made)} черновик(ов) — /pending в боте."
    if review_errors:
        summary += "\nℹ️ ревью: " + " | ".join(f"{n}: {e}" for n, e in review_errors[:4])
    log("[autopost] " + summary)
    if not draft:
        notify.notify(summary)
    return {"made": made, "errors": errors, "review": review_made, "review_errors": review_errors}


def main():
    store.init_db()
    draft = len(sys.argv) > 1 and sys.argv[1] == "dry"
    run_once(per_channel=1, draft=draft)


if __name__ == "__main__":
    main()
