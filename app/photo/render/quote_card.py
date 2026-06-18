# quote_card.py — карточка-афоризм (психология).
# Фон через load_bg → darken → крупная центрированная цитата с обводкой → бренд → пометка ИИ.
import os
import sys

# гарантируем app/ в sys.path при прямом запуске
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from PIL import ImageDraw

try:
    from . import base
except ImportError:
    from photo.render import base


def render(card_text, out_path, bg_path=None, brand=None, ai_label=True, size=1080):
    """Отрендерить карточку-афоризм в out_path, вернуть путь."""
    img = base.load_bg(bg_path, size)
    img = base.darken(img, alpha=0.45)
    draw = ImageDraw.Draw(img)

    max_w = int(size * 0.82)
    # подбираем кегль по самому длинному слову, затем переносим
    longest = max(card_text.split(), key=len) if card_text.split() else card_text
    f = base.fit_font(draw, longest, max_w, start_size=int(size * 0.085),
                      bold=True, min_size=34)
    lines = base.wrap(draw, card_text, f, max_w)

    # вертикальное центрирование блока
    asc, desc = f.getmetrics()
    line_gap = int(size * 0.012)
    block_h = len(lines) * (asc + desc) + (len(lines) - 1) * line_gap
    top_y = (size - block_h) // 2
    base.draw_multiline_center(draw, lines, f, size // 2, top_y,
                               fill=(255, 255, 255), line_gap=line_gap,
                               stroke=3, stroke_fill=(0, 0, 0))

    if brand:
        base.add_brand(draw, img, brand)
        draw = ImageDraw.Draw(img)  # пересоздать после paste подложки
    if ai_label:
        base.add_ai_label(draw, img)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    img.save(out_path)
    return out_path


if __name__ == "__main__":
    demo = os.path.join(os.path.dirname(os.path.abspath(__file__)), "render_demo_quote.png")
    p = render(
        "Спокойствие — это сила, которую не видно, но слышно в каждом решении.",
        demo, brand="@psy_канал",
    )
    print(p)
