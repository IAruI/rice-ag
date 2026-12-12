#!/usr/bin/env python3
"""Fertilizer prices for rice.ag/fertilizer/.

Run after fetch_prices.py:  python3 pipeline/fertilizer.py             (pulls World Bank, then builds)
                            python3 pipeline/fertilizer.py --no-fetch  (rebuild from stored data only)

Only sources that update themselves at least monthly are shown (Dec 2026 rule). Each formula's headline price comes
from the most trusted source that has it:
  data/raw/fert_oae.json       OAE Bangkok wholesale prices, 8 main formulas, monthly (pipeline/fert_sources.py).
                               The headline for those 8, and the only basis for nutrient costs, blending and rice cost,
                               so those comparisons are like for like. Not shown if the newest month is over OAE_STALE days old.
  data/raw/coop_thabo.json     Tha Bo co-op (Nong Khai) shop price list, every 2-4 weeks (pipeline/coop_prices.py).
                               Retail prices by brand for every formula; the headline only for formulas OAE doesn't cover.
  data/raw/fert_moc.json       Ministry of Commerce import statistics: landed cost of urea, potash, 21-0-0, monthly.
  data/raw/fert_wb.json        World Bank Pink Sheet fertilizer history (urea, DAP, TSP, potash, phosphate rock), USD/t, monthly
  data/raw/fx.json             USD/THB (pulled by fetch_prices.py)
  src/static/data/prices.json  Thai paddy price (for "kg of paddy to buy a bag")
  data/dit_fert.json + data/dit_check.json
                               DIT recommended retail prices, national level only, shown only while the Saturday check
                               (pipeline/dit_weekly.py) has found a list under 7 days old.
Not shown any more: the hand-entered shop survey (data/fertilizer_shops.json) and hand-logged provincial and news
reports (data/fert_reports.json). The files are kept but nothing reads them.

Writes src/static/data/fertilizer.json, which build.py renders into /fertilizer/ (Thai) and /en/fertilizer/.
A failure here never touches the rice prices.
"""
import argparse, datetime as dt, io, json, re, statistics, sys, traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fert_sources as fs  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / 'data' / 'raw'
BRANDS = ROOT / 'data' / 'fert_brands.json'
COOP = RAW / 'coop_thabo.json'
OUT = ROOT / 'src' / 'static' / 'data' / 'fertilizer.json'

# Pink Sheet column header (start of text) -> our id
WB_COLS = {'Urea': 'urea', 'DAP': 'dap', 'TSP': 'tsp', 'Potassium chloride': 'kcl', 'Phosphate rock': 'rock'}
WORLD = {'urea': ('Urea (46-0-0)', 'ยูเรีย (46-0-0)', 46, 0, 0),
         'dap': ('DAP (18-46-0)', 'ไดแอมโมเนียมฟอสเฟต DAP (18-46-0)', 18, 46, 0),
         'kcl': ('Potash, potassium chloride (0-0-60)', 'โพแทสเซียมคลอไรด์ (0-0-60)', 0, 0, 60),
         'tsp': ('Triple superphosphate (0-46-0)', 'ทริปเปิลซูเปอร์ฟอสเฟต (0-46-0)', 0, 46, 0),
         'rock': ('Phosphate rock', 'หินฟอสเฟต', None, None, None)}
OAE_STALE = 100      # days: OAE posts month M around the 18th of M+1, so its newest figure is normally 48-80 days old
OAE_SRC = dict(src='oae', name_en='Office of Agricultural Economics (OAE)', name_th='สำนักงานเศรษฐกิจการเกษตร (สศก.)',
               what_en='Bangkok wholesale prices', what_th='ราคาขายส่งกรุงเทพฯ', url='https://oae.go.th/home/article/469')
OUTLIER = 0.35        # a board price this far from the same formula's median is shown but left out of the median
BAG = 50              # kg, the standard Thai bag


def load(p, default):
    try:
        return json.loads(Path(p).read_text(encoding='utf-8'))
    except Exception:
        return default


# ---------------------------------------------------------------- World Bank

