# apply_channels.py — раскладывает значения из ЗАПОЛНИ_ТУТ.txt по config.json.
# Заполняет у каналов recipes_ru / psy_ru поля target_tg, vk_group_id, vk_token.
#   python "<...>\app\photo\apply_channels.py"
import os, sys, json

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILL = os.path.join(APP_DIR, "ЗАПОЛНИ_ТУТ.txt")
CONFIG = os.path.join(APP_DIR, "config.json")

# ключ из файла -> (имя канала, поле в конфиге)
MAP = {
    "РЕЦЕПТЫ_TG":      ("recipes_ru", "target_tg"),
    "РЕЦЕПТЫ_VK_ID":   ("recipes_ru", "vk_group_id"),
    "РЕЦЕПТЫ_VK_КЛЮЧ": ("recipes_ru", "vk_token"),
    "ПСИХОЛОГИЯ_TG":      ("psy_ru", "target_tg"),
    "ПСИХОЛОГИЯ_VK_ID":   ("psy_ru", "vk_group_id"),
    "ПСИХОЛОГИЯ_VK_КЛЮЧ": ("psy_ru", "vk_token"),
}


def _parse(path):
    vals = {}
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            vals[k.strip()] = v.strip()
    return vals


def main():
    if not os.path.exists(FILL):
        print("Нет файла:", FILL); sys.exit(1)
    vals = _parse(FILL)
    cfg = json.load(open(CONFIG, encoding="utf-8-sig"))
    chans = {c["name"]: c for c in cfg.get("photo", {}).get("channels", [])}

    applied = 0
    for key, (chan, field) in MAP.items():
        v = vals.get(key, "")
        if v in ("", "@"):
            continue
        if field == "target_tg" and not v.startswith("@") and not v.startswith("http"):
            v = "@" + v
        if field == "vk_group_id":
            v = v.lstrip("-")
        if chan in chans:
            chans[chan][field] = v
            applied += 1
            shown = ("…" + v[-4:]) if "token" in field.lower() or field == "vk_token" else v
            print(f"  {chan}.{field} = {shown}")

    json.dump(cfg, open(CONFIG, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"Готово: записано {applied} значений в config.json")
    if applied == 0:
        print("⚠️ Ничего не записал — похоже, поля в ЗАПОЛНИ_ТУТ.txt пустые.")


if __name__ == "__main__":
    main()
