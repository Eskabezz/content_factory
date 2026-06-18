# gen_branding.py — генерит брендинг: аватар бота/канала + промо-картинку для закрепа.
# Без внешних сервисов, через Pillow. Результат — в папке branding/. Запуск: python gen_branding.py
import os
from PIL import Image, ImageDraw, ImageFont

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "branding")
os.makedirs(OUT, exist_ok=True)

GREEN = (34, 197, 94)
DARK1 = (13, 15, 20)
DARK2 = (17, 34, 26)
WHITE = (238, 242, 247)
MUTED = (165, 172, 184)

def font(size, bold=True):
    names = (["seguibl.ttf", "segoeuib.ttf", "arialbd.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
             if bold else
             ["segoeui.ttf", "arial.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"])
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except Exception:
            continue
    return ImageFont.load_default()

def gradient(w, h, c1, c2):
    img = Image.new("RGB", (w, h)); d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / (h - 1)
        d.line([(0, y), (w, y)], fill=tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3)))
    return img

def center(d, text, y, f, w, fill=WHITE):
    b = d.textbbox((0, 0), text, font=f)
    d.text(((w - (b[2] - b[0])) // 2, y), text, font=f, fill=fill)

def play_in_circle(d, cx, cy, r, ring):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=GREEN, width=ring)
    s = int(r * 0.55)
    d.polygon([(cx - s // 2, cy - s), (cx - s // 2, cy + s), (cx + s, cy)], fill=GREEN)

def make_avatar():
    S = 512
    img = gradient(S, S, DARK1, DARK2); d = ImageDraw.Draw(img)
    play_in_circle(d, S // 2, S // 2 - 36, 150, 14)
    center(d, "НАРЕЗАЛОВ", S - 132, font(60), S)
    img.save(os.path.join(OUT, "avatar.png")); print("avatar.png")

def make_promo():
    W = H = 1080
    img = gradient(W, H, DARK1, DARK2); d = ImageDraw.Draw(img)
    play_in_circle(d, W // 2, 350, 120, 12)
    center(d, "ШОРТСЫ ИЗ ЛЮБОГО", 545, font(70), W)
    center(d, "ВИДЕО — ЗА МИНУТЫ", 630, font(70), W)
    center(d, "Кидай ссылку боту — получи нарезки", 770, font(40), W, MUTED)
    center(d, "@narezalov_bot", 880, font(46), W, GREEN)
    img.save(os.path.join(OUT, "promo.png")); print("promo.png")

if __name__ == "__main__":
    make_avatar(); make_promo()
    Image.open(os.path.join(OUT, "avatar.png")).save(
        os.path.join(OUT, "icon.ico"), sizes=[(256, 256), (128, 128), (64, 64), (32, 32), (16, 16)])
    print("icon.ico")
    print("Готово ->", OUT)
