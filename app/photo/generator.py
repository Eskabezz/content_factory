# generator.py — точка входа генератора (запускается по расписанию).
# Windows: Task Scheduler → запускать раз в N часов. Linux/VPS: cron/systemd timer.
# Генерит пачку постов в очередь (status=pending) и выходит. Постит — отдельный бот.
#
# Запуск:
#   set PYTHONPATH=<...>\app && python -m photo.generator
#   или: python "<...>\app\photo\generator.py"
import os, sys

# app/ в путь, чтобы работали `import cfg` и `from photo import ...`
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cfg
from photo import store, budget, flow


def main():
    store.init_db()
    c = cfg.load()
    if not budget.is_enabled(c):
        print("Фото-завод выключен: поставь photo.enabled=true в config.json, когда будешь готов.")
        print("Текущие настройки photo:", c.get("photo", {}))
        return
    usd, imgs = budget.spent_today()
    print(f"[generator] старт. Сегодня потрачено ${usd:.3f} / лимит ${budget.daily_budget(c):.2f}")
    made = flow.generate_batch(c)
    print(f"[generator] готово. Создано постов: {len(made)} → {made}")
    print("[generator] модерация — в боте (bot_photo.py): команда /pending.")


if __name__ == "__main__":
    main()
