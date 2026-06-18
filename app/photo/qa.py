# qa.py — контроль качества постов перед публикацией.
# Два уровня:
#   1) check_technical — технический QA через Pillow, работает всегда (бесплатно).
#   2) check_vlm — смысловой QA через Claude vision, опциональный (стоит денег),
#      включается флагом cfg["photo"]["vlm_qa"]. Нужен перед автопилотом.
# QA НЕ должен ронять конвейер: любые ошибки vlm/импорта ловятся и не блокируют.
import os
import json
import base64

import cfg
from PIL import Image

# Пороги технических проверок.
_MIN_SIDE = 512          # минимальная сторона картинки, px
_MIN_BYTES = 5 * 1024    # минимальный размер файла, ~5 КБ
_MIN_STDDEV = 8.0        # мин. разброс яркости (иначе подозрение на пустой/битый кадр)
_FLAT_RANGE = 12         # мин. разница max-min яркости через getextrema()

# Соответствие расширения media_type для base64-картинки в API.
_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}

# Схема ответа vlm-проверки.
_VLM_SCHEMA = {
    "type": "object",
    "properties": {
        "ok": {"type": "boolean"},
        "issues": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["ok", "issues"],
    "additionalProperties": False,
}


def _stddev(values):
    """Стандартное отклонение списка чисел (без numpy)."""
    n = len(values)
    if n == 0:
        return 0.0
    mean = sum(values) / n
    return (sum((v - mean) ** 2 for v in values) / n) ** 0.5


def check_technical(image_path, card_text=None):
    """Технический QA через Pillow. Возвращает (ok, issues).
    card_text не используется в проверках (зарезервирован под будущее), но
    оставлен в сигнатуре ради совместимости вызовов run()."""
    issues = []

    # файл существует
    if not image_path or not os.path.exists(image_path):
        return False, ["файл не найден: %s" % image_path]

    # размер файла
    try:
        size = os.path.getsize(image_path)
        if size < _MIN_BYTES:
            issues.append("файл слишком мал (%d Б < %d Б)" % (size, _MIN_BYTES))
    except OSError as e:
        return False, ["не прочитать размер файла: %s" % e]

    # открытие и формат
    try:
        with Image.open(image_path) as img:
            img.verify()  # проверка целостности
        # verify() «расходует» объект — открываем заново для пикселей
        with Image.open(image_path) as img:
            if not img.format:
                issues.append("не распознан формат картинки")
            w, h = img.size
            if w < _MIN_SIDE or h < _MIN_SIDE:
                issues.append("малое разрешение %dx%d (нужно >= %dx%d)"
                              % (w, h, _MIN_SIDE, _MIN_SIDE))

            # проверка на почти-одноцветный/чёрный/белый кадр.
            gray = img.convert("L")
            lo, hi = gray.getextrema()
            if hi - lo < _FLAT_RANGE:
                issues.append("картинка почти одноцветная (разброс яркости %d)"
                              % (hi - lo))
            else:
                # стандартное отклонение по уменьшенной копии (быстро и устойчиво)
                small = gray.resize((64, 64))
                sd = _stddev(list(small.tobytes()))
                if sd < _MIN_STDDEV:
                    issues.append("низкий разброс яркости (stddev %.1f) — "
                                  "возможно пустой/битый кадр" % sd)
    except Exception as e:
        return False, ["картинка не открывается: %s" % e]

    return (len(issues) == 0), issues


def check_vlm(image_path, expectation, cfg_=None, log=print):
    """Смысловой QA через Claude vision. Возвращает (ok, issues).
    Если флаг photo.vlm_qa не истинен — НИЧЕГО не дёргает, возвращает (True, [...]).
    Любая ошибка API/импорта/парсинга => (True, [...]) — QA не блокирует конвейер."""
    conf = cfg_ if cfg_ is not None else cfg.load()
    if not (conf.get("photo", {}) or {}).get("vlm_qa"):
        return True, ["vlm_qa выключен"]

    try:
        import anthropic

        ext = os.path.splitext(image_path)[1].lower()
        media_type = _MEDIA_TYPES.get(ext, "image/png")
        with open(image_path, "rb") as f:
            b64 = base64.standard_b64encode(f.read()).decode("utf-8")

        model = conf.get("model") or "claude-opus-4-8"
        client = anthropic.Anthropic()

        prompt = (
            "Ты — строгий контролёр качества картинок для соцсетей. Оцени картинку.\n"
            "Ожидание от картинки: «%s».\n"
            "Проверь по-русски: соответствует ли картинка ожиданию; нет ли визуальных "
            "артефактов/искажений (кривые руки, лишние пальцы, размытие, мусор); нет ли "
            "мусорного/нечитаемого текста на картинке; нет ли NSFW-контента.\n"
            "Верни СТРОГО JSON по схеме: ok (true если картинка пригодна к публикации), "
            "issues (список найденных проблем по-русски; пустой, если всё хорошо)."
            % (expectation or "не задано")
        )

        resp = client.messages.create(
            model=model,
            max_tokens=1024,
            messages=[{
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": b64,
                        },
                    },
                    {"type": "text", "text": prompt},
                ],
            }],
            output_config={"format": {"type": "json_schema", "schema": _VLM_SCHEMA}},
        )

        # при output_config.format первый текстовый блок — валидный JSON
        text = next((b.text for b in resp.content if b.type == "text"), "")
        data = json.loads(text)
        ok = bool(data.get("ok"))
        issues = [str(x) for x in (data.get("issues") or [])]
        return ok, issues
    except Exception as e:
        # импорт/сеть/ключ/парсинг — не роняем конвейер
        return True, ["vlm недоступен: %s" % e]


def run(image_path, expectation=None, card_text=None, cfg_=None, log=print):
    """Полный QA: технический + (если включён) vlm.
    ok = оба ok; issues — объединённый список."""
    t_ok, t_issues = check_technical(image_path, card_text=card_text)
    v_ok, v_issues = check_vlm(image_path, expectation, cfg_=cfg_, log=log)
    return (t_ok and v_ok), (list(t_issues) + list(v_issues))


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        path = sys.argv[1]
        ok, issues = check_technical(path)
        print("OK" if ok else "ПРОБЛЕМЫ")
        for it in issues:
            print(" -", it)
    else:
        print("укажи путь к картинке")
