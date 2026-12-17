#!/usr/bin/env python3
"""Daily rice price pull for rice.ag/prices.

Run:  python3 pipeline/fetch_prices.py            (normal daily run)
      python3 pipeline/fetch_prices.py --backfill (re-pull full history)

Each source writes into data/raw/<source>.json, merging new points into what is
already stored, so a failed or partial run never deletes history. After the pulls,
assemble() builds src/static/data/prices.json (what the page reads) and
src/static/data/prices.csv (download). Every source's last success / last error is
recorded in the JSON so the page can show stale data honestly.
"""
import argparse, csv, datetime as dt, io, json, re, sys, time, traceback
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / 'data' / 'raw'
OUT = ROOT / 'src' / 'static' / 'data'
UA = {'User-Agent': 'rice.ag price tracker (+https://rice.ag/prices/)'}
TODAY = dt.date.today()

sys.path.insert(0, str(Path(__file__).parent))
from catalog import SOURCES, SERIES, GROUPS  # noqa: E402


# ---------------------------------------------------------------- storage
def load_raw(src):
    p = RAW / f'{src}.json'
    if p.exists():
        return json.loads(p.read_text(encoding='utf-8'))
    return {'series': {}, 'status': {}}


def save_raw(src, store):
    RAW.mkdir(parents=True, exist_ok=True)
    for k in store['series']:
        store['series'][k] = dict(sorted(store['series'][k].items()))
    (RAW / f'{src}.json').write_text(json.dumps(store, ensure_ascii=False, indent=0, sort_keys=True), encoding='utf-8')


# Known errors in source data, dropped when series are built (a re-fetch can't bring them back).
# (source, raw id) -> [(first ISO date, last ISO date)]
BAD_POINTS = {
    # DIT milled Hom Mali 100% grade 1: 20,750 baht/t on 10-15 Nov 2022 between 32,350 and 30,050;
    # a posting error (close to the RD6 glutinous price that week), not a market move
    ('dit', 'R11029'): [('2022-11-10', '2022-11-15')],
}


def merge(store, sid, points):
    """points: iterable of (iso_date, value). Returns number of new or changed points."""
    s = store['series'].setdefault(sid, {})
    n = 0
    for d, v in points:
        if v is None:
            continue
        v = round(float(v), 4)
        if s.get(d) != v:
            s[d] = v
            n += 1
    return n


def get(url, **kw):
    """GET with retries on network errors and 5xx; a 4xx (e.g. a year page that doesn't exist) fails at once."""
    for attempt in range(3):
        try:
            r = requests.get(url, headers=UA, timeout=60, **kw)
            r.raise_for_status()
            return r
        except requests.HTTPError as e:
            status = getattr(e.response, 'status_code', 0) or 0
            if status < 500 or attempt == 2:
                raise
        except (requests.ConnectionError, requests.Timeout):
            if attempt == 2:
                raise
        time.sleep(5 * (attempt + 1))


def num(s):
    s = (s or '').strip().replace(',', '')
    try:
        return float(s)
    except ValueError:
        return None


def sane_usd(v, lo=80, hi=4000):
    if v is None or not (lo <= v <= hi):
        raise ValueError(f'value {v} outside sane USD/t range {lo}-{hi}; source layout may have changed')
    return v


# ---------------------------------------------------------------- TREA
TREA = 'http://www.thairiceexporters.or.th'
# Row order of the weekly table on price_eng.html. The grade names there are an image,
# so rows are mapped by position. The table opens with one "Hom Mali Premium (crop year)" row
# per crop being quoted (2 most of the year, 3 when a new crop arrives, e.g. Nov 2026), then
# these fixed rows. If the fixed part changes we stop rather than guess.
TREA_FIXED_ROWS = ['hm_brk_a1s', 'jasmine', 'w100b', 'w5', 'w25', 'a1s', 'glu10', 'pb_prem', 'pb100']
MONTHS = {m: i + 1 for i, m in enumerate(['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'])}


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')


