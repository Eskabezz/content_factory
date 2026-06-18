# watermark.py — водяной знак на ролике.
#   • Текст (.ass) — как и раньше (ник/оффер из config: watermark / watermark_title).
#   • Лого-картинка (PNG с прозрачностью) — ОПЦИОНАЛЬНО: включается, если в config задан
#     путь watermark_image к существующему файлу. Можно вместе с текстом или вместо него.
# Так можно "ставить кастомные" — просто меняешь путь к картинке / текст в config.json.
import os
import cfg


def logo():
    """Путь к логотипу из config (watermark_image), если задан и существует. Иначе None."""
    p = (cfg.load().get("watermark_image") or "").strip()
    return p if (p and os.path.exists(p)) else None


def _params():
    c = cfg.load()
    return (float(c.get("watermark_image_scale", 0.22) or 0.22),     # доля ширины кадра (1080)
            (c.get("watermark_image_pos") or "tl"),                  # tl/tr/bl/br/top/bottom/center
            float(c.get("watermark_image_opacity", 0.9) or 0.9),
            int(c.get("watermark_image_margin_y", 150) or 150),      # отступ сверху/снизу, px (для top/bottom/tl/tr/bl/br)
            float(c.get("watermark_image_start", 0.0) or 0.0))       # старт показа, сек (0 = с начала; 2.5 = после хука)


def _xy(pos, mx=40, my=150):
    return {
        "tl": f"{mx}:{my}", "tr": f"W-w-{mx}:{my}",
        "bl": f"{mx}:H-h-{my}", "br": f"W-w-{mx}:H-h-{my}",
        "top": f"(W-w)/2:{my}", "bottom": f"(W-w)/2:H-h-{my}",
        "center": "(W-w)/2:(H-h)/2",
    }.get((pos or "tl").lower(), f"{mx}:{my}")


def filtergraph(ass_chain):
    """filter_complex для случая С лого: применяет ass_chain (субтитры/хук/текст-знак) к видео
    и накладывает лого (вход [1:v]). Выход — [v]. ass_chain может быть пустым."""
    scale, pos, op, my, start = _params()
    w = max(40, int(1080 * scale))
    pre = (ass_chain + ",") if ass_chain else ""
    lg = f"[1:v]format=rgba,colorchannelmixer=aa={op},scale={w}:-1"
    # появление после хука: лого — статичная картинка (1 кадр), поэтому fade по её таймлайну
    # не работает; используем enable по времени основного видео (чёткое появление в момент start).
    en = f":enable='gte(t,{start})'" if (start and start > 0) else ""
    return (f"[0:v]{pre}setsar=1[base];"
            f"{lg}[lg];"
            f"[base][lg]overlay={_xy(pos, my=my)}{en}[v]")