def parse_pinksheet(rows):
    """rows: the 'Monthly Prices' sheet as lists. Returns {id: [(YYYY-MM-01, usd), ...]}."""
    hi = next(i for i, r in enumerate(rows) if r and any(isinstance(c, str) and c.strip().startswith('Urea') for c in r))
    cols = {}
    for i, c in enumerate(rows[hi]):
        if not isinstance(c, str):
            continue
        for head, key in WB_COLS.items():
            if c.strip().startswith(head) and key not in cols.values():
                cols[i] = key
    if 'urea' not in cols.values():
        raise ValueError('no urea column in Pink Sheet')
    out = {k: [] for k in cols.values()}
    for r in rows[hi + 1:]:
        if not r or not isinstance(r[0], str) or not re.fullmatch(r'\d{4}M\d\d', r[0]):
            continue
        for i, key in cols.items():
            v = r[i] if i < len(r) else None
            if isinstance(v, (int, float)) and 20 < v < 5000:
                out[key].append((f'{r[0][:4]}-{r[0][5:]}-01', round(float(v), 2)))
    return out


def fetch_world(store):
    sys.path.insert(0, str(ROOT / 'pipeline'))
    import openpyxl
    from fetch_prices import get, WB_PAGE, WB_FALLBACK
    url = WB_FALLBACK
    try:
        m = re.search(r'href="([^"]+CMO-Historical-Data-Monthly\.xlsx)"', get(WB_PAGE).text)
        if m:
            url = m.group(1)
    except Exception:
        pass
    wb = openpyxl.load_workbook(io.BytesIO(get(url).content), read_only=True, data_only=True)
    parsed = parse_pinksheet(list(wb['Monthly Prices'].iter_rows(values_only=True)))
    n = 0
    for key, pts in parsed.items():
        s = store['series'].setdefault(key, {})
        for d, v in pts:
            if s.get(d) != v:
                s[d] = v; n += 1
    return n


# ---------------------------------------------------------------- shop prices (Tha Bo co-op list)

COOP_SHOP = dict(src='coop', name_en='Tha Bo Agricultural Cooperative', name_th='สหกรณ์การเกษตรท่าบ่อ จำกัด',
                 area_en='Tha Bo, Nong Khai', area_th='อ.ท่าบ่อ จ.หนองคาย', url='https://www.coopthabo.com/thabo-2')


def coop_items(store, names):
    """The newest co-op list as shop items: one per brand and formula with a price (sold-out lines left out)."""
    lists = store.get('lists') or {}
    if not lists:
        return None, []
    d = max(lists)
    out = []
    for x in lists[d]:
        if not x.get('price') or x.get('out') or not re.fullmatch(r'\d+-\d+-\d+', x.get('npk') or ''):
            continue
        en, th = (names.get(x['brand']) or [x['brand'], x['brand']])[:2]
        out.append(dict(shop='Tha Bo co-op', brand=en, brand_th=th, brand_slug=x['brand'],
                        npk=[int(v) for v in x['npk'].split('-')], price=x['price'], size_kg=x['size_kg']))
    return d, out



def npk_key(npk):
    return '-'.join(str(x) for x in npk)


def shop_formulas(items):
    """One entry per formula: median price per 50 kg bag across brands and shops, with outliers flagged."""
    seen, rows = set(), []
    for it in items:
        if not it.get('npk') or not it.get('price') or not it.get('size_kg'):
            continue
        # the printed and promo sheets repeat board prices for the same brand; keep the board price
        k = (it['shop'], it['brand'], npk_key(it['npk']), it['size_kg'])
        if k in seen:
            continue
        seen.add(k)
        rows.append(dict(it, per50=it['price'] if it['size_kg'] == BAG else None))
    by = {}
    for r in rows:
        by.setdefault(npk_key(r['npk']), []).append(r)
    out = []
    for key, rs in by.items():
        full = [r for r in rs if r['per50']]  # small bags cost more per kg, so only 50 kg bags set the formula price
        if not full:
            continue
        med0 = statistics.median(r['per50'] for r in full)
        for r in rs:
            r['flag'] = bool(r['per50']) and len(full) >= 3 and abs(r['per50'] / med0 - 1) > OUTLIER
        good = [r['per50'] for r in full if not r['flag']] or [r['per50'] for r in full]
        n, p, k = rs[0]['npk']
        med = statistics.median(good)
        out.append(dict(npk=key, n=n, p=p, k=k, nutrients=n + p + k, count=len(full), shops=len({r['shop'] for r in full}),
                        median=round(med), low=min(good), high=max(good),
                        per_kg=round(med / BAG, 2),
                        per_nutrient=round(med / (BAG * (n + p + k) / 100), 1) if n + p + k else None,
                        items=sorted(({'brand': r['brand'], 'brand_th': r['brand_th'], 'brand_slug': r.get('brand_slug'), 'price': r['price'], 'size_kg': r['size_kg'],
                                       'per50': r['per50'], 'shop': r['shop'], 'flag': r['flag']} for r in rs),
                                     key=lambda x: (x['size_kg'] != BAG, x['per50'] or x['price']))))
    # straight fertilizers and the common rice formulas first, then by how many brands carry it
    lead = ['46-0-0', '16-20-0', '15-15-15', '0-0-60', '21-0-0', '18-46-0', '16-8-8', '13-13-21', '16-16-16']
    out.sort(key=lambda f: (lead.index(f['npk']) if f['npk'] in lead else 99, -f['count'], f['npk']))
    return out


