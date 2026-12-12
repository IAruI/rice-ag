"""Thai retail fertilizer prices for the site, national level only (Dec 2026).

Sources (all baht per 50 kg bag):
  coop  data/raw/coop_thabo.json  Tha Bo co-op (Nong Khai) shop list, about twice a month, pulled automatically
  dit   data/dit_fert.json        DIT recommended retail price, read from DIT's scanned announcements.
                                  Shown only while data/dit_check.json (the Saturday check, pipeline/dit_weekly.py)
                                  says the newest list is under 7 days old, and only as national ranges per formula.
Province pages, the hand-entered shop survey and hand-logged reports are not shown: they don't update on a schedule.
"""
import datetime as dt, json, statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORMULAS = ['46-0-0', '16-20-0', '15-15-15', '0-0-60', '21-0-0', '18-46-0']   # the six DIT lists
CHECK_VALID_DAYS = 8   # a Saturday check stays good until the next one runs (plus a day of slack)


def _load(p, default):
    try:
        return json.loads(Path(p).read_text(encoding='utf-8'))
    except Exception:
        return default


def dit_live(store, check, today=None):
    """The announcement to show, or None. Needs a check from the last 8 days that found it under 7 days old."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    if not check.get('live') or not check.get('checked'):
        return None
    if (today - dt.date.fromisoformat(check['checked'][:10])).days > CHECK_VALID_DAYS:
        return None
    return next((a for a in store.get('announcements', [])
                 if a['no'] == check.get('no') and a['date'] == check.get('date')), None)


def dit_block(ann):
    """National low / median / high per formula across every province and brand in one announcement."""
    deltas = [v[0] for v in ann['prov'].values() if v and v[0] is not None]
    nat = {}
    for f, bs in ann['base'].items():
        prices = sorted(p + d for p in bs.values() for d in deltas)
        if prices:
            nat[f] = dict(low=prices[0], high=prices[-1], median=round(statistics.median(prices)), brands=len(bs))
    return dict(no=ann['no'], date=ann['date'], url=ann.get('url'), national=nat)


def coop_block(store):
    lists = store.get('lists', {})
    if not lists:
        return None
    ds = sorted(lists)
    cur = lists[ds[-1]]
    prev = {(x['brand'], x['npk']): x['price'] for x in lists[ds[-2]]} if len(ds) > 1 else {}
    items = []
    for x in cur:
        if x['size_kg'] != 50:
            continue
        p = prev.get((x['brand'], x['npk']))
        items.append(dict(x, chg=(x['price'] - p) if p and x['price'] else None))
    return dict(date=ds[-1], name_en='Tha Bo Agricultural Cooperative', name_th='สหกรณ์การเกษตรท่าบ่อ จำกัด',
                area_en='Tha Bo, Nong Khai', area_th='อ.ท่าบ่อ จ.หนองคาย',
                url='https://www.coopthabo.com/thabo-2', items=items, dates=ds, status=store.get('status', {}))


def build(today=None):
    ann = dit_live(_load(ROOT / 'data' / 'dit_fert.json', {}), _load(ROOT / 'data' / 'dit_check.json', {}), today)
    return dict(dit=dit_block(ann) if ann else None,
                coop=coop_block(_load(ROOT / 'data' / 'raw' / 'coop_thabo.json', {})),
                brand_names=_load(ROOT / 'data' / 'fert_brands.json', {}).get('brands', {}),
                dit_check=_load(ROOT / 'data' / 'dit_check.json', {}))