def trea_weekly_rows(hdr, n):
    """Price rows under the weekly header: the last n cells of each row, blanks allowed (a crop not yet/no longer quoted)."""
    rows = []
    for tr in hdr.find_all_next('tr'):
        txt = tr.get_text(' ', strip=True)
        if txt.startswith('Item') or 'Exchange Rates' in txt:
            break
        vals = [c.get_text(' ', strip=True) for c in tr.find_all(['td', 'th'], recursive=False)][-n:]
        if len(vals) == n and all(re.fullmatch(r'[\d,]+(\.\d+)?|NQ|-|', v) for v in vals) and any(num(v) for v in vals):
            rows.append([num(v) for v in vals])
    return rows


def trea_map_rows(rows):
    """[(series key, values per date)]. Hom Mali premium crop rows come first, oldest crop first;
    hm_prem_new is the newest crop with a quote that week, hm_prem_old the crop before it."""
    k = len(rows) - len(TREA_FIXED_ROWS)
    if not 1 <= k <= 4:
        raise ValueError(f'TREA weekly table has {len(rows)} price rows, expected {len(TREA_FIXED_ROWS) + 1}-{len(TREA_FIXED_ROWS) + 4}')
    crops, out = rows[:k], []
    # rows are matched by position only, so check the price levels fit before trusting it:
    # Hom Mali premium well above Hom Mali broken, jasmine above white 5%, glutinous well above white 5%
    hi = lambda r: max(v for v in r if v is not None)
    f = rows[k:]
    if not (all(hi(c) > 1.5 * hi(f[0]) for c in crops) and hi(f[1]) > hi(f[3]) and hi(f[6]) > 1.3 * hi(f[3])):
        raise ValueError(f'TREA weekly table has {len(rows)} price rows but the price levels do not fit the expected row order')
    newest, older = [], []
    for j in range(len(rows[0])):
        q = [c[j] for c in crops if c[j] is not None]
        newest.append(q[-1] if q else None)
        older.append(q[-2] if len(q) > 1 else None)
    out += [('hm_prem_new', newest), ('hm_prem_old', older)]
    return out + list(zip(TREA_FIXED_ROWS, rows[k:]))


def fetch_trea(store, backfill):
    added = 0
    # weekly quotes (last 5 Wednesdays)
    soup = BeautifulSoup(get(f'{TREA}/price_eng.html').content, 'html.parser')
    hdr = None
    for tr in soup.find_all('tr'):
        cells = [c.get_text(' ', strip=True) for c in tr.find_all(['td', 'th'], recursive=False)]
        if cells and cells[0] == 'Item' and any(re.match(r'\d{1,2} [A-Z][a-z]{2} \d{4}$', c) for c in cells[1:]):
            hdr = tr
            break
    if hdr is None:
        raise ValueError('TREA weekly table header not found')
    dates = [dt.datetime.strptime(c.get_text(' ', strip=True), '%d %b %Y').date().isoformat()
             for c in hdr.find_all(['td', 'th'], recursive=False)[1:]]
    rows = trea_weekly_rows(hdr, len(dates))
    for key, vals in trea_map_rows(rows):
        added += merge(store, f'w:{key}', [(d, sane_usd(v)) for d, v in zip(dates, vals) if v is not None])

    # monthly averages archive (labelled text tables from 2018 on)
    years = range(2018, TODAY.year + 1) if backfill else range(TODAY.year - 1, TODAY.year + 1)
    for y in years:
        try:
            r = get(f'{TREA}/database/AVG%20prices%20{y}.html')
        except requests.HTTPError:
            continue
        soup = BeautifulSoup(r.content, 'html.parser')
        for tr in soup.find_all('tr'):
            cells = [c.get_text(' ', strip=True) for c in tr.find_all(['td', 'th'], recursive=False)]
            if len(cells) < 13 or not cells[0] or cells[0] == 'Item' or cells[0].startswith(('Remark', 'Last updated')):
                continue
            label = re.sub(r'\s+', ' ', cells[0])
            pts = []
            for m in range(12):
                v = num(cells[1 + m])
                if v is not None:
                    pts.append((f'{y}-{m + 1:02d}-01', sane_usd(v)))
            added += merge(store, f'm:{slug(label)}', pts)
    # Hom Mali rows are split by crop year; keep the newest crop that has a price each month.
    for kind in ('premium-quality', '100'):
        best = {}
        for sid, pts in store['series'].items():
            m = re.match(rf'm:thai-hom-mali-rice-{kind}-crop-(\d{{4}})-\d\d$', sid)
            if m:
                for d, v in pts.items():
                    if d not in best or int(m.group(1)) > best[d][0]:
                        best[d] = (int(m.group(1)), v)
        added += merge(store, f'm:hom-mali-{kind}-latest-crop', [(d, v) for d, (_, v) in best.items()])
    return added


