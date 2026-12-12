"""Draw the LINE rich menu image (the always-visible buttons under the chat). Run: python3 linebot/make_richmenu.py

Writes linebot/richmenu.png at LINE's full size, 2500 x 1686: four big cards, two by two. Uses the site's Thai font
and colours. The cards line up with the tap areas in richmenu.py and with the number shortcuts 1-4.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
FONT = HERE.parent / 'og'
W, H = 2500, 1686
COLS, ROWS = 2, 2
BG, SURFACE, INK, GREEN, GOLD, LINE = '#F6F1E7', '#FFFDF8', '#1D261E', '#2E5B3A', '#A87A30', '#E2D8C6'

CARDS = [  # (number, title, subtitle, filled), left to right, top to bottom
    ('1', 'ราคาข้าว', 'ข้าวเปลือกล่าสุด กรมการค้าภายใน', True),
    ('2', 'เลือกพันธุ์', 'เลือกพันธุ์ข้าวที่รับทุกเช้า', False),
    ('3', 'ราคาปุ๋ย', 'ปุ๋ยเคมี 8 สูตรหลัก', True),
    ('4', 'rice.ag', 'กราฟและราคาย้อนหลัง', False),
]


def font(size, bold=True):
    return ImageFont.truetype(str(FONT / f'plex-sans-thai-{700 if bold else 500}.ttf'), size,
                              layout_engine=ImageFont.Layout.RAQM)


def fit(draw, text, max_w, size, bold=True, min_size=40):
    while size > min_size and draw.textlength(text, font=font(size, bold)) > max_w:
        size -= 4
    return font(size, bold)


def main():
    img = Image.new('RGB', (W, H), BG)
    d = ImageDraw.Draw(img)
    cw, ch = W / COLS, H / ROWS
    pad = 36
    for i, (num, title, sub, filled) in enumerate(CARDS):
        c, r_ = i % COLS, i // COLS
        x0, x1 = round(c * cw) + pad, round((c + 1) * cw) - pad
        y0, y1 = round(r_ * ch) + pad, round((r_ + 1) * ch) - pad
        d.rounded_rectangle((x0, y0, x1, y1), radius=56, fill=GREEN if filled else SURFACE,
                            outline=None if filled else LINE, width=6)
        fg = SURFACE if filled else GREEN
        cx = (x0 + x1) / 2
        # number badge
        r = 92
        cy = y0 + 215
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=GOLD)
        d.text((cx, cy), num, font=font(130), fill=SURFACE, anchor='mm')
        # title and subtitle
        d.text((cx, y0 + 460), title, font=fit(d, title, x1 - x0 - 80, 150), fill=fg, anchor='mm')
        d.text((cx, y0 + 630), sub, font=fit(d, sub, x1 - x0 - 80, 72, bold=False), fill=SURFACE if filled else INK,
               anchor='mm')
    out = HERE / 'richmenu.png'
    img.save(out)
    print(out, out.stat().st_size, 'bytes')


if __name__ == '__main__':
    main()