def nutrient_costs(formulas):
    """Baht per kg of nutrient (N, P2O5, K2O).
    Straight fertilizers: the whole price buys one nutrient.
    Phosphate (N-P-0 formulas): credit the nitrogen at the cheapest urea price, the rest of the price buys the P."""
    res = {'N': [], 'P': [], 'K': []}
    for f in formulas:
        parts = [(x, v) for x, v in (('N', f['n']), ('P', f['p']), ('K', f['k'])) if v]
        if len(parts) == 1:
            x, v = parts[0]
            res[x].append(dict(npk=f['npk'], baht_per_kg=round(f['median'] / (BAG * v / 100), 1), median=f['median'], method='straight'))
    urea = next((r for r in res['N'] if r['npk'] == '46-0-0'), None)
    if urea:
        for f in formulas:
            if f['n'] and f['p'] and not f['k']:
                left = f['median'] - BAG * f['n'] / 100 * urea['baht_per_kg']
                if left > 0:
                    res['P'].append(dict(npk=f['npk'], baht_per_kg=round(left / (BAG * f['p'] / 100), 1), median=f['median'],
                                         method='n_credit'))
    return {k: sorted(v, key=lambda r: r['baht_per_kg']) for k, v in res.items()}


# ---------------------------------------------------------------- assemble

def last(series):
    if not series:
        return None, None
    d = max(series)
    return d, series[d]


def month_add(d, k):
    y, m = int(d[:4]), int(d[5:7]) + k
    y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
    return f'{y}-{m:02d}-01'


def national_block(oae_store, today):
    """OAE's newest month per formula, in baht per 50 kg bag, with the change on the month and on the year."""
    s = oae_store.get('series') or {}
    if not s:
        return None
    month = max(max(v) for v in s.values() if v)
    if (today - dt.date.fromisoformat(month)).days > OAE_STALE:
        return None
    out = {}
    for npk, pts in s.items():
        if not pts:
            continue
        d = max(pts)
        if (today - dt.date.fromisoformat(d)).days > OAE_STALE:
            continue      # a formula with no figure for months (dealers had none to sell) isn't shown as current
        bag = round(pts[d] * BAG / 1000)
        m1, y1 = pts.get(month_add(d, -1)), pts.get(month_add(d, -12))
        out[npk] = dict(month=d, baht_t=pts[d], bag=bag, m1=round((pts[d] / m1 - 1) * 100, 1) if m1 else None,
                        y1=round((pts[d] / y1 - 1) * 100, 1) if y1 else None,
                        hist=[[a, round(v * BAG / 1000)] for a, v in sorted(pts.items())])
    return dict(OAE_SRC, month=month, published=oae_store.get('published'), formulas=out) if out else None


def imports_block(moc_store):
    out = {}
    for key, pts in (moc_store.get('series') or {}).items():
        if not pts:
            continue
        d = max(pts)
        r = pts[d]
        y1 = pts.get(month_add(d, -12))
        out[key] = dict(month=d, npk=fs.MOC_HS[key][1], t=r['t'], thb_t=r['thb_t'], usd_t=r['usd_t'], bag=round(r['thb_t'] * BAG / 1000),
                        y1=round((r['thb_t'] / y1['thb_t'] - 1) * 100, 1) if y1 else None,
                        hist=[[a, v['thb_t']] for a, v in sorted(pts.items())])
    return out