# ---------------------------------------------------------------- FAO FPMA
FPMA = 'https://fpma.fao.org/giews/v4/global/price_module/api/v1'


def fetch_fao(store, backfill):
    added = 0
    for uuid in SOURCES['fao']['series']:
        j = get(f'{FPMA}/FpmaSeriePrice/{uuid}/').json()
        by = {'weekly': [], 'monthly': []}
        for p in j.get('datapoints', []):
            v = p.get('price_value_dollar') or p.get('price_value')
            if v is not None and float(v) > 0 and p.get('periodicity') in by:  # 0 = unquoted month
                by[p['periodicity']].append((p['date'][:10], sane_usd(float(v))))
        for per, pts in by.items():
            if pts:
                added += merge(store, f'{per[0]}:{uuid}', pts)
    return added


# ---------------------------------------------------------------- World Bank Pink Sheet
WB_PAGE = 'https://www.worldbank.org/en/research/commodity-markets'
WB_FALLBACK = ('https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/'
               'related/CMO-Historical-Data-Monthly.xlsx')


def fetch_wb(store, backfill):
    import openpyxl
    url = WB_FALLBACK
    try:
        m = re.search(r'href="([^"]+CMO-Historical-Data-Monthly\.xlsx)"', get(WB_PAGE).text)
        if m:
            url = m.group(1)
    except requests.RequestException:
        pass
    wb = openpyxl.load_workbook(io.BytesIO(get(url).content), read_only=True, data_only=True)
    rows = list(wb['Monthly Prices'].iter_rows(values_only=True))
    hi = next(i for i, r in enumerate(rows) if r and any(isinstance(c, str) and c.startswith('Rice, Thai 5') for c in r))
    cols = {i: c.strip() for i, c in enumerate(rows[hi]) if isinstance(c, str) and c.startswith('Rice')}
    if not cols:
        raise ValueError('no rice columns in Pink Sheet')
    added = 0
    for i, name in cols.items():
        pts = []
        for r in rows[hi + 2:]:
            if not r or not isinstance(r[0], str) or not re.fullmatch(r'\d{4}M\d\d', r[0]):
                continue
            if isinstance(r[i], (int, float)) and r[i] > 0:  # the Pink Sheet uses 0 for some missing months
                pts.append((f'{r[0][:4]}-{r[0][5:]}-01', sane_usd(float(r[i]), lo=30)))
        added += merge(store, slug(name), pts)
    return added


# ---------------------------------------------------------------- Thai DIT (domestic, THB)
DIT = 'https://pricelist.dit.go.th/main_price.php?seltime=day'
TH_MONTHS = {m: i + 1 for i, m in enumerate(['ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.', 'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.'])}


def th_date(s):
    d, m, y = s.split()
    return dt.date(int(y) - 543, TH_MONTHS[m], int(d)).isoformat()


def be(d):
    return f'{d.day:02d}/{d.month:02d}/{d.year + 543}'


