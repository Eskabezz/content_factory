# make_promo.py — генерит аккуратный прозрачный промо-баннер для оверлея на ролики.
#   Фирстиль «БезШтрафа»: белый заголовок + ник в белой «таблетке» зелёным.
#   Запуск:  python make_promo.py     (перезапишет shtrafstop_promo.png рядом)
import os
from PIL import Image, ImageDraw, ImageFont, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
OUT  = os.path.join(HERE, "shtrafstop_promo.png")

HEAD   = "Бот для селлеров WB/Ozon"
HANDLE = "@shtrafstop_bot"

# Палитра бренда
GREEN = (11, 122, 83, 255)     # #0B7A53
WHITE = (255, 255, 255, 255)
STROKE = (8, 30, 22, 255)      # тёмная обводка заголовка

S = 2  # суперсэмплинг для гладких краёв
W = 1080 * S
FONT = "C:/Windows/Fonts/segoeuib.ttf"  # Segoe UI Bold
SIDE = 56 * S                            # боковые поля
MAXW = W - 2 * SIDE                       # макс. ширина заголовка

def size(font, s, stroke=0):
    b = font.getbbox(s, stroke_width=stroke)
    return b[2] - b[0], b[3] - b[1], b[1]  # w, h, top-offset

# авто-подбор кегля заголовка, чтобы вмещался в кадр с полями
hf = 92 * S
while hf > 30 * S:
    HEAD_F = ImageFont.truetype(FONT, int(hf))
    hw, hh, htop = size(HEAD_F, HEAD, stroke=4 * S)
    if hw <= MAXW:
        break
    hf -= 2 * S
HANDLE_F = ImageFont.truetype(FONT, int(hf * 0.74))
aw, ah, atop = size(HANDLE_F, HANDLE)

pad_x, pad_y = 52 * S, 22 * S
pill_w = aw + pad_x * 2
pill_h = ah + pad_y * 2

top = 26 * S
gap = 30 * S
bot = 30 * S
H = top + hh + gap + pill_h + bot

img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
cx = W // 2

# --- тень заголовка ---
sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
ImageDraw.Draw(sh).text((cx, top + 8 * S), HEAD, font=HEAD_F, fill=(0, 0, 0, 170),
                        anchor="ma", stroke_width=4 * S, stroke_fill=(0, 0, 0, 170))
img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(7 * S)))
# --- заголовок ---
d.text((cx, top), HEAD, font=HEAD_F, fill=WHITE, anchor="ma",
       stroke_width=4 * S, stroke_fill=STROKE)

# --- «таблетка» с ником ---
pill_top = top + hh + gap
pill_box = [cx - pill_w // 2, pill_top, cx + pill_w // 2, pill_top + pill_h]
ps = Image.new("RGBA", (W, H), (0, 0, 0, 0))
ImageDraw.Draw(ps).rounded_rectangle(
    [pill_box[0], pill_box[1] + 6 * S, pill_box[2], pill_box[3] + 6 * S],
    radius=pill_h // 2, fill=(0, 0, 0, 130))
img.alpha_composite(ps.filter(ImageFilter.GaussianBlur(8 * S)))
d.rounded_rectangle(pill_box, radius=pill_h // 2, fill=WHITE)
d.text((cx, pill_top + pill_h // 2 - atop - ah // 2), HANDLE, font=HANDLE_F,
       fill=GREEN, anchor="ma")

img = img.resize((1080, H // S), Image.LANCZOS)
img.save(OUT)
print("saved", OUT, img.size)
