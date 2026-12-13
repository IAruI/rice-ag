"""Draw the LINE rich menu image (the always-visible buttons under the chat). Run: python3 linebot/make_richmenu.py

Writes linebot/richmenu.png at LINE's full size, 2500 x 1686: four forest-green cards, two by two, each with a gold
icon, a white title and a one-line note. Icons are masks in linebot/icons/ (white + alpha, recoloured here); text is
Anuphan, the site's heading font (og/anuphan-*.ttf, OFL). The cards line up with the tap areas in richmenu.py,
which split the image exactly in half each way.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
FONT = HERE.parent / 'og'
ICONS = HERE / 'icons'
W, H = 2500, 1686
COLS, ROWS = 2, 2
MARGIN, GAP, RADIUS = 50, 50, 64       # the gap sits on the half-way lines, where the tap areas meet
BG, CARD, GOLD, TITLE, NOTE = '#F5F0E4', '#295834', '#D1A34F', '#FFFFFF', '#EDE7D6'

CARDS = [  # (icon, title, note), left to right, top to bottom; same order as the actions in richmenu.py
    ('rice', 'ราคาข้าว', 'ข้าวเปลือกล่าสุด กรมการค้าภายใน'),
    ('list', 'เลือกพันธุ์', 'เลือกพันธุ์ข้าวที่รับทุกเช้า'),
    ('sack', 'ราคาปุ๋ย', 'ปุ๋ยเคมี 8 สูตรหลัก'),
    ('chart', 'rice.ag', 'กราฟและราคาย้อนหลัง'),
]


def font(size, weight=700):
    return ImageFont.truetype(str(FONT / f'anuphan-{weight}.ttf'), size, layout_engine=ImageFont.Layout.RAQM)


def fit(draw, text, max_w, size, weight=700, min_size=40):
    while size > min_size and draw.textlength(text, font=font(size, weight)) > max_w:
        size -= 4
    return font(size, weight)


def icon(name, box_h):
    """The icon mask, scaled to box_h tall, painted gold."""
    mask = Image.open(ICONS / f'{name}.png').getchannel('A')
    w = round(mask.width * box_h / mask.height)
    mask = mask.resize((w, box_h), Image.LANCZOS)
    tile = Image.new('RGBA', mask.size, GOLD)
    tile.putalpha(mask)
    return tile


def main():
    img = Image.new('RGB', (W, H), BG)
    d = ImageDraw.Draw(img)
    cw = (W - 2 * MARGIN - (COLS - 1) * GAP) / COLS
    ch = (H - 2 * MARGIN - (ROWS - 1) * GAP) / ROWS
    for i, (ic, title, note) in enumerate(CARDS):
        c, r = i % COLS, i // COLS
        x0 = round(MARGIN + c * (cw + GAP)); x1 = round(x0 + cw)
        y0 = round(MARGIN + r * (ch + GAP)); y1 = round(y0 + ch)
        d.rounded_rectangle((x0, y0, x1, y1), radius=RADIUS, fill=CARD)
        cx = (x0 + x1) / 2
        tile = icon(ic, 330)
        img.paste(tile, (round(cx - tile.width / 2), y0 + 64), tile)
        d.text((cx, y0 + 520), title, font=fit(d, title, x1 - x0 - 120, 156), fill=TITLE, anchor='mm')
        d.text((cx, y0 + 668), note, font=fit(d, note, x1 - x0 - 120, 78, weight=600), fill=NOTE, anchor='mm')
    out = HERE / 'richmenu.png'
    img.save(out, optimize=True)
    print(out, out.stat().st_size, 'bytes')


if __name__ == '__main__':
    main()