def fetch_dit(store, backfill):
    added = 0
    for code, meta in SOURCES['dit']['series'].items():
        have = store['series'].get(code)
        start = dt.date(2015, 1, 1) if backfill or not have else dt.date.fromisoformat(max(have)) - dt.timedelta(days=21)
        r = requests.post(DIT, headers=UA, timeout=90, data={
            'day1': be(start), 'day2': be(TODAY), 'protype': '2', 'progroup': meta['group'],
            'proname': code, 'seltime': 'day'})
        r.raise_for_status()
        soup = BeautifulSoup(r.content, 'html.parser')
        h2 = next((h.get_text(' ', strip=True) for h in soup.find_all('h2') if 'สินค้า' in h.get_text()), '')
        if 'บาท/ตัน' in h2:
            factor = 1
        elif 'บาท/100 กก' in h2:
            factor = 10
        else:
            raise ValueError(f'DIT {code}: unknown unit in "{h2[-40:]}"')
        pts = []
        for tr in soup.find_all('tr'):
            tds = [td.get_text(' ', strip=True) for td in tr.find_all('td')]
            if len(tds) == 3 and re.match(r'\d{1,2} \S+ \d{4}$', tds[0]):
                v = num(tds[2])
                if v:
                    thb_t = v * factor
                    if not 2000 <= thb_t <= 150000:
                        raise ValueError(f'DIT {code}: {thb_t} THB/t looks wrong')
                    pts.append((th_date(tds[0]), thb_t))
        added += merge(store, code, pts)
    return added


# ---------------------------------------------------------------- USDA ERS Rice Yearbook
USDA_PAGE = 'https://www.ers.usda.gov/data-products/rice-yearbook'
USDA_CSV = 'export-prices-for-thailand-vietnam-india-and-pakistan.csv'
MONTHS_LONG = {m: i + 1 for i, m in enumerate(['january', 'february', 'march', 'april', 'may', 'june', 'july',
                                                 'august', 'september', 'october', 'november', 'december'])}


def fetch_usda(store, backfill):
    """Monthly FOB quotes, Thailand from 1985, Viet Nam / India / Pakistan from 1997.
    YEAR is the marketing year starting in August: Aug-Dec are in YEAR, Jan-Jul in YEAR+1."""
    m = re.search(r'href="([^"]*' + re.escape(USDA_CSV) + r'[^"]*)"', get(USDA_PAGE).text)
    if not m:
        raise ValueError('USDA export price CSV link not found on the Rice Yearbook page')
    url = requests.compat.urljoin(USDA_PAGE, m.group(1).replace('&amp;', '&'))
    rows = list(csv.DictReader(io.StringIO(get(url).content.decode('utf-8-sig'))))
    if not rows or 'CLASS_DESCRIPTION' not in rows[0]:
        raise ValueError('USDA CSV layout changed')
    by = {}
    for r in rows:
        mon = MONTHS_LONG.get(r['REFERENCE_PERIOD_DESCRIPTION'].strip().lower())
        v = num(r['VALUE'])
        if not mon or not v or v <= 0 or 'DOLLARS PER METRIC TON' not in r['UNIT_DESCRIPTION'].upper():
            continue
        y = int(r['YEAR']) + (1 if mon < 8 else 0)
        sid = f"{slug(r['LOCATION_DESCRIPTION'])}:{slug(r['CLASS_DESCRIPTION'])}"
        by.setdefault(sid, []).append((f'{y}-{mon:02d}-01', sane_usd(v, lo=50)))
    if len(by) < 10:
        raise ValueError(f'only {len(by)} USDA series found')
    return sum(merge(store, sid, pts) for sid, pts in by.items())


# ---------------------------------------------------------------- USDA ERS Rice Outlook (monthly)
# Each month's Rice Outlook comes with an Excel file of tables. Table 10 has monthly FOB quotes for the US, Thailand and
# Viet Nam, including Thai 15% brokens, which no other official source updates monthly. The newest report is found
# through the ERS publications API, then its "rice-outlook-monthly-tables" file.
ERS = 'https://www.ers.usda.gov'
MON3 = {m: i + 1 for i, m in enumerate(['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'])}


