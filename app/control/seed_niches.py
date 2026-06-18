# seed_niches.py — записывает стартовые ниши в niches.json, если его ещё нет.
# Запуск (из app/): python -m control.seed_niches
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cfg
from control import store

SEED = [
    {"id": "recipes", "title": "Рецепты", "active": True,
     "prompt": ("12 КОНКРЕТНЫХ и разнообразных блюд/рецептов для коротких постов "
                "(конкретные блюда, а не категории: например «сырники с изюмом», "
                "а не «завтраки»). Разные кухни, типы (супы, горячее, выпечка, салаты, напитки).")},
    {"id": "psychology", "title": "Психология", "active": True,
     "prompt": ("12 КОНКРЕТНЫХ и разнообразных тем коротких постов про психологию, "
                "отношения и самочувствие (например «как ставить границы с близкими»). "
                "БЕЗ медицинских диагнозов и без советов по лечению."),
     "constraints": "без медицинских диагнозов и советов по лечению"},
    {"id": "travel", "title": "Путешествия", "active": True,
     "prompt": ("12 КОНКРЕТНЫХ знаменитых или живописных мест мира для коротких постов "
                "(конкретные места, а не страны/категории: например «Озеро Брайес, Италия», "
                "а не «горы»). Перемешай типы: пляжи, горы, древние города, природные чудеса, "
                "мегаполисы, водопады, острова — чтобы лента была разнообразной.")},
]


def main():
    if cfg.load_niches() is not None:
        print("niches.json уже есть — пропускаю")
    else:
        store.save_niches(SEED)
        print("записал niches.json:", cfg.niches_path())
    n = store.import_channels_from_config()
    print("импортировал каналов из config.json:", n)


if __name__ == "__main__":
    main()