def headline(national, coop):
    """One list of formulas. OAE's 8 first, priced at OAE wholesale, each carrying the co-op's retail prices for it;
    then the formulas only the co-op lists, priced from the co-op. `retail` is always the co-op's view."""
    by = {f['npk']: f for f in coop}
    out = []
    for f in coop:
        f['src'] = 'coop'
        f['retail'] = {k: f[k] for k in ('median', 'low', 'high', 'count')}
    if national:
        for npk in fs.OAE_FORMULAS:
            x = national['formulas'].get(npk)
            if not x:
                continue
            n, p, k = (int(v) for v in npk.split('-'))
            c = by.pop(npk, None)
            out.append(dict(npk=npk, n=n, p=p, k=k, nutrients=n + p + k, src='oae', month=x['month'], m1=x['m1'], y1=x['y1'],
                            median=x['bag'], low=x['bag'], high=x['bag'], count=c['count'] if c else 0, shops=1 if c else 0,
                            per_kg=round(x['bag'] / BAG, 2),
                            per_nutrient=round(x['bag'] / (BAG * (n + p + k) / 100), 1) if n + p + k else None,
                            retail=c['retail'] if c else None, items=c['items'] if c else []))
    return out + [f for f in coop if f['npk'] in by]


def retail_gap(formulas):
    """How far the co-op's retail median sits above OAE wholesale, averaged over the formulas both have (percent)."""
    g = [f['retail']['median'] / f['median'] - 1 for f in formulas if f['src'] == 'oae' and f.get('retail')]
    return round(statistics.mean(g) * 100) if len(g) >= 3 else None


def build(coop_store, names, wb_store, fx_store, prices, oae_store=None, moc_store=None, today=None):
    today = today or dt.date.today()
    fx_d, fx = last(fx_store.get('series', {}).get('THB', {}))
    coop_date, items = coop_items(coop_store, names)
    national = national_block(oae_store or {}, today)
    formulas = headline(national, shop_formulas(items))
    basis = dict(COOP_SHOP, date=coop_date, shops=1) if coop_date else {}
    world = {}
    for key, s in wb_store.get('series', {}).items():
        if key not in WORLD or not s:
            continue
        pts = sorted(s.items())
        d, v = pts[-1]
        yr = dict(pts).get(f'{int(d[:4]) - 1}{d[4:]}')
        en, th, n, p, k = WORLD[key]
        world[key] = dict(en=en, th=th, date=d, usd=v, y1=round((v / yr - 1) * 100, 1) if yr else None,
                          thb_bag=round(v * fx * BAG / 1000) if fx else None,
                          hist=[[a, b] for a, b in pts])
    # kg of paddy a farmer sells to buy one 50 kg bag of urea
    paddy = (prices.get('series') or {}).get('dit_paddy') or {}
    paddy_kg = (paddy.get('thb') or [None])[-1]
    paddy_kg = paddy_kg / 1000 if paddy_kg else None
    urea_shop = next((f for f in formulas if f['npk'] == '46-0-0'), None)
    per_bag = round(urea_shop['median'] / paddy_kg) if urea_shop and paddy_kg else None
    # history from world urea (no freight, duty or margin) against monthly average paddy, so the trend is like-for-like
    hist = []
    if 'urea' in world and paddy.get('d'):
        epoch = dt.date(1970, 1, 1)
        month_paddy = {}
        for t, v in zip(paddy['d'], paddy.get('thb') or []):
            if v:
                m = (epoch + dt.timedelta(days=int(t))).strftime('%Y-%m-01')
                month_paddy.setdefault(m, []).append(v / 1000)
        fxm = fx_store.get('series', {}).get('THB_monthly', {})
        for d, usd in world['urea']['hist']:
            if d in month_paddy and fxm.get(d):
                hist.append([d, round(usd * fxm[d] * BAG / 1000 / statistics.mean(month_paddy[d]), 1)])
    return dict(generated=dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                basis=basis, national=national, imports=imports_block(moc_store or {}), formulas=formulas,
                retail_gap=retail_gap(formulas),
                nutrients=nutrient_costs([f for f in formulas if f['src'] == 'oae'] or formulas),
                world=world, fx=dict(date=fx_d, thb=fx), paddy=dict(baht_per_kg=round(paddy_kg, 2) if paddy_kg else None,
                                                                    kg_per_urea_bag=per_bag, world_hist=hist),
                status=wb_store.get('status', {}), local=local_block())