def parse_ers_quotes(rows):
    """{column slug: [(iso month, USD/t)]} from Table 10's rows (lists of cell values)."""
    head = next((i for i, r in enumerate(rows) if any(isinstance(c, str) and re.fullmatch(r'15%\s*brokens', c.strip()) for c in r)), None)
    if head is None:
        raise ValueError('ERS price-quotes table: no "15% brokens" column (layout changed?)')
    cols = {j: slug(re.sub(r'\s+', ' ', c.strip())) for j, c in enumerate(rows[head]) if j and isinstance(c, str) and c.strip()}
    out = {}
    for r in rows[head + 1:]:
        m = re.fullmatch(r'([A-Za-z]{3})[a-z]*\.?\s+(\d{4})', str(r[0] or '').strip())
        if not m or m.group(1).lower() not in MON3:
            continue    # market-year averages and notes
        d = f'{m.group(2)}-{MON3[m.group(1).lower()]:02d}-01'
        for j, k in cols.items():
            v = r[j] if j < len(r) else None
            if isinstance(v, (int, float)):
                out.setdefault(k, []).append((d, sane_usd(v, 150, 3000)))
    t15, t25 = dict(out.get('15-brokens', [])), dict(out.get('25-brokens', []))
    last = max(t15) if t15 else None
    if not last or last not in t25 or not 0.95 <= t15[last] / t25[last] <= 1.2:
        raise ValueError(f'ERS Thai 15% vs 25% do not fit ({last}: {t15.get(last)} vs {t25.get(last)}); columns may have moved')
    return out


def fetch_ers(store, backfill):
    rows = get(f'{ERS}/api/publications/v1.0', params={'series': 'RCS'}).json().get('rows') or []
    rows = [r for r in rows if str(r.get('title', '')).startswith('Rice Outlook') and r.get('url')]
    if not rows:
        raise ValueError('no Rice Outlook reports in the ERS publications API')
    pub = max(rows, key=lambda r: r.get('releaseDate', ''))
    page = get(requests.compat.urljoin(ERS, pub['url'])).text
    m = re.search(r'href="([^"]*rice-outlook-monthly-tables[^"]*\.xlsx[^"]*)"', page)
    if not m:
        raise ValueError(f"no monthly tables file on {pub['url']} ({pub.get('title')})")
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(get(requests.compat.urljoin(ERS, m.group(1).replace('&amp;', '&'))).content),
                                read_only=True, data_only=True)
    ws = next((w for w in wb.worksheets if 'price quotes' in str(next(w.iter_rows(max_row=1, values_only=True))[0] or '').lower()), None)
    if ws is None:
        raise ValueError('no "price quotes" sheet in the Rice Outlook tables')
    q = parse_ers_quotes([list(r) for r in ws.iter_rows(values_only=True)])
    return sum(merge(store, f'q:{k}', pts) for k, pts in q.items())


# ---------------------------------------------------------------- FX (ECB via frankfurter)
FX_FROM = 1999  # first year of ECB THB reference rates; needed to show older Thai export prices in baht


def fetch_fx(store, backfill):
    have = store['series'].get('THB', {})
    years_have = {d[:4] for d in have}
    recent = {TODAY.year, TODAY.year - 1 if TODAY.month == 1 else TODAY.year}
    years = [y for y in range(FX_FROM, TODAY.year + 1) if backfill or str(y) not in years_have or y in recent]
    added = 0
    for y in years:
        j = get(f'https://api.frankfurter.dev/v1/{y}-01-01..{min(dt.date(y, 12, 31), TODAY)}',
                params={'base': 'USD', 'symbols': 'THB'}).json()
        added += merge(store, 'THB', [(d, r['THB']) for d, r in j.get('rates', {}).items()])
    # before ECB's THB rates start (1999): Fed monthly averages from 1981, World Bank annual averages from 1960
    t = get('https://fred.stlouisfed.org/graph/fredgraph.csv', params={'id': 'EXTHUS'}).text
    added += merge(store, 'THB_monthly', [(r['observation_date'], num(r['EXTHUS'])) for r in csv.DictReader(io.StringIO(t))
                                         if num(r.get('EXTHUS'))])
    j = get('https://api.worldbank.org/v2/country/THA/indicator/PA.NUS.FCRF', params={'format': 'json', 'per_page': 200}).json()
    added += merge(store, 'THB_annual', [(f"{p['date']}-01-01", p['value']) for p in j[1] if p.get('value')])
    return added


# ---------------------------------------------------------------- Vietnam Food Association
# VFA posts "Giá gạo xuất khẩu của các nước trên thế giới ngày dd/mm/yyyy" most working days: a table of FOB
# export quotes by country (low and high, USD per tonne) that it credits to Oryza. One post per date.
VFA_LIST = 'https://vietfood.org.vn/thi-truong/gia-xuat-khau/'
VFA_POST = re.compile(r'https://vietfood\.org\.vn/gia-gao-xuat-khau-cua-cac-nuoc-tren-the-gioi-ngay-(\d{1,2})-(\d{1,2})-(\d{4})/')
VFA_COUNTRY = {'viet nam': 'vn', 'thai lan': 'th', 'an do': 'in', 'pakistan': 'pk', 'mien dien': 'mm', 'my': 'us',
               'campuchia': 'kh', 'brazil': 'br', 'uruguay': 'uy'}


