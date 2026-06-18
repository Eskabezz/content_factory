# base.py — общие помощники для рендеров карточек.
# Загрузка/кроп фона, подбор кегля, перенос строк, центрированный текст с обводкой,
# затемнение, бренд-«таблетка» и пометка об ИИ.
import os
from PIL import Image, ImageDraw, ImageFont, ImageFilter

# app/ в sys.path — переиспользуем хелперы брендинга
import gen_branding

# тёмные тона для плейсхолдера (как в gen_branding)
DARK1 = (13, 15, 20)
DARK2 = (17, 34, 26)


def load_bg(path_or_none, size=1080):
    """Открыть фон, привести к RGB и обрезать по центру в квадрат size×size (cover).
    Если пути нет или ошибка — тёмный градиентный плейсхолдер."""
    try:
        if not path_or_none:
            raise ValueError("нет пути")
        img = Image.open(path_or_none).convert("RGB")
        w, h = img.size
        # масштаб «cover»: меньшая сторона = size
        scale = size / min(w, h)
        nw, nh = max(size, int(round(w * scale))), max(size, int(round(h * scale)))
        img = img.resize((nw, nh), Image.LANCZOS)
        # центральный кроп
        left = (nw - size) // 2
        top = (nh - size) // 2
        return img.crop((left, top, left + size, top + size))
    except Exception:
        return gen_branding.gradient(size, size, DARK1, DARK2)


def fit_font(draw, text, max_width, start_size, bold=True, min_size=24):
    """Подобрать максимальный кегль, чтобы строка влезла в max_width."""
    size = start_size
    while size > min_size:
        f = gen_branding.font(size, bold=bold)
        b = draw.textbbox((0, 0), text, font=f)
        if (b[2] - b[0]) <= max_width:
            return f
        size -= 2
    return gen_branding.font(min_size, bold=bold)


def wrap(draw, text, font, max_width):
    """Перенос текста по словам под ширину max_width."""
    words = text.split()
    if not words:
        return [""]
    lines, cur = [], words[0]
    for w in words[1:]:
        trial = cur + " " + w
        b = draw.textbbox((0, 0), trial, font=font)
        if (b[2] - b[0]) <= max_width:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def draw_multiline_center(draw, lines, font, cx, top_y, fill,
                          line_gap=12, stroke=3, stroke_fill=(0, 0, 0)):
    """Рисует строки по центру с обводкой и лёгкой тенью. Возвращает нижнюю Y."""
    y = top_y
    asc, desc = font.getmetrics()
    lh = asc + desc
    for ln in lines:
        b = draw.textbbox((0, 0), ln, font=font, stroke_width=stroke)
        tw = b[2] - b[0]
        x = cx - tw // 2
        # тень со смещением
        draw.text((x + 2, y + 3), ln, font=font, fill=(0, 0, 0))
        # сам текст с обводкой
        draw.text((x, y), ln, font=font, fill=fill,
                  stroke_width=stroke, stroke_fill=stroke_fill)
        y += lh + line_gap
    return y - line_gap


def darken(img, alpha=0.45):
    """Затемняющий полупрозрачный слой поверх (для читабельности текста)."""
    a = max(0, min(255, int(255 * alpha)))
    overlay = Image.new("RGBA", img.size, (0, 0, 0, a))
    base = img.convert("RGBA")
    return Image.alpha_composite(base, overlay).convert("RGB")


def add_brand(draw, img, brand_text, fill=(255, 255, 255)):
    """Ник канала внизу по центру мелким кеглем на полупрозрачной «таблетке»."""
    if not brand_text:
        return
    W, H = img.size
    f = gen_branding.font(int(W * 0.030), bold=True)
    b = draw.textbbox((0, 0), brand_text, font=f)
    tw, th = b[2] - b[0], b[3] - b[1]
    pad_x, pad_y = int(W * 0.022), int(W * 0.012)
    cx = W // 2
    pill_y = int(H * 0.93)
    x0, y0 = cx - tw // 2 - pad_x, pill_y - pad_y
    x1, y1 = cx + tw // 2 + pad_x, pill_y + th + pad_y
    # подложка-«таблетка» рисуется на отдельном RGBA-слое и композится
    pill = Image.new("RGBA", img.size, (0, 0, 0, 0))
    pd = ImageDraw.Draw(pill)
    r = (y1 - y0) // 2
    pd.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=(0, 0, 0, 110))
    img.paste(Image.alpha_composite(img.convert("RGBA"), pill).convert("RGB"), (0, 0))
    draw.text((cx - tw // 2, pill_y - b[1]), brand_text, font=f, fill=fill)


def add_ai_label(draw, img, text="сгенерировано ИИ"):
    """Мелкая ненавязчивая пометка в углу (политика AI-раскрытия)."""
    W, H = img.size
    f = gen_branding.font(int(W * 0.020), bold=False)
    b = draw.textbbox((0, 0), text, font=f)
    tw, th = b[2] - b[0], b[3] - b[1]
    m = int(W * 0.018)
    x = W - tw - m
    y = H - th - m - b[1]
    # лёгкая тень для читабельности на любом фоне
    draw.text((x + 1, y + 1), text, font=f, fill=(0, 0, 0))
    draw.text((x, y), text, font=f, fill=(225, 225, 225))
