# recipe_post.py — карточка рецепта.
# Фон-фото блюда → градиент-затемнение снизу → крупный заголовок блюда внизу → бренд → пометка ИИ.
# Сам рецепт идёт в подписи поста, на картинку кладём только заголовок.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from PIL import Image, ImageDraw

try:
    from . import base
except ImportError:
    from photo.render import base


def _bottom_scrim(img, frac=0.5, max_alpha=210):
    """Градиент-затемнение снизу: от прозрачного к тёмному (читабельность заголовка)."""
    W, H = img.size
    scrim = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(scrim)
    start = int(H * (1 - frac))
    for y in range(start, H):
        t = (y - start) / max(1, (H - start))
        a = int(max_alpha * t)
        d.line([(0, y), (W, y)], fill=(0, 0, 0, a))
    return Image.alpha_composite(img.convert("RGBA"), scrim).convert("RGB")


def render(title, out_path, bg_path=None, brand=None, ai_label=True, size=1080):
    """Отрендерить карточку рецепта в out_path, вернуть путь."""
    img = base.load_bg(bg_path, size)
    img = _bottom_scrim(img, frac=0.34, max_alpha=175)
    draw = ImageDraw.Draw(img)

    max_w = int(size * 0.86)
    longest = max(title.split(), key=len) if title.split() else title
    f = base.fit_font(draw, longest, max_w, start_size=int(size * 0.064),
                      bold=True, min_size=32)
    lines = base.wrap(draw, title, f, max_w)

    # блок заголовка прижат к низу (над зоной бренда)
    asc, desc = f.getmetrics()
    line_gap = int(size * 0.012)
    block_h = len(lines) * (asc + desc) + (len(lines) - 1) * line_gap
    top_y = int(size * 0.88) - block_h
    base.draw_multiline_center(draw, lines, f, size // 2, top_y,
                               fill=(255, 255, 255), line_gap=line_gap,
                               stroke=3, stroke_fill=(0, 0, 0))

    if brand:
        base.add_brand(draw, img, brand)
        draw = ImageDraw.Draw(img)
    if ai_label:
        base.add_ai_label(draw, img)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    img.save(out_path)
    return out_path


if __name__ == "__main__":
    demo = os.path.join(os.path.dirname(os.path.abspath(__file__)), "render_demo_recipe.png")
    p = render("Борщ как у бабушки", demo, brand="@вкусно_дома")
    print(p)