def vfa_slug(s):
    import unicodedata
    s = unicodedata.normalize('NFKD', s.replace('đ', 'd').replace('Đ', 'D'))
    s = ''.join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-')


# VFA's tables spell a few grades more than one way from post to post ("STXĐ"/"SXTĐ" for Sortex, "loại B"/"B");
# fold them so each grade stays one series.
VFA_GRADE_FIX = [('sxtd', 'stxd'), ('100-broken-stxd', '100-tam-stxd'), ('gao-trang-100-loai-b', 'gao-trang-100-b'),
                 ('calrose-4-tam', 'calrose-4'), ('15-tam-dong-bao', '15-tam-sacked')]


def vfa_grade(s):
    g = vfa_slug(s)
    for a, b in VFA_GRADE_FIX:
        g = g.replace(a, b)
    return g


def vfa_num(s):
    s = (s or '').strip()
    if not re.fullmatch(r'\d{1,2}[.,]\d{3}|\d{2,4}', s):   # "1.056" is 1,056 (Vietnamese thousands separator)
        return None
    return float(re.sub(r'[.,]', '', s))


def parse_vfa_post(page):
    """{series id: midpoint USD/t} from one VFA daily post. Series id is country:grade, e.g. 'vn:jasmine', 'in:5-tam'."""
    soup = BeautifulSoup(page, 'html.parser')
    out = {}
    for table in soup.find_all('table'):
        rows = [[td.get_text(' ', strip=True) for td in tr.find_all(['td', 'th'])] for tr in table.find_all('tr')]
        if not any('loai gao' in vfa_slug(' '.join(r)).replace('-', ' ') for r in rows[:3]):
            continue
        country = None
        for cells in rows:
            if len(cells) == 4 and vfa_num(cells[2]) and vfa_num(cells[3]):
                country, cells = vfa_slug(cells[0]).replace('-', ' '), cells[1:]
            elif not (len(cells) == 3 and vfa_num(cells[1]) and vfa_num(cells[2])):
                continue
            if not country:
                continue
            lo, hi = vfa_num(cells[1]), vfa_num(cells[2])
            mid = (lo + hi) / 2
            if lo > 0 and hi > 0 and max(lo, hi) / min(lo, hi) < 1.2:   # a range, not two unrelated numbers
                out[f"{VFA_COUNTRY.get(country, vfa_slug(country))}:{vfa_grade(cells[0])}"] = sane_usd(mid, 150, 3000)
        if out:
            return out
    return out


def fetch_vfa(store, backfill):
    """New daily posts from the listing pages; a backfill walks back through the archive (about two years)."""
    have = {d for s in store['series'].values() for d in s}
    added, posts, pages = 0, {}, (60 if backfill else 2)
    for p in range(1, pages + 1):
        url = VFA_LIST if p == 1 else f'{VFA_LIST}page/{p}/'
        try:
            html = get(url).text
        except requests.HTTPError:
            break
        found = {f'{y}-{int(m):02d}-{int(d):02d}': u.group(0)
                 for u in VFA_POST.finditer(html) for d, m, y in [u.groups()]}
        if not found:
            break
        posts.update(found)
        if backfill and min(found) < '2024-01-01':
            break
    if not posts:
        raise ValueError('no VFA price posts found on the listing page; layout may have changed')
    todo = sorted((d, u) for d, u in posts.items() if d not in have and d <= TODAY.isoformat())
    from concurrent.futures import ThreadPoolExecutor   # a backfill is a few hundred small pages; 3 at a time

    def one(item):
        d, url = item
        try:
            return d, url, parse_vfa_post(get(url).text)
        except Exception as e:   # one bad post must not lose the rest
            print(f'vfa: {url}: {type(e).__name__}: {e}', file=sys.stderr)
            return d, url, {}
    parsed = 0
    with ThreadPoolExecutor(max_workers=3 if backfill else 1) as ex:
        for d, url, vals in ex.map(one, todo):
            if not vals:
                print(f'vfa: no price table in {url}', file=sys.stderr)
                continue
            parsed += 1
            for sid, v in vals.items():
                added += merge(store, sid, [(d, v)])
    if not todo:
        return 0
    if parsed == 0:
        raise ValueError('VFA posts found but none had a readable price table; layout may have changed')
    return added


