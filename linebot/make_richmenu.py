"""Draw the LINE rich menu image (the always-visible buttons under the chat). Run: python3 linebot/make_richmenu.py

Writes linebot/richmenu.png at LINE's compact size, 2500 x 843. Uses the site's Thai font and colours.
The three cards line up with the tap areas in richmenu.py and with the number shortcuts 1, 2, 3.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
FONT = HERE.parent / 'og'
W, H = 2500, 843
BG, SURFACE, INK, GREEN, GOLD, LINE = '#F6F1E7', '#FFFDF8', '#1D261E', '#2E5B3A', '#A87A30', '#E2D8C6'

CARDS = [  # (number, title, subtitle, filled)
    ('1', 'ราคาล่าสุด', 'ราคาข้าวเปลือก กรมการค้าภายใน', True),
    ('2', 'เลือกพันธุ์', 'เปลี่ยนพันธุ์ที่รับทุกเช้า', False),
    ('3', 'rice.ag', 'กราฟและราคาย้อนหลัง', False),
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
    third = W / 3
    pad = 36
    for i, (num, title, sub, filled) in enumerate(CARDS):
        x0, x1 = round(i * third) + pad, round((i + 1) * third) - pad
        y0, y1 = pad, H - pad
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
        d.text((cx, y0 + 460), title, font=fit(d, title, x1 - x0 - 80, 140), fill=fg, anchor='mm')
        d.text((cx, y0 + 620), sub, font=fit(d, sub, x1 - x0 - 80, 62, bold=False), fill=SURFACE if filled else INK,
               anchor='mm')
    out = HERE / 'richmenu.png'
    img.save(out)
    print(out, out.stat().st_size, 'bytes')


if __name__ == '__main__':
    main()
