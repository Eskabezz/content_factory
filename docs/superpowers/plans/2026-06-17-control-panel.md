# Пульт управления заводом — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Веб-пульт на VPS, где владелец заводит каналы и ниши/темы (вставил API + нишу → завод сам подхватывает), без правки кода и рестартов.

**Architecture:** Правда о каналах/нишах — в JSON-файлах в `cfg.data_dir()` на VPS. Read-хелперы (`cfg.load_channels/load_niches`) читают их; `flow.channels()` и `topics._prompt()` переучиваются на них с фолбэком на старый config.json (живой завод не ломается). Запись/валидация — в изолированном `control/store.py`. Веб — FastAPI + Jinja, вход по паролю, наружу через Cloudflare Tunnel.

**Tech Stack:** Python 3.11, FastAPI + uvicorn + Jinja2 + itsdangerous (сессии) + python-multipart (формы), стандартный `unittest`, `urllib` для пинга токенов. Завод: существующие `cfg`/`flow`/`topics`.

**Важное про схему:** канал хранится в той же ПЛОСКОЙ форме, что и сейчас в `config.json` (`name`, `niche`, `locale`, `target_tg`, `vk_group_id`, `vk_token`, `brand`, `mode`, `posts_per_run`, `posts_per_day`) + новое поле `enabled`. Не менять форму — её читают `flow`/паблишеры.

**Запуск тестов** (из каталога `app/`, как в проекте — тесты добавляют `app/` в `sys.path`):
`& "C:\Users\YOU\AppData\Local\Programs\Python\Python311\python.exe" -m unittest <module> -v`

---

## Структура файлов

- Создать: `app/control/__init__.py` — пустой пакет.
- Создать: `app/control/store.py` — запись/валидация/импорт channels.json и niches.json.
- Создать: `app/control/test_store.py` — тесты стора.
- Создать: `app/control/app.py` — FastAPI: роуты, формы, сессия/пароль, пинг токенов.
- Создать: `app/control/test_app.py` — тесты роутов (TestClient).
- Создать: `app/control/templates/*.html` — Jinja-шаблоны.
- Создать: `app/control/seed_niches.py` — стартовые ниши recipes/psychology.
- Создать: `app/requirements-control.txt` — зависимости веба.
- Создать: `app/run_control.bat` — локальный запуск.
- Создать: `deploy/zavod-control.service` — systemd-юнит.
- Изменить: `app/cfg.py` — добавить `channels_path()/niches_path()/load_channels()/load_niches()`.
- Изменить: `app/photo/flow.py:16-19` — `channels()` читает `cfg.load_channels()` с фолбэком.
- Изменить: `app/photo/topics.py:38-66` — `_prompt()` берёт шаблон из `cfg.load_niches()`.
- Изменить: `app/cfg.py` — тест `app/test_cfg_data.py` (новый файл) для read-хелперов.

---

## Task 1: Read-хелперы каналов/ниш в cfg.py

**Files:**
- Modify: `app/cfg.py` (добавить функции в конец)
- Test: `app/test_cfg_data.py` (создать)

- [ ] **Step 1: Написать падающий тест**

`app/test_cfg_data.py`:
```python
# Тесты read-хелперов cfg для channels.json / niches.json.
import os, sys, json, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cfg


class TestCfgData(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._orig = cfg.data_dir
        cfg.data_dir = lambda: self.tmp  # подменяем каталог данных

    def tearDown(self):
        cfg.data_dir = self._orig

    def test_load_channels_none_when_absent(self):
        self.assertIsNone(cfg.load_channels())

    def test_load_channels_reads_file(self):
        path = os.path.join(self.tmp, "channels.json")
        json.dump([{"name": "a", "niche": "x"}], open(path, "w", encoding="utf-8"))
        self.assertEqual(cfg.load_channels(), [{"name": "a", "niche": "x"}])

    def test_load_channels_none_when_corrupt(self):
        open(os.path.join(self.tmp, "channels.json"), "w").write("{ broken")
        self.assertIsNone(cfg.load_channels())

    def test_load_niches_reads_file(self):
        path = os.path.join(self.tmp, "niches.json")
        json.dump([{"id": "recipes", "prompt": "p"}], open(path, "w", encoding="utf-8"))
        self.assertEqual(cfg.load_niches(), [{"id": "recipes", "prompt": "p"}])

    def test_load_niches_none_when_absent(self):
        self.assertIsNone(cfg.load_niches())


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Запустить тест — убедиться, что падает**

Run: `python -m unittest test_cfg_data -v`
Expected: FAIL — `AttributeError: module 'cfg' has no attribute 'load_channels'`

- [ ] **Step 3: Реализация в `app/cfg.py` (добавить в конец файла)**

```python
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
```

- [ ] **Step 4: Запустить тест — убедиться, что проходит**

Run: `python -m unittest test_cfg_data -v`
Expected: PASS (5 тестов)

- [ ] **Step 5: Коммит**

```bash
git add app/cfg.py app/test_cfg_data.py
git commit -m "feat(cfg): read-хелперы channels.json/niches.json"
```

---

## Task 2: Стор записи/валидации (control/store.py)

**Files:**
- Create: `app/control/__init__.py` (пустой)
- Create: `app/control/store.py`
- Test: `app/control/test_store.py`

- [ ] **Step 1: Написать падающий тест**

`app/control/test_store.py`:
```python
# Тесты стора каналов/ниш: валидация, атомарная запись, импорт из config.json.
import os, sys, json, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cfg
from control import store


class TestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._orig = cfg.data_dir
        cfg.data_dir = lambda: self.tmp

    def tearDown(self):
        cfg.data_dir = self._orig

    def test_save_and_load_channels_roundtrip(self):
        chans = [{"name": "recipes_ru", "niche": "recipes"}]
        store.save_channels(chans)
        self.assertEqual(cfg.load_channels(), chans)

    def test_validate_channel_requires_name_and_niche(self):
        with self.assertRaises(ValueError):
            store.validate_channel({"niche": "recipes"})
        with self.assertRaises(ValueError):
            store.validate_channel({"name": "x"})

    def test_validate_channel_fills_defaults(self):
        ch = store.validate_channel({"name": "x", "niche": "recipes"})
        self.assertTrue(ch["enabled"])
        self.assertEqual(ch["mode"], "auto")
        self.assertEqual(ch["locale"], "ru")
        self.assertEqual(ch["posts_per_day"], 5)

    def test_upsert_channel_replaces_by_name(self):
        store.save_channels([{"name": "a", "niche": "x", "posts_per_day": 1}])
        store.upsert_channel({"name": "a", "niche": "x", "posts_per_day": 9})
        chans = cfg.load_channels()
        self.assertEqual(len(chans), 1)
        self.assertEqual(chans[0]["posts_per_day"], 9)

    def test_delete_channel(self):
        store.save_channels([{"name": "a", "niche": "x"}, {"name": "b", "niche": "y"}])
        store.delete_channel("a")
        self.assertEqual([c["name"] for c in cfg.load_channels()], ["b"])

    def test_save_niches_roundtrip(self):
        store.save_niches([{"id": "recipes", "title": "Рецепты", "prompt": "p"}])
        self.assertEqual(cfg.load_niches()[0]["id"], "recipes")

    def test_validate_niche_requires_id_and_prompt(self):
        with self.assertRaises(ValueError):
            store.validate_niche({"id": "x"})
        with self.assertRaises(ValueError):
            store.validate_niche({"prompt": "p"})

    def test_import_from_config_seeds_channels(self):
        c = {"photo": {"channels": [{"name": "recipes_ru", "niche": "recipes"}]}}
        n = store.import_channels_from_config(c)
        self.assertEqual(n, 1)
        self.assertEqual(cfg.load_channels()[0]["name"], "recipes_ru")

    def test_atomic_write_no_partial_on_error(self):
        # Битый объект (не сериализуется) не должен оставить файл.
        with self.assertRaises(TypeError):
            store._atomic_write_json(cfg.channels_path(), {1, 2, 3})
        self.assertFalse(os.path.exists(cfg.channels_path()))


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Запустить тест — убедиться, что падает**

Run (из `app/`): `python -m unittest control.test_store -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'control'`

- [ ] **Step 3: Реализация**

`app/control/__init__.py`: пустой файл.

`app/control/store.py`:
```python
# store.py — запись и валидация channels.json / niches.json (пишет только веб-пульт).
# Чтение — через cfg.load_channels()/load_niches(). Атомарная запись через temp+replace.
import os, json, tempfile
import cfg

# Дефолты канала (плоская схема, совместимая с flow/паблишерами).
_CH_DEFAULTS = {
    "enabled": True, "locale": "ru", "mode": "auto",
    "posts_per_run": 2, "posts_per_day": 5,
    "target_tg": "", "vk_group_id": "", "vk_token": "", "brand": "",
}
_CH_KEYS = set(_CH_DEFAULTS) | {"name", "niche"}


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
```

- [ ] **Step 4: Запустить тест — убедиться, что проходит**

Run: `python -m unittest control.test_store -v`
Expected: PASS (9 тестов)

- [ ] **Step 5: Коммит**

```bash
git add app/control/__init__.py app/control/store.py app/control/test_store.py
git commit -m "feat(control): стор channels.json/niches.json (валидация, атомарная запись, импорт)"
```

---

## Task 3: flow.channels() читает channels.json

**Files:**
- Modify: `app/photo/flow.py:16-19`
- Test: `app/photo/test_flow_channels_source.py` (создать)

- [ ] **Step 1: Написать падающий тест**

`app/photo/test_flow_channels_source.py`:
```python
import os, sys, json, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cfg
from photo import flow


class TestFlowChannelsSource(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._orig = cfg.data_dir
        cfg.data_dir = lambda: self.tmp

    def tearDown(self):
        cfg.data_dir = self._orig

    def test_reads_from_channels_json(self):
        json.dump([{"name": "a", "niche": "x", "enabled": True}],
                  open(os.path.join(self.tmp, "channels.json"), "w", encoding="utf-8"))
        names = [c["name"] for c in flow.channels()]
        self.assertEqual(names, ["a"])

    def test_filters_disabled(self):
        json.dump([{"name": "a", "niche": "x", "enabled": False},
                   {"name": "b", "niche": "y", "enabled": True}],
                  open(os.path.join(self.tmp, "channels.json"), "w", encoding="utf-8"))
        self.assertEqual([c["name"] for c in flow.channels()], ["b"])

    def test_fallback_to_config_when_no_file(self):
        c = {"photo": {"channels": [{"name": "cfgch", "niche": "x"}]}}
        self.assertEqual([x["name"] for x in flow.channels(c)], ["cfgch"])


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Запустить тест — убедиться, что падает**

Run: `python -m unittest photo.test_flow_channels_source -v`
Expected: FAIL на `test_reads_from_channels_json` (сейчас flow.channels игнорирует channels.json) или на `test_filters_disabled` (нет фильтра enabled).

- [ ] **Step 3: Реализация — заменить `channels()` в `app/photo/flow.py`**

Было (строки 16-19):
```python
def channels(c=None):
    """Список включённых каналов из конфига (photo.channels)."""
    chans = _photo_cfg(c).get("channels") or []
    return [ch for ch in chans if ch.get("name")]