FETCHERS = {'trea': fetch_trea, 'fao': fetch_fao, 'wb': fetch_wb, 'usda': fetch_usda, 'dit': fetch_dit, 'vfa': fetch_vfa, 'ers': fetch_ers,
            'fx': fetch_fx}


# ---------------------------------------------------------------- assemble
def to_usd(points, fx):
    """THB/t -> USD/t using the most recent FX rate on or before each date."""
    dates = sorted(fx)
    out, j = {}, 0
    for d in sorted(points):
        while j + 1 < len(dates) and dates[j + 1] <= d:
            j += 1
        if dates and dates[j] <= d:
            out[d] = points[d] / fx[dates[j]]
    return out


def fx_lookup(fx_store):
    """USD->THB for any date: ECB daily where it exists, else the Fed's monthly average, else the World Bank annual."""
    import bisect
    S = fx_store['series']
    daily, monthly, annual = S.get('THB', {}), S.get('THB_monthly', {}), S.get('THB_annual', {})
    first_daily = min(daily) if daily else '9999'
    dd = sorted(daily)

    def at(d):
        if d >= first_daily:
            i = bisect.bisect_right(dd, d) - 1
            return daily[dd[i]] if i >= 0 and (dt.date.fromisoformat(d) - dt.date.fromisoformat(dd[i])).days <= 10 else None
        return monthly.get(d[:7] + '-01') or annual.get(d[:4] + '-01-01')
    return at


# A series whose newest price is older than this is left off the site (Dec 2026 rule: show only data that is updated at
# least monthly). Daily and weekly sources get a month plus two weeks; monthly sources date each figure on the 1st and
# publish it weeks later, so their newest figure is routinely ~70 days old just before the next release.
# VFA posts on most working days, so a month without a post means it has stopped (Dec 2026: VFA went quiet
# after 19 Nov); its series then fall back to FAO monthly data where FAO has the same grade, or leave the site.
STALE_DAYS = {'trea': 45, 'dit': 45, 'vfa': 30}
STALE_MONTHLY = 90


