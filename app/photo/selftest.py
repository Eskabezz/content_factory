# selftest.py — оффлайн-проверка фото-завода (без сети, без секретов).
# Проверяет: SQLite-хранилище, идемпотентность постинга, дедуп тем, бюджет-киллсвитч,
# рендер карточек на плейсхолдер-фоне, импортируемость всех модулей.
#   python "<...>\app\photo\selftest.py"
import os, sys, tempfile, traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cfg
from photo import store, budget

results = []


def check(name, cond, extra=""):
    results.append((name, bool(cond), extra))
    print(f"  {'OK ' if cond else 'FAIL'}  {name}  {extra}")


def main():
    print("== selftest фото-завода ==")
    store.init_db()
    print("БД:", store.DB_PATH)

    # --- store: посты ---
    cid = "selftest_" + str(os.getpid())
    store.add_post(cid, channel="t", niche="psychology", locale="ru",
                   topic="тест", title="t", text="caption", image_path="x.png")
    p = store.get_post(cid)
    check("add/get_post", p and p["status"] == "pending")

    # --- store: идемпотентность ---
    store.record_target(cid, "tg", "111", "http://link")
    store.record_target(cid, "tg", "222", "http://other")  # повтор должен ИГНОРИТЬСЯ
    tg = [t for t in store.targets_of(cid) if t["platform"] == "tg"]
    check("идемпотентность (повтор не дублирует)", len(tg) == 1 and tg[0]["post_id"] == "111")
    check("статус→posted после record_target", store.get_post(cid)["status"] == "posted")
    check("already_posted", store.already_posted(cid, "tg") and not store.already_posted(cid, "vk"))

    # --- store: дедуп тем ---
    store.add_topic("psychology", "ru", "norm_xyz", "Тема XYZ")
    check("topic_seen после add_topic", store.topic_seen("psychology", "ru", "norm_xyz"))
    check("topic_seen для новой = False", not store.topic_seen("psychology", "ru", "norm_new_qqq"))

    # --- store: траты ---
    day = budget.today()
    before, _ = store.spend_on(day)
    store.add_spend(day, 0.025, 1)
    after, _ = store.spend_on(day)
    check("add_spend накапливает", round(after - before, 4) == 0.025)

    # --- Дедуп-страж ---
    try:
        from photo import dedup
        h1 = dedup.dhash  # есть функция
        check("dedup.hamming", dedup.hamming(0b1011, 0b1001) == 1)
        sig = dedup.text_signature("как ставить личные границы с близкими")
        check("dedup.text_signature → list", isinstance(sig, list) and len(sig) > 0)
        # запоминание + поиск почти-дубля по тексту (в т.ч. беззнаковый phash со старшим битом)
        store.add_content_sig("st_dedup", "st_chan", "psychology", (1 << 64) - 1, sig)
        rows = store.recent_content_sigs(channel="st_chan")
        check("content_sig phash беззнаковый round-trip", rows and rows[0]["phash"] == (1 << 64) - 1)
        sig2 = dedup.text_signature("как ставить личные границы с близкими людьми всегда")
        dup = dedup.find_duplicate("st_chan", "psychology", None, sig2,
                                   c={"photo": {"dedup": {"text_jaccard_min": 0.4}}})
        check("dedup.find_duplicate ловит текст-дубль", dup and dup["dup_of"] == "st_dedup")
    except Exception as e:
        check("dedup", False, repr(e)); traceback.print_exc()

    # --- Credit Meter ---
    try:
        from photo import credit_meter as cm
        m = cm.month_key()
        c0 = cm.month_usage(m)[0]
        cm.record("selftest", "sonnet", 10, 5, 0.01)
        check("credit_meter.record/month_usage", cm.month_usage(m)[0] == c0 + 1)
        est = cm.estimate_batch(3)
        check("credit_meter.estimate_batch структура",
              set(est) >= {"calls", "cost_usd"} and est["calls"] >= 0 and est["cost_usd"] >= 0)
        ok_b, _info = cm.can_run_batch(5, c={"claude_monthly_credit_usd": 0})
        check("credit_meter без кредита не блокирует", ok_b is True)
    except Exception as e:
        check("credit_meter", False, repr(e)); traceback.print_exc()

    # --- budget: киллсвитч ---
    en = budget.is_enabled()
    ok, reason = budget.can_spend("flux-dev")
    check("киллсвитч по умолчанию ВЫКЛ (enabled=false → can_spend False)",
          (en is False) and (ok is False), reason)
    check("price_per_image flux-dev", budget.price_per_image("flux-dev") == 0.025)

    # --- render: карточки на плейсхолдере (без Flux) ---
    try:
        from photo.render import quote_card, recipe_post
        tmp = tempfile.gettempdir()
        q = quote_card.render("Спокойствие — это тихая сила.", os.path.join(tmp, "st_quote.png"),
                              bg_path=None, brand="@demo", ai_label=True)
        r = recipe_post.render("Борщ как у бабушки", os.path.join(tmp, "st_recipe.png"),
                               bg_path=None, brand="@demo", ai_label=True)
        check("quote_card.render → файл", os.path.exists(q) and os.path.getsize(q) > 5000, q)
        check("recipe_post.render → файл", os.path.exists(r) and os.path.getsize(r) > 5000, r)
        # QA на свеженарисованной карточке (технический должен пройти)
        from photo import qa
        ok_q, issues = qa.check_technical(q)
        check("qa.check_technical на карточке", ok_q, str(issues))
    except Exception as e:
        check("render/qa", False, repr(e))
        traceback.print_exc()

    # --- импортируемость всей сборки ---
    try:
        from photo import flow, generator, textgen, topics, imagegen, dedup, credit_meter  # noqa
        from photo.publishers import PUBLISHERS
        import photo.bot_photo  # noqa
        check("импорт всех модулей", set(PUBLISHERS) == {"tg", "vk"})
    except Exception as e:
        check("импорт всех модулей", False, repr(e))
        traceback.print_exc()

    # --- очистка тестовых строк ---
    try:
        with store.connect() as c:
            c.execute("DELETE FROM posts WHERE content_id=?", (cid,))
            c.execute("DELETE FROM post_targets WHERE content_id=?", (cid,))
            c.execute("DELETE FROM topics WHERE norm='norm_xyz'", )
            c.execute("DELETE FROM content_sigs WHERE content_id='st_dedup'")
            c.execute("DELETE FROM ai_calls WHERE tag='selftest'")
    except Exception:
        pass

    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\nИтог: {passed}/{len(results)} проверок прошло.")
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