```
Стало:
```python
def channels(c=None):
    """Список включённых каналов. Приоритет — channels.json (его пишет веб-пульт);
    фолбэк — photo.channels из config.json (миграция/совместимость)."""
    chans = cfg.load_channels()
    if chans is None:
        chans = _photo_cfg(c).get("channels") or []
    return [ch for ch in chans if ch.get("name") and ch.get("enabled", True)]
```

- [ ] **Step 4: Запустить тест + регресс autopost**

Run: `python -m unittest photo.test_flow_channels_source photo.test_autopost -v`
Expected: PASS (всё). `enabled` по умолчанию True — старые записи config.json не отфильтровываются.

- [ ] **Step 5: Коммит**

```bash
git add app/photo/flow.py app/photo/test_flow_channels_source.py
git commit -m "feat(flow): channels() читает channels.json с фолбэком на config.json"
```

---

## Task 4: topics._prompt() берёт шаблон из niches.json

**Files:**
- Modify: `app/photo/topics.py:38-66`
- Test: `app/photo/test_topics_niche.py` (создать)

- [ ] **Step 1: Написать падающий тест**

`app/photo/test_topics_niche.py`:
```python
import os, sys, json, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cfg
from photo import topics


class TestTopicsNiche(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._orig = cfg.data_dir
        cfg.data_dir = lambda: self.tmp

    def tearDown(self):
        cfg.data_dir = self._orig

    def test_uses_niche_prompt_from_json(self):
        json.dump([{"id": "memes", "prompt": "12 мемных тем про котов", "active": True}],
                  open(os.path.join(self.tmp, "niches.json"), "w", encoding="utf-8"))
        p = topics._prompt("memes", "ru", recent=[])
        self.assertIn("12 мемных тем про котов", p)

    def test_falls_back_to_builtin_recipes(self):
        # Нет niches.json — старая зашитая ветка recipes.
        p = topics._prompt("recipes", "ru", recent=[])
        self.assertIn("блюд", p)

    def test_includes_avoid_list(self):
        json.dump([{"id": "memes", "prompt": "темы", "active": True}],
                  open(os.path.join(self.tmp, "niches.json"), "w", encoding="utf-8"))
        p = topics._prompt("memes", "ru", recent=["котики"])
        self.assertIn("котики", p)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Запустить тест — убедиться, что падает**

Run: `python -m unittest photo.test_topics_niche -v`
Expected: FAIL на `test_uses_niche_prompt_from_json` (niches.json не читается).

- [ ] **Step 3: Реализация — изменить `_prompt` в `app/photo/topics.py`**

Добавить хелпер и вставку шаблона из ниши в начало `_prompt`. Заменить блок выбора `what` (строки ~39-49):
```python
def _niche_prompt(niche):
    """Шаблон темы из niches.json по id ниши. None — если ниши нет/неактивна."""
    for n in (cfg.load_niches() or []):
        if n.get("id") == niche and n.get("active", True):
            return (n.get("prompt") or "").strip() or None
    return None
```
И в начале `_prompt(...)` после строки `def _prompt(niche, locale, recent, harder=False):` и докстроки — заменить вычисление `what`:
```python
    what = _niche_prompt(niche)
    if not what:
        if niche == "recipes":
            what = ("12 КОНКРЕТНЫХ и разнообразных блюд/рецептов для коротких постов "
                    "(конкретные блюда, а не категории: например «сырники с изюмом», "
                    "а не «завтраки»). Разные кухни, типы (супы, горячее, выпечка, салаты, напитки).")
        elif niche == "psychology":
            what = ("12 КОНКРЕТНЫХ и разнообразных тем коротких постов про психологию, "
                    "отношения и самочувствие (например «как ставить границы с близкими»). "
                    "БЕЗ медицинских диагнозов и без советов по лечению.")
        else:
            what = f"12 КОНКРЕТНЫХ и разнообразных тем коротких постов для ниши «{niche}»."
```
Убедиться, что `import cfg` есть в начале topics.py (он там есть через `import brain`? нет — добавить `import cfg` рядом с `import re`).

- [ ] **Step 4: Запустить тест**

Run: `python -m unittest photo.test_topics_niche -v`
Expected: PASS (3 теста)

- [ ] **Step 5: Коммит**

```bash
git add app/photo/topics.py app/photo/test_topics_niche.py
git commit -m "feat(topics): промпт ниши берётся из niches.json (фолбэк на зашитые)"
```

---

## Task 5: Стартовые ниши + одноразовый импорт

**Files:**
- Create: `app/control/seed_niches.py`
- Test: вручную (скрипт), плюс проверка через `cfg.load_niches()`

- [ ] **Step 1: Написать скрипт сидов**

`app/control/seed_niches.py`:
```python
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
]


def main():
    if cfg.load_niches() is not None:
        print("niches.json уже есть — пропускаю")
        return
    store.save_niches(SEED)
    print("записал niches.json:", cfg.niches_path())
    n = store.import_channels_from_config()
    print("импортировал каналов из config.json:", n)


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Прогнать локально и проверить**

Run: `python -m control.seed_niches`
Expected: создаёт niches.json + (если channels.json нет) импортирует каналы. Повторный запуск печатает «уже есть».

- [ ] **Step 3: Коммит**

```bash
git add app/control/seed_niches.py
git commit -m "feat(control): сид стартовых ниш + импорт каналов из config.json"
```

---

## Task 6: FastAPI-скелет + вход по паролю

**Files:**
- Create: `app/requirements-control.txt`
- Create: `app/control/app.py`
- Create: `app/control/templates/base.html`, `login.html`
- Test: `app/control/test_app.py`

- [ ] **Step 1: requirements**

`app/requirements-control.txt`:
```
fastapi==0.115.*
uvicorn[standard]==0.30.*
jinja2==3.1.*
python-multipart==0.0.*
itsdangerous==2.2.*
```
Установить: `python -m pip install -r requirements-control.txt`

- [ ] **Step 2: Написать падающий тест**

`app/control/test_app.py`:
```python
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cfg

os.environ["ZAVOD_CONTROL_PASSWORD"] = "secret123"
os.environ["ZAVOD_CONTROL_SECRET"] = "test-secret-key"

from fastapi.testclient import TestClient
from control import app as control_app


class TestControlApp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        cfg.data_dir = lambda: self.tmp
        self.client = TestClient(control_app.app)

    def test_root_redirects_to_login_when_anon(self):
        r = self.client.get("/", follow_redirects=False)
        self.assertIn(r.status_code, (302, 307))
        self.assertIn("/login", r.headers["location"])

    def test_login_wrong_password(self):
        r = self.client.post("/login", data={"password": "nope"}, follow_redirects=False)
        self.assertEqual(r.status_code, 200)  # снова форма
        self.assertIn("неверный", r.text.lower())

    def test_login_then_dashboard(self):
        self.client.post("/login", data={"password": "secret123"})
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Каналы", r.text)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 3: Запустить — убедиться, что падает**

Run: `python -m unittest control.test_app -v`
Expected: FAIL — `No module named 'control.app'` (или fastapi не установлен → сначала Step 1).

- [ ] **Step 4: Реализация `app/control/app.py`**

```python
# app.py — веб-пульт завода (FastAPI). Вход по паролю, CRUD каналов и ниш.
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import FastAPI, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

import cfg
from control import store, ping

HERE = os.path.dirname(os.path.abspath(__file__))
templates = Jinja2Templates(directory=os.path.join(HERE, "templates"))

PASSWORD = os.environ.get("ZAVOD_CONTROL_PASSWORD", "")
SECRET = os.environ.get("ZAVOD_CONTROL_SECRET", "change-me-please")

app = FastAPI(title="Пульт завода")
app.add_middleware(SessionMiddleware, secret_key=SECRET, max_age=14 * 24 * 3600)


def _authed(request):
    return bool(request.session.get("ok"))


@app.get("/login", response_class=HTMLResponse)
def login_form(request: Request, error: str = ""):
    return templates.TemplateResponse("login.html", {"request": request, "error": error})


@app.post("/login", response_class=HTMLResponse)
def login(request: Request, password: str = Form("")):
    if PASSWORD and password == PASSWORD:
        request.session["ok"] = True
        return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse(
        "login.html", {"request": request, "error": "Неверный пароль"})


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=302)


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    if not _authed(request):
        return RedirectResponse("/login", status_code=302)
    channels = cfg.load_channels() or []
    niches = cfg.load_niches() or []
    return templates.TemplateResponse(
        "index.html", {"request": request, "channels": channels, "niches": niches})
```

Примечание: роуты CRUD и ping добавим в задачах 7-9. `from control import ping` — модуль из Task 9 (создать заглушку сейчас, если запускаешь Task 6 отдельно: файл `app/control/ping.py` с `def check(*a, **k): return {}`; полноценно — в Task 9).

`app/control/templates/base.html`:
```html
<!DOCTYPE html><html lang="ru"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Пульт завода</title>
<style>
:root{--bg:#0f1117;--panel:#171a23;--panel2:#1d212c;--border:#272c3a;--text:#e6e9ef;--muted:#8b93a7;--accent:#22c55e;}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font-family:Segoe UI,system-ui,sans-serif;font-size:14px}
.wrap{max-width:1000px;margin:0 auto;padding:24px 20px 60px}
h1{font-size:20px}h2{font-size:15px;margin:24px 0 10px}
a{color:var(--accent)}
table{width:100%;border-collapse:collapse;background:var(--panel);border:1px solid var(--border);border-radius:10px;overflow:hidden}
th,td{padding:9px 12px;text-align:left;border-bottom:1px solid var(--border)}
th{background:var(--panel2);color:var(--muted);font-size:12px;text-transform:uppercase}
input,select,textarea{background:var(--panel2);color:var(--text);border:1px solid var(--border);border-radius:8px;padding:8px 10px;font-size:14px;width:100%}
label{display:block;color:var(--muted);font-size:12px;margin:10px 0 4px}
button,.btn{background:var(--accent);color:#06210f;border:0;border-radius:8px;padding:9px 14px;font-weight:600;cursor:pointer;text-decoration:none;display:inline-block}
.btn.ghost{background:var(--panel2);color:var(--text);border:1px solid var(--border)}
.card{background:var(--panel);border:1px solid var(--border);border-radius:12px;padding:16px 18px;margin-bottom:16px}
.err{background:#2a1518;border:1px solid #5a2730;color:#ffb4b4;padding:8px 12px;border-radius:8px}
.row{display:flex;gap:12px;flex-wrap:wrap}.row>div{flex:1;min-width:160px}
.muted{color:var(--muted)}
</style></head><body><div class="wrap">{% block body %}{% endblock %}</div></body></html>
```

`app/control/templates/login.html`:
```html
{% extends "base.html" %}{% block body %}
<h1>Пульт завода</h1>
{% if error %}<p class="err">{{ error }}</p>{% endif %}
<form method="post" action="/login" class="card" style="max-width:320px">
  <label>Пароль</label><input type="password" name="password" autofocus>
  <div style="margin-top:14px"><button type="submit">Войти</button></div>
</form>
{% endblock %}
```

- [ ] **Step 5: Запустить тест**

Run: `python -m unittest control.test_app -v`
Expected: PASS (3 теста). (index.html появится в Task 7; для прохождения теста `test_login_then_dashboard` он нужен — создать его в этой задаче минимально, см. Task 7 Step 3, или временно отрисовать «Каналы» в app.index. Рекомендация: выполнять Task 6 и 7 подряд.)

- [ ] **Step 6: Коммит**

```bash
git add app/requirements-control.txt app/control/app.py app/control/templates/base.html app/control/templates/login.html
git commit -m "feat(control): FastAPI-скелет + вход по паролю (сессия в cookie)"
```

---

## Task 7: CRUD каналов (роуты + шаблоны)

**Files:**
- Modify: `app/control/app.py` (добавить роуты)
- Create: `app/control/templates/index.html`, `channel_form.html`
- Test: `app/control/test_app.py` (дополнить)

- [ ] **Step 1: Дополнить тест**

Добавить в `TestControlApp`:
```python
    def _login(self):
        self.client.post("/login", data={"password": "secret123"})

    def test_create_channel(self):
        self._login()
        r = self.client.post("/channels/save", data={
            "name": "memes_ru", "niche": "memes", "locale": "ru",
            "target_tg": "@memes", "vk_group_id": "", "vk_token": "",
            "mode": "auto", "posts_per_run": "2", "posts_per_day": "5",
            "enabled": "on",
        }, follow_redirects=False)
        self.assertIn(r.status_code, (302, 307))
        self.assertEqual(cfg.load_channels()[0]["name"], "memes_ru")

    def test_delete_channel(self):
        self._login()
        store.save_channels([{"name": "a", "niche": "x"}])
        self.client.post("/channels/delete", data={"name": "a"}, follow_redirects=False)
        self.assertEqual(cfg.load_channels(), [])

    def test_create_channel_validation_error(self):
        self._login()
        r = self.client.post("/channels/save", data={"name": "", "niche": "memes"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("name", r.text.lower())
```
(Добавить `from control import store` в импорты теста.)

- [ ] **Step 2: Запустить — убедиться, что падает**

Run: `python -m unittest control.test_app -v`
Expected: FAIL — нет роута `/channels/save`.

- [ ] **Step 3: Реализация — добавить роуты в `app/control/app.py`**

```python
def _int(v, default):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


@app.get("/channels/new", response_class=HTMLResponse)
@app.get("/channels/edit/{name}", response_class=HTMLResponse)
def channel_form(request: Request, name: str = ""):
    if not _authed(request):
        return RedirectResponse("/login", status_code=302)
    ch = {}
    if name:
        for c in (cfg.load_channels() or []):
            if c.get("name") == name:
                ch = c
                break
    niches = cfg.load_niches() or []
    return templates.TemplateResponse(
        "channel_form.html", {"request": request, "ch": ch, "niches": niches, "error": ""})


@app.post("/channels/save", response_class=HTMLResponse)
def channel_save(request: Request,
                 name: str = Form(""), niche: str = Form(""), locale: str = Form("ru"),
                 target_tg: str = Form(""), vk_group_id: str = Form(""),
                 vk_token: str = Form(""), brand: str = Form(""),
                 mode: str = Form("auto"), posts_per_run: str = Form("2"),
                 posts_per_day: str = Form("5"), enabled: str = Form("")):
    if not _authed(request):
        return RedirectResponse("/login", status_code=302)
    ch = {
        "name": name, "niche": niche, "locale": locale, "target_tg": target_tg,
        "vk_group_id": vk_group_id, "vk_token": vk_token, "brand": brand, "mode": mode,
        "posts_per_run": _int(posts_per_run, 2), "posts_per_day": _int(posts_per_day, 5),
        "enabled": enabled in ("on", "true", "1"),
    }
    try:
        store.upsert_channel(ch)
    except ValueError as e:
        niches = cfg.load_niches() or []
        return templates.TemplateResponse(
            "channel_form.html",
            {"request": request, "ch": ch, "niches": niches, "error": str(e)})
    return RedirectResponse("/", status_code=302)


@app.post("/channels/delete")
def channel_delete(request: Request, name: str = Form("")):
    if not _authed(request):
        return RedirectResponse("/login", status_code=302)
    store.delete_channel(name)
    return RedirectResponse("/", status_code=302)
```

`app/control/templates/index.html`:
```html
{% extends "base.html" %}{% block body %}
<h1>Пульт завода <a class="btn ghost" href="/logout" style="float:right">Выйти</a></h1>

<h2>Каналы <a class="btn" href="/channels/new">+ канал</a></h2>
{% if channels %}
<table><thead><tr><th>Канал</th><th>Ниша</th><th>TG</th><th>VK</th><th>в день</th><th>режим</th><th></th></tr></thead><tbody>
{% for c in channels %}
<tr>
  <td>{{ c.name }} {% if not c.enabled %}<span class="muted">(выкл)</span>{% endif %}</td>
  <td>{{ c.niche }}</td><td>{{ c.target_tg }}</td><td>{{ c.vk_group_id }}</td>
  <td>{{ c.posts_per_day }}</td><td>{{ c.mode }}</td>
  <td>
    <a class="btn ghost" href="/channels/edit/{{ c.name }}">ред.</a>
    <form method="post" action="/channels/delete" style="display:inline" onsubmit="return confirm('Удалить {{ c.name }}?')">
      <input type="hidden" name="name" value="{{ c.name }}"><button class="btn ghost">удалить</button>
    </form>
  </td>
</tr>
{% endfor %}
</tbody></table>
{% else %}<p class="muted">Пока нет каналов.</p>{% endif %}

<h2>Ниши <a class="btn" href="/niches/new">+ ниша</a></h2>
{% if niches %}
<table><thead><tr><th>id</th><th>Название</th><th>активна</th><th></th></tr></thead><tbody>
{% for n in niches %}
<tr><td>{{ n.id }}</td><td>{{ n.title }}</td><td>{{ "да" if n.active else "нет" }}</td>
<td><a class="btn ghost" href="/niches/edit/{{ n.id }}">ред.</a></td></tr>
{% endfor %}
</tbody></table>
{% else %}<p class="muted">Пока нет ниш.</p>{% endif %}
{% endblock %}
```

`app/control/templates/channel_form.html`:
```html
{% extends "base.html" %}{% block body %}
<h1><a href="/">← назад</a> · Канал</h1>
{% if error %}<p class="err">{{ error }}</p>{% endif %}
<form method="post" action="/channels/save" class="card">
  <div class="row">
    <div><label>Имя (id канала)</label><input name="name" value="{{ ch.name or '' }}" required></div>
    <div><label>Ниша</label>
      <select name="niche">
        {% for n in niches %}<option value="{{ n.id }}" {% if ch.niche==n.id %}selected{% endif %}>{{ n.title }}</option>{% endfor %}
        {% if ch.niche and ch.niche not in (niches|map(attribute='id')|list) %}<option value="{{ ch.niche }}" selected>{{ ch.niche }}</option>{% endif %}
      </select>
    </div>
    <div><label>Локаль</label><input name="locale" value="{{ ch.locale or 'ru' }}"></div>
  </div>
  <div class="row">
    <div><label>TG канал (@handle)</label><input name="target_tg" value="{{ ch.target_tg or '' }}"></div>
    <div><label>TG bot_token (пусто = общий)</label><input name="tg_bot_token" disabled placeholder="общий бот"></div>
  </div>
  <div class="row">
    <div><label>VK group_id</label><input name="vk_group_id" value="{{ ch.vk_group_id or '' }}"></div>
    <div><label>VK token (пусто = общий)</label><input name="vk_token" value="{{ ch.vk_token or '' }}"></div>
  </div>
  <div class="row">
    <div><label>Постов за прогон</label><input name="posts_per_run" type="number" value="{{ ch.posts_per_run or 2 }}"></div>
    <div><label>Постов в день</label><input name="posts_per_day" type="number" value="{{ ch.posts_per_day or 5 }}"></div>
    <div><label>Режим</label><select name="mode">
      <option value="auto" {% if ch.mode!='review' %}selected{% endif %}>auto</option>
      <option value="review" {% if ch.mode=='review' %}selected{% endif %}>review</option>
    </select></div>
  </div>
  <div><label><input type="checkbox" name="enabled" style="width:auto" {% if ch.enabled is not defined or ch.enabled %}checked{% endif %}> включён</label></div>
  <input type="hidden" name="brand" value="{{ ch.brand or '' }}">
  <div style="margin-top:14px">
    <button type="submit">Сохранить</button>
    <button type="button" class="btn ghost" onclick="pingTokens()">Проверить API</button>
    <span id="pingres" class="muted"></span>
  </div>
</form>
<script>
async function pingTokens(){
  const f=document.forms[0], q=new URLSearchParams();
  q.set('target_tg', f.target_tg.value); q.set('vk_group_id', f.vk_group_id.value); q.set('vk_token', f.vk_token.value);
  document.getElementById('pingres').textContent='проверяю…';
  const r=await fetch('/api/ping?'+q.toString()); const j=await r.json();
  document.getElementById('pingres').textContent=(j.tg||'')+' '+(j.vk||'');
}
</script>
{% endblock %}
```

- [ ] **Step 4: Запустить тест**

Run: `python -m unittest control.test_app -v`
Expected: PASS (6 тестов).

- [ ] **Step 5: Коммит**

```bash
git add app/control/app.py app/control/templates/index.html app/control/templates/channel_form.html app/control/test_app.py
git commit -m "feat(control): CRUD каналов (форма, список, удаление)"
```

---

## Task 8: CRUD ниш

**Files:**
- Modify: `app/control/app.py`
- Create: `app/control/templates/niche_form.html`
- Test: `app/control/test_app.py` (дополнить)

- [ ] **Step 1: Дополнить тест**

```python
    def test_create_niche(self):
        self._login()
        r = self.client.post("/niches/save", data={
            "id": "memes", "title": "Мемы", "prompt": "12 мемных тем", "active": "on",
        }, follow_redirects=False)
        self.assertIn(r.status_code, (302, 307))
        self.assertEqual(cfg.load_niches()[0]["id"], "memes")

    def test_niche_validation_error(self):
        self._login()
        r = self.client.post("/niches/save", data={"id": "memes", "prompt": ""})
        self.assertEqual(r.status_code, 200)
        self.assertIn("prompt", r.text.lower())
```

- [ ] **Step 2: Запустить — падает** (`No route /niches/save`).

- [ ] **Step 3: Реализация — добавить в `app/control/app.py`**

```python
@app.get("/niches/new", response_class=HTMLResponse)
@app.get("/niches/edit/{nid}", response_class=HTMLResponse)
def niche_form(request: Request, nid: str = ""):
    if not _authed(request):
        return RedirectResponse("/login", status_code=302)
    n = {}
    if nid:
        for x in (cfg.load_niches() or []):
            if x.get("id") == nid:
                n = x
                break
    return templates.TemplateResponse(
        "niche_form.html", {"request": request, "n": n, "error": ""})


@app.post("/niches/save", response_class=HTMLResponse)
def niche_save(request: Request, id: str = Form(""), title: str = Form(""),
               prompt: str = Form(""), constraints: str = Form(""),
               image_style: str = Form(""), active: str = Form("")):
    if not _authed(request):
        return RedirectResponse("/login", status_code=302)
    n = {"id": id, "title": title, "prompt": prompt, "constraints": constraints,
         "image_style": image_style, "active": active in ("on", "true", "1")}
    try:
        store.upsert_niche(n)
    except ValueError as e:
        return templates.TemplateResponse(
            "niche_form.html", {"request": request, "n": n, "error": str(e)})
    return RedirectResponse("/", status_code=302)
```

`app/control/templates/niche_form.html`:
```html
{% extends "base.html" %}{% block body %}
<h1><a href="/">← назад</a> · Ниша</h1>
{% if error %}<p class="err">{{ error }}</p>{% endif %}
<form method="post" action="/niches/save" class="card">
  <div class="row">
    <div><label>id (латиницей)</label><input name="id" value="{{ n.id or '' }}" required></div>
    <div><label>Название</label><input name="title" value="{{ n.title or '' }}"></div>
  </div>
  <label>Промпт-шаблон тем (что просить у мозга)</label>
  <textarea name="prompt" rows="5" required>{{ n.prompt or '' }}</textarea>
  <label>Ограничения (необязательно)</label>
  <input name="constraints" value="{{ n.constraints or '' }}">
  <label>Стиль картинки (необязательно)</label>
  <input name="image_style" value="{{ n.image_style or '' }}">
  <div style="margin-top:8px"><label><input type="checkbox" name="active" style="width:auto" {% if n.active is not defined or n.active %}checked{% endif %}> активна</label></div>
  <div style="margin-top:14px"><button type="submit">Сохранить</button></div>
</form>
{% endblock %}
```

- [ ] **Step 4: Запустить тест** — PASS (8 тестов).

- [ ] **Step 5: Коммит**

```bash
git add app/control/app.py app/control/templates/niche_form.html app/control/test_app.py
git commit -m "feat(control): CRUD ниш (форма, валидация, список)"
```

---

## Task 9: Пинг токенов (проверка API до сохранения)

**Files:**
- Create: `app/control/ping.py`
- Modify: `app/control/app.py` (роут `/api/ping`)
- Test: `app/control/test_ping.py`

- [ ] **Step 1: Написать падающий тест** (с моками, без реальной сети)

`app/control/test_ping.py`:
```python
import os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from control import ping


class TestPing(unittest.TestCase):
    def test_tg_ok(self):
        with mock.patch.object(ping, "_get_json", return_value={"ok": True, "result": {"title": "X"}}):
            self.assertIn("✓", ping.check_tg("@x", bot_token="t"))

    def test_tg_no_token(self):
        self.assertIn("нет", ping.check_tg("@x", bot_token="").lower())

    def test_vk_ok(self):
        with mock.patch.object(ping, "_get_json", return_value={"response": {"groups": [{"name": "G"}]}}):
            self.assertIn("✓", ping.check_vk("123", token="t"))

    def test_vk_error(self):
        with mock.patch.object(ping, "_get_json", return_value={"error": {"error_msg": "bad"}}):
            self.assertIn("bad", ping.check_vk("123", token="t"))


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Запустить — падает** (`No module named 'control.ping'`).

- [ ] **Step 3: Реализация `app/control/ping.py`**

```python
# ping.py — лёгкая проверка живости токенов канала (TG getChat, VK groups.getById).
# Без внешних зависимостей: urllib. Все запросы короткие, с таймаутом.
import json, urllib.parse, urllib.request


def _get_json(url, timeout=8):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def check_tg(channel, bot_token=""):
    """Проверяет, что бот видит канал. channel — @handle. Пустой токен → берётся общий."""
    if not bot_token:
        return "TG: нет токена (будет общий бот) — проверка пропущена"
    if not channel:
        return "TG: не указан канал"
    chat = channel if channel.startswith("@") else "@" + channel
    url = ("https://api.telegram.org/bot%s/getChat?chat_id=%s"
           % (bot_token, urllib.parse.quote(chat)))
    try:
        j = _get_json(url)
    except Exception as e:
        return "TG: ошибка сети (%s)" % e
    if j.get("ok"):
        return "TG: ✓ %s" % (j.get("result", {}).get("title") or chat)
    return "TG: ✗ %s" % (j.get("description") or "не доступен")


def check_vk(group_id, token=""):
    """Проверяет VK-группу через groups.getById. Пустой токен → проверка пропущена."""
    if not token:
        return "VK: нет токена (будет общий) — проверка пропущена"
    if not group_id:
        return "VK: не указан group_id"
    url = ("https://api.vk.com/method/groups.getById?group_id=%s&access_token=%s&v=5.199"
           % (urllib.parse.quote(str(group_id)), token))
    try:
        j = _get_json(url)
    except Exception as e:
        return "VK: ошибка сети (%s)" % e
    if "error" in j:
        return "VK: ✗ %s" % j["error"].get("error_msg", "ошибка")
    resp = j.get("response")
    groups = resp.get("groups") if isinstance(resp, dict) else resp
    name = (groups[0].get("name") if groups else None) if groups else None
    return "VK: ✓ %s" % (name or group_id)
```

- [ ] **Step 4: Добавить роут в `app/control/app.py`**

```python
@app.get("/api/ping")
def api_ping(request: Request, target_tg: str = "", vk_group_id: str = "",
             vk_token: str = "", tg_bot_token: str = ""):
    if not _authed(request):
        return JSONResponse({"error": "auth"}, status_code=401)
    return JSONResponse({
        "tg": ping.check_tg(target_tg, bot_token=tg_bot_token),
        "vk": ping.check_vk(vk_group_id, token=vk_token),
    })
```
(Удалить временную заглушку `control/ping.py`, если создавалась в Task 6.)

- [ ] **Step 5: Запустить тесты**

Run: `python -m unittest control.test_ping control.test_app -v`
Expected: PASS.

- [ ] **Step 6: Коммит**

```bash
git add app/control/ping.py app/control/app.py app/control/test_ping.py
git commit -m "feat(control): пинг токенов TG/VK перед сохранением канала"
```

---

## Task 10: Запуск и деплой (локально + VPS)

**Files:**
- Create: `app/run_control.bat`
- Create: `deploy/zavod-control.service`
- Modify: `app/control/app.py` (блок `if __name__ == "__main__"`)

> Деплой — операционная задача, не TDD. Проверка — ручная (открыть в браузере).

- [ ] **Step 1: Локальный запуск (Windows)**

Добавить в конец `app/control/app.py`:
```python
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("control.app:app", host="127.0.0.1", port=8766, reload=False)
```

`app/run_control.bat`:
```bat
@echo off
set PY=C:\Users\YOU\AppData\Local\Programs\Python\Python311\python.exe
set ZAVOD_CONTROL_PASSWORD=ПОМЕНЯЙ_МЕНЯ
set ZAVOD_CONTROL_SECRET=ПОМЕНЯЙ_СЛУЧАЙНОЙ_СТРОКОЙ
cd /d "%~dp0"
"%PY%" -m control.seed_niches
"%PY%" -m uvicorn control.app:app --host 127.0.0.1 --port 8766
```

- [ ] **Step 2: Проверить локально**

Run: `app\run_control.bat`, открыть http://127.0.0.1:8766 → войти паролем → завести тестовый канал → проверить, что появился в списке и в `%LOCALAPPDATA%\zavod\channels.json`.

- [ ] **Step 3: systemd-юнит для VPS**

`deploy/zavod-control.service`:
```ini
[Unit]
Description=Zavod control panel (FastAPI)
After=network.target

[Service]
User=zavod
WorkingDirectory=/opt/zavod/app
Environment=ZAVOD_CONTROL_PASSWORD=ПОМЕНЯЙ_МЕНЯ
Environment=ZAVOD_CONTROL_SECRET=ПОМЕНЯЙ_СЛУЧАЙНОЙ_СТРОКОЙ
Environment=PATH=/home/zavod/.local/bin:/usr/local/bin:/usr/bin:/bin
ExecStartPre=/usr/bin/python3 -m control.seed_niches
ExecStart=/usr/bin/python3 -m uvicorn control.app:app --host 127.0.0.1 --port 8766
Restart=on-failure

[Install]
WantedBy=multi-user.target
```
Деплой на VPS (вручную по SSH):
```bash
# на сервере, в каталоге репо
python3 -m pip install --user -r app/requirements-control.txt
sudo cp deploy/zavod-control.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now zavod-control
systemctl status zavod-control
```

- [ ] **Step 4: Cloudflare Tunnel (доступ из браузера без открытого порта)**

```bash
# на VPS
cloudflared tunnel login
cloudflared tunnel create zavod-control
# в ~/.cloudflared/config.yml:
#   tunnel: <ID>
#   credentials-file: /home/zavod/.cloudflared/<ID>.json
#   ingress:
#     - hostname: zavod.<твой-домен>
#       service: http://127.0.0.1:8766
#     - service: http_status:404
cloudflared tunnel route dns zavod-control zavod.<твой-домен>
sudo cloudflared service install
```
Без домена/туннеля — фолбэк: `ssh -L 8766:127.0.0.1:8766 zavod@107.189.20.213`, открыть localhost:8766.

- [ ] **Step 5: Коммит**

```bash
git add app/run_control.bat deploy/zavod-control.service app/control/app.py
git commit -m "feat(control): локальный запуск + systemd-юнит для VPS"
```

---

## Self-review (выполнено при написании)

- **Покрытие спеки:** channels.json/niches.json (Task 1-2), интеграция flow/topics (Task 3-4),
  поток «завести канал» + пинг (Task 7, 9), раздел ниш (Task 8), стек/деплой (Task 6, 10),
  тесты (в каждой задаче). Импорт из config.json (Task 2, 5). ✓
- **Отклонение от спеки (осознанное):** схема канала ПЛОСКАЯ (`target_tg`/`vk_group_id`/`vk_token`),
  а не вложенная `tg/vk` как в дизайн-доке — иначе ломаются `flow`/паблишеры. Это снижает риск.
- **Плейсхолдеры:** нет (пароли/секреты в .bat/.service помечены `ПОМЕНЯЙ_*` намеренно — это
  значения для пользователя, не пропуски в коде).
- **Согласованность имён:** `cfg.load_channels/load_niches`, `cfg.channels_path/niches_path`,
  `store.upsert_channel/delete_channel/upsert_niche/save_*`, `ping.check_tg/check_vk` — едины во
  всех задачах.
- **Порядок:** Task 6 и 7 выполнять подряд (index.html нужен для теста входа в Task 6).