def assemble(stores, today=None):
    today = today or TODAY
    stale = []
    fx = stores['fx']['series'].get('THB', {})
    fx_at = fx_lookup(stores['fx'])
    epoch = dt.date(1970, 1, 1)
    series_out, csv_rows = {}, []
    for sid, meta in SERIES.items():
        merged, used, srclast = {}, [], {}
        cand = []
        for src, raw_id in meta['from']:  # priority order; lower priority only fills earlier history
            if raw_id.endswith('*'):  # prefix match, for names a source spells inconsistently
                raw_id = next((k for k in sorted(stores[src]['series']) if k.startswith(raw_id[:-1])), raw_id)
            pts = dict(stores[src]['series'].get(raw_id, {}))
            for lo, hi in BAD_POINTS.get((src, raw_id), []):   # known source errors, never shown
                pts = {d: v for d, v in pts.items() if not lo <= d <= hi}
            if pts:
                cand.append((src, pts))
        # A source that has stopped publishing moves behind the ones still publishing, so a fresh lower-priority
        # source takes over the newest prices (e.g. Viet Nam 5% from FAO monthly while VFA is quiet). It moves
        # back to the front by itself once it publishes again.
        ok = [i for i, (src, pts) in enumerate(cand)
              if (today - dt.date.fromisoformat(max(pts))).days <= STALE_DAYS.get(src, STALE_MONTHLY)]
        if ok and ok[0] != 0:
            cand = [cand[i] for i in ok] + [c for i, c in enumerate(cand) if i not in ok]
        for src, pts in cand:
            if meta.get('currency') == 'THB':
                pts = to_usd(pts, fx)
            cut = min(merged) if merged else None
            add = {d: v for d, v in pts.items() if cut is None or d < cut}
            if add:
                merged.update(add)
                used.append(src)
                srclast[src] = max(srclast.get(src, ''), max(add))
        if not merged:
            continue
        ds = sorted(merged)
        limit = STALE_DAYS.get(used[0], STALE_MONTHLY)    # the newest prices always come from the first source used
        if (today - dt.date.fromisoformat(ds[-1])).days > limit:
            stale.append((sid, ds[-1], limit))
            continue
        rec = {k: meta[k] for k in ('en', 'th', 'origin', 'basis', 'market', 'note_en', 'note_th') if k in meta}
        rec['src'] = sorted(set(used), key=used.index)
        rec['srclast'] = {k: (dt.date.fromisoformat(v) - epoch).days for k, v in srclast.items()}
        rec['d'] = [(dt.date.fromisoformat(d) - epoch).days for d in ds]
        rec['v'] = [round(merged[d], 1) for d in ds]
        if meta.get('currency') == 'THB':
            raw = stores[meta['from'][0][0]]['series'][meta['from'][0][1]]
            rec['thb'] = [round(raw.get(d)) if raw.get(d) is not None else None for d in ds]
        else:  # USD quote also in baht at that day's ECB rate (Thai pages chart everything in baht, Dec 2026)
            rec['thb'] = [round(merged[d] * r) if (r := fx_at(d)) else None for d in ds]
        series_out[sid] = rec
        csv_rows += [(d, sid, meta['en'], round(merged[d], 1)) for d in ds]

    sources_out = {}
    for k, s in SOURCES.items():
        st = stores[k].get('status', {})
        sources_out[k] = {f: s[f] for f in ('name', 'url', 'terms', 'freq', 'sched_en', 'sched_th') if f in s}
        sources_out[k].update({f: st.get(f) for f in ('last_ok', 'last_attempt', 'last_error')})
    OUT.mkdir(parents=True, exist_ok=True)
    data = {'generated': dt.datetime.utcnow().replace(microsecond=0).isoformat() + 'Z',
            'groups': [dict(g, series=[x for x in g['series'] if x in series_out]) for g in GROUPS],
            'series': series_out, 'sources': sources_out,
            'stale': {sid: last for sid, last, _ in stale},
            'fx': {'date': max(fx), 'usd_thb': fx[max(fx)]} if fx else None}
    (OUT / 'prices.json').write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    with open(OUT / 'prices.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['date', 'series_id', 'series', 'usd_per_tonne'])
        w.writerows(sorted(csv_rows))
    for sid, last, limit in stale:
        print(f'  hidden: {sid} (newest price {last}, older than {limit} days)')
    return len(series_out), len(csv_rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--backfill', action='store_true')
    ap.add_argument('--only', help='comma-separated source ids to pull (others are only re-assembled)')
    ap.add_argument('--no-fetch', action='store_true', help='rebuild prices.json from stored data only')
    a = ap.parse_args()
    only = set(a.only.split(',')) if a.only else set(FETCHERS)
    stores, ok = {}, 0
    for src, fn in FETCHERS.items():
        store = load_raw(src)
        stores[src] = store
        if a.no_fetch or src not in only:
            continue
        st = store.setdefault('status', {})
        st['last_attempt'] = dt.datetime.utcnow().replace(microsecond=0).isoformat() + 'Z'
        try:
            n = fn(store, a.backfill or not store['series'])
            st['last_ok'] = st['last_attempt']
            st['last_error'] = None
            ok += 1
            print(f'{src:5s} ok, {n} new/changed points')
        except Exception as e:  # one broken source must not stop the others
            st['last_error'] = f'{type(e).__name__}: {e}'[:300]
            print(f'{src:5s} FAILED: {st["last_error"]}', file=sys.stderr)
            traceback.print_exc()
        save_raw(src, store)
    ns, npts = assemble(stores)
    print(f'assembled {ns} series, {npts} points')
    if not a.no_fetch and ok == 0:
        sys.exit(1)


if __name__ == '__main__':
    main()