def local_block():
    try:
        sys.path.insert(0, str(ROOT / 'pipeline'))
        import fert_local
        return fert_local.build()
    except Exception:
        traceback.print_exc()
        return None


def run_source(name, fn):
    """Pull one official source into data/raw/<name>.json, recording success or the error; old data is kept."""
    path = RAW / f'{name}.json'
    store = load(path, {'series': {}})
    st = store.setdefault('status', {})
    st['last_attempt'] = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    try:
        n = fn(store)
        st['last_ok'] = st['last_attempt']; st['last_error'] = None
        print(f'fertilizer: {name} ok, {n} new/changed points')
    except Exception as e:
        st['last_error'] = f'{type(e).__name__}: {e}'[:300]
        print(f'fertilizer: {name} FAILED: {st["last_error"]}', file=sys.stderr)
        traceback.print_exc()
    path.write_text(json.dumps(store, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    return store


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-fetch', action='store_true')
    ap.add_argument('--backfill', action='store_true', help='also read OAE history PDFs and MOC imports since 2024')
    a = ap.parse_args()
    sys.path.insert(0, str(ROOT / 'pipeline'))
    if not a.no_fetch:
        from fetch_prices import get
        run_source('fert_oae', lambda st: fs.fetch_oae(st, get, a.backfill))
        run_source('fert_moc', lambda st: fs.fetch_moc(st, get, a.backfill))
    store = load(RAW / 'fert_wb.json', {'series': {}, 'status': {}})
    store.setdefault('series', {}); st = store.setdefault('status', {})
    if not a.no_fetch:
        st['last_attempt'] = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        try:
            n = fetch_world(store)
            st['last_ok'] = st['last_attempt']; st['last_error'] = None
            print(f'fertilizer: World Bank ok, {n} new/changed points')
        except Exception as e:  # keep the old data and say so on the page
            st['last_error'] = f'{type(e).__name__}: {e}'[:300]
            print(f'fertilizer: World Bank FAILED: {st["last_error"]}', file=sys.stderr)
            traceback.print_exc()
        (RAW / 'fert_wb.json').write_text(json.dumps(store, separators=(',', ':')), encoding='utf-8')
        for name in ('coop_prices', 'dit_watch'):   # each keeps its old data on failure
            try:
                sys.path.insert(0, str(ROOT / 'pipeline'))
                from fetch_prices import get
                __import__(name).update(get)
            except Exception:
                traceback.print_exc()
    out = build(load(COOP, {}), load(BRANDS, {}).get('brands', {}), store, load(RAW / 'fx.json', {}),
                load(OUT.parent / 'prices.json', {}), load(RAW / 'fert_oae.json', {}), load(RAW / 'fert_moc.json', {}))
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    remember_pages(out)


SEEN = ROOT / 'data' / 'fert_seen.json'


def remember_pages(out):
    """Every formula and brand that has had a page. The co-op list changes month to month, so a page can drop out;
    build.py sends its old address to the fertilizer page instead of a 404."""
    seen = load(SEEN, {'formulas': [], 'brands': []})
    f = set(seen['formulas']) | {x['npk'] for x in out.get('formulas', [])}
    b = set(seen['brands']) | {i['brand_slug'] for x in out.get('formulas', []) for i in x['items']
                               if i.get('brand_slug') and i['brand_slug'] != 'other'}
    new = {'formulas': sorted(f, key=lambda s: [int(n) for n in s.split('-')]), 'brands': sorted(b)}
    if new != seen:
        SEEN.write_text(json.dumps(new, indent=1) + '\n', encoding='utf-8')
    nat = out.get('national') or {}
    print(f"fertilizer: {len(out['formulas'])} formulas ({len(nat.get('formulas', {}))} at OAE wholesale, {nat.get('month', 'none')}), "
          f"imports: {', '.join(out.get('imports') or {}) or 'none'}, world series: {', '.join(out['world']) or 'none yet'}")


if __name__ == '__main__':
    main()
