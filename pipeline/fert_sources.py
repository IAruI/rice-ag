#!/usr/bin/env python3
"""Official Thai fertilizer prices that update every month (Dec 2026).

OAE   Office of Agricultural Economics (สำนักงานเศรษฐกิจการเกษตร), Ministry of Agriculture and Cooperatives:
      "ตารางราคาขายส่งกรุงเทพฯ ปุ๋ยเคมีสูตรที่สำคัญ", Bangkok wholesale prices of the 8 main formulas, baht per tonne,
      one figure per month, collected from fertilizer businesses. Posted around the third week of the next month.
      The page (oae.go.th/home/article/469) is filled from a JSON feed whose "detail" is the hand-edited HTML table.
      Earlier years move to a linked PDF; --backfill reads those once (needs pdftotext).
MOC   Ministry of Commerce trade statistics open-data API: monthly imports by HS code with tonnes and baht, so a
      landed (CIF) cost per tonne. Released after the 20th of the next month. Urea, potash and ammonium sulfate only:
      DAP's code (3105.30) carries a few specialty tonnes a month, not the bulk trade, so it isn't used.

Stores: data/raw/fert_oae.json {"series": {npk: {YYYY-MM-01: baht_per_tonne}}, "published": ..., "status": ...}
        data/raw/fert_moc.json {"series": {key: {YYYY-MM-01: {"t": tonnes, "thb_t": .., "usd_t": ..}}}, "status": ...}
"""
import datetime as dt
import re
import subprocess
import tempfile

from bs4 import BeautifulSoup

OAE_API = 'https://oae.go.th/api/v1/article/469'
OAE_PAGE = 'https://oae.go.th/home/article/469'
OAE_FORMULAS = ['46-0-0', '16-20-0', '16-16-8', '15-15-15', '13-13-21', '18-46-0', '0-0-60', '21-0-0']
TH_MONTHS = ['ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.', 'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.']
NPK = re.compile(r'\d{1,2}-\d{1,2}-\d{1,2}')
PRICE_RANGE = (3000, 80000)        # baht per tonne; anything outside is a misread, not a price

MOC_API = 'https://tradereport.moc.go.th/api/importharmonizecountries'
MOC_PAGE = 'https://tradereport.moc.go.th/opendata/importharmonizecountries'
MOC_HS = {'urea': ('310210', '46-0-0'), 'kcl': ('310420', '0-0-60'), 'as': ('310221', '21-0-0')}
MOC_MIN_T = 500                    # a month with fewer tonnes than this is not the bulk trade
MOC_FROM = (2024, 1)


def num(s):
    s = (s or '').replace(',', '').strip()
    try:
        return float(s)
    except ValueError:
        return None


def be_year(s):
    m = re.search(r'25\d\d', s or '')
    return int(m.group(0)) - 543 if m else None


def check_rows(out):
    """Every formula, every month: a price in range, and no month-to-month jump a real market wouldn't make."""
    if len(out) < 6:
        raise ValueError(f'OAE table: only {len(out)} formulas found ({", ".join(out)})')
    for npk, pts in out.items():
        prev = None
        for d in sorted(pts):
            v = pts[d]
            if not PRICE_RANGE[0] <= v <= PRICE_RANGE[1]:
                raise ValueError(f'OAE {npk} {d}: {v} baht/t is outside {PRICE_RANGE}')
            if prev and not 0.6 <= v / prev <= 1.6:
                raise ValueError(f'OAE {npk} {d}: {v} after {prev} is not a believable monthly move')
            prev = v
    return out


def parse_oae_html(detail):
    """{npk: {YYYY-MM-01: baht/t}} from the article's HTML. The table is nested, so rows repeat: first one wins."""
    soup = BeautifulSoup(detail, 'html.parser')
    text = soup.get_text(' ', strip=True)
    if 'ราคาขายส่งกรุงเทพฯ' not in text or 'ปุ๋ยเคมี' not in text or 'บาท/ตัน' not in text:
        raise ValueError('OAE page no longer has the "Bangkok wholesale fertilizer, baht/tonne" table')
    year, months, out = None, None, {}
    for tr in soup.find_all('tr'):
        cells = [c.get_text(' ', strip=True) for c in tr.find_all(['td', 'th'], recursive=False)]
        if not cells:
            continue
        if cells[0].startswith('สูตรปุ๋ย'):
            year = be_year(' '.join(cells[1:]))
        elif cells[0] == TH_MONTHS[0]:
            months = cells
            if months[:12] != TH_MONTHS:
                raise ValueError(f'OAE month header changed: {months[:12]}')
        elif NPK.fullmatch(cells[0]) and year and months and cells[0] not in out:
            vals = cells[1:13]
            out[cells[0]] = {f'{year}-{i + 1:02d}-01': v for i, c in enumerate(vals) if (v := num(c))}
        elif cells[0].startswith('อัตราแลกเปลี่ยน'):
            break   # the exchange-rate row closes the fertilizer table; later tables are seed statistics
    if not year:
        raise ValueError('OAE table: no year in the header')
    return year, check_rows({k: v for k, v in out.items() if v})


def parse_oae_text(text):
    """Same table from `pdftotext -layout` of a history PDF (one table per year)."""
    out, year = {}, None
    for line in text.splitlines():
        s = line.strip()
        if re.fullmatch(r'25\d\d', s):
            year = be_year(s)
            continue
        m = re.match(r'(\d{1,2}-\d{1,2}-\d{1,2})\s+(.*)', s)
        if m and year:
            cells = m.group(2).split()
            if len(cells) < 15:   # a year still in progress: months not yet filled are simply absent
                continue
            pts = {f'{year}-{i + 1:02d}-01': v for i, c in enumerate(cells[:12]) if (v := num(c))}
            out.setdefault(m.group(1), {}).update(pts)
    return check_rows(out)


def fetch_oae(store, get, backfill=False):
    j = get(OAE_API).json()
    item = (j.get('data') or {}).get('items', [{}])[0]
    year, rows = parse_oae_html(item.get('detail') or '')
    s = store.setdefault('series', {})
    n = 0
    for npk, pts in rows.items():
        for d, v in pts.items():
            if s.setdefault(npk, {}).get(d) != v:
                s[npk][d] = v
                n += 1
    store['published'] = (item.get('date') or '')[:10] or None
    if backfill:   # earlier years: the linked "ข้อมูลย้อนหลัง" PDF
        for url in re.findall(r'href="([^"]+\.pdf)"', item.get('detail') or ''):
            with tempfile.NamedTemporaryFile(suffix='.pdf') as f:
                f.write(get(url.replace('http://', 'https://')).content)
                f.flush()
                text = subprocess.run(['pdftotext', '-layout', f.name, '-'], capture_output=True, text=True, check=True).stdout
            for npk, pts in parse_oae_text(text).items():
                for d, v in pts.items():
                    if d[:4] != str(year) and s.setdefault(npk, {}).get(d) is None:   # the live table wins for its year
                        s[npk][d] = v
                        n += 1
    return n


def moc_month(get, hs, y, m):
    """(tonnes, baht, usd) imported under an HS code in a month, summed over the top 10 source countries
    (the API's maximum; for these products they carry nearly all of it). None if the month isn't released yet."""
    rows = get(MOC_API, params={'year': y, 'month': m, 'hs_code': hs, 'limit': 10}).json()
    if not isinstance(rows, list):
        raise ValueError(f'MOC API returned {type(rows).__name__}, not a list')
    kg = sum(num(r.get('quantity')) or 0 for r in rows)
    if kg <= 0:
        return None
    return kg / 1000, sum(num(r.get('value_baht')) or 0 for r in rows), sum(num(r.get('value_usd')) or 0 for r in rows)


def fetch_moc(store, get, backfill=False, today=None):
    today = today or dt.date.today()
    s = store.setdefault('series', {})
    months, (y, m) = [], ((MOC_FROM if backfill or not s else ((today.year * 12 + today.month - 5) // 12, (today.year * 12 + today.month - 5) % 12 + 1)))
    while (y, m) < (today.year, today.month):
        months.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    n = got = 0
    for key, (hs, _) in MOC_HS.items():
        for y, m in months:
            r = moc_month(get, hs, y, m)
            if not r:
                continue
            t, thb, usd = r
            if t < MOC_MIN_T:
                continue
            rec = dict(t=round(t), thb_t=round(thb / t), usd_t=round(usd / t, 1))
            if not 2000 <= rec['thb_t'] <= 60000:
                raise ValueError(f'MOC {key} {y}-{m:02d}: {rec["thb_t"]} baht/t is not a fertilizer price')
            got += 1
            d = f'{y}-{m:02d}-01'
            if s.setdefault(key, {}).get(d) != rec:
                s[key][d] = rec
                n += 1
    if months and not got:
        raise ValueError('MOC API: no released month with imports for any product')
    return n
