#!/usr/bin/env python3
"""Offline tests for the official monthly fertilizer sources (pipeline/fert_sources.py) and how fertilizer.py uses
them: OAE wholesale as the headline, the co-op as retail, like-for-like comparisons only."""
import datetime as dt, json, sys, types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'pipeline'))
sys.path.insert(0, str(ROOT))
import fert_sources as S  # noqa: E402
import fertilizer as F  # noqa: E402

OAE_HTML = (ROOT / 'tests' / 'fixtures' / 'oae_fert.html').read_text(encoding='utf-8')

# pdftotext -layout of OAE's history PDF (first table: a complete year; second: a year in progress, skipped)
OAE_PDF_TEXT = """ตารางราคาขายส่งกรุงเทพฯ ปุ๋ยเคมีสูตรที่สาคัญ
                                                         2568
             สูตรปุ๋ย
                       ม.ค.   ก.พ.   มี.ค.   เม.ย.   พ.ค.   มิ.ย.   ก.ค.   ส.ค.   ก.ย.   ต.ค.   พ.ย.   ธ.ค.   เฉลี่ย   ต่าสุด   สูงสุด
21-0-0                9,633  9,833  9,900  9,900  9,900  9,900  9,967  9,967  9,967  9,967  9,867  9,867  9,889  9,633  9,967
46-0-0                15,733 15,900 16,200 16,200 16,267 16,417 16,467 16,900 17,067 16,733 16,550 16,267 16,392 15,733 17,067
0-0-60                15,367 15,433 15,433 15,433 15,433 15,500 15,553 15,567 15,567 15,433 15,433 15,433 15,465 15,367 15,567
18-46-0               25,000 25,000 25,200 25,250 25,650 26,250 26,875 27,250 27,250 27,250 27,250 27,250 26,290 25,000 27,250
16-20-0               17,267 17,400 17,467 17,467 17,567 17,700 17,867 17,867 17,867 17,867 17,867 17,867 17,672 17,267 17,867
16-16-8               18,100 18,100 18,200 18,200 18,350 18,500 18,700 19,333 18,750 18,800 18,750 18,750 18,544 18,100 19,333
อัตราแลกเปลี่ยน (บาท/US$)  34.27  33.78
                                                         2569
21-0-0                9,867  9,967  10,267 11,600 12,400 13,183                                    11,214 9,867  13,183
"""


def test_oae_table():
    year, r = S.parse_oae_html(OAE_HTML)
    assert year == 2026 and set(r) == set(S.OAE_FORMULAS), (year, sorted(r))
    u = r['46-0-0']
    assert u['2026-10-01'] == 18867 and u['2026-01-01'] == 15883
    assert '2026-05-01' not in u, 'NA (no stock that month) is a gap, not a price'
    assert '2026-11-01' not in u and len(u) == 9
    assert r['13-13-21']['2026-10-01'] == 25825 and r['18-46-0']['2026-07-01'] == 32500


def test_oae_refuses_a_changed_page():
    for bad in (OAE_HTML.replace('ราคาขายส่งกรุงเทพฯ', 'ราคาขายปลีก'),        # a different table
                OAE_HTML.replace('18,867', '188,670'),                        # misplaced digits
                OAE_HTML.replace('ม.ค.', 'ม.ค', 1)):                          # month header changed
        try:
            S.parse_oae_html(bad)
            raise AssertionError('should refuse')
        except ValueError:
            pass


def test_oae_history_text():
    r = S.parse_oae_text(OAE_PDF_TEXT)
    assert r['46-0-0']['2025-12-01'] == 16267 and len(r['46-0-0']) == 12
    assert '2026-01-01' not in r['21-0-0'], 'a year still in progress comes from the live table, not the PDF'


def test_oae_fetch_keeps_history_and_records_publication():
    store = {'series': {'46-0-0': {'2025-10-01': 16733.0}}}
    get = lambda url, **kw: types.SimpleNamespace(json=lambda: {'data': {'items': [{'detail': OAE_HTML, 'date': '2026-11-18T00:00:00.000Z'}]}})
    n = S.fetch_oae(store, get)
    assert n > 60 and store['published'] == '2026-11-18'
    assert store['series']['46-0-0']['2025-10-01'] == 16733 and store['series']['46-0-0']['2026-10-01'] == 18867


def moc_get(table):
    def get(url, params=None, **kw):
        rows = table.get((params['hs_code'], params['year'], params['month']), [])
        return types.SimpleNamespace(json=lambda: rows)
    return get


def row(kg, baht, usd, cc='SA'):
    return {'country_code': cc, 'quantity': f'{kg:.4f}', 'value_baht': f'{baht:.4f}', 'value_usd': f'{usd:.4f}'}


def test_moc_imports():
    zero = [row(0, 0, 0, 'BE')]
    table = {('310210', 2026, 10): [row(63142310, 846341245, 25313411), row(49021638, 715300827, 21394093, 'MY')],
             ('310210', 2026, 11): zero,                                                     # not released yet
             ('310420', 2026, 10): [row(33197000, 481500000, 14400000)],
             ('310221', 2026, 10): [row(300000, 2400000, 70000)]}                            # 300 t: not the bulk trade
    store = {'series': {}}
    S.fetch_moc(store, moc_get(table), today=dt.date(2026, 12, 12))
    u = store['series']['urea']
    assert list(u) == ['2026-10-01'] and u['2026-10-01']['t'] == 112164, u
    assert u['2026-10-01']['thb_t'] == round((846341245 + 715300827) / 112164.0)
    assert 'as' not in store['series'] or '2026-10-01' not in store['series']['as']
    try:
        S.fetch_moc({'series': {}}, moc_get({('310210', 2026, 10): [row(1e6, 1e11, 3e9)]}), today=dt.date(2026, 12, 12))
        raise AssertionError('100,000 baht/t urea should be refused')
    except ValueError:
        pass


def stores():
    year, r = S.parse_oae_html(OAE_HTML)
    r = {k: dict(v) for k, v in r.items()}
    r['46-0-0']['2025-10-01'] = 16733
    coop = {'lists': {'2026-11-30': [dict(brand='rabbit', npk='46-0-0', price=1020, size_kg=50, out=False),
                                     dict(brand='other', npk='46-0-0', price=1280, size_kg=50, out=False),
                                     dict(brand='rabbit', npk='16-20-0', price=1130, size_kg=50, out=False),
                                     dict(brand='other', npk='16-8-8', price=1000, size_kg=50, out=False),
                                     dict(brand='rabbit', npk='15-15-15', price=1220, size_kg=50, out=False)]}}
    moc = {'series': {'urea': {'2026-10-01': {'t': 169272, 'thb_t': 14368, 'usd_t': 429.7},
                               '2025-10-01': {'t': 100000, 'thb_t': 14721, 'usd_t': 440.0}}}}
    return {'series': r, 'published': '2026-11-18'}, coop, moc


def test_headline_is_oae_with_coop_as_retail():
    oae, coop, moc = stores()
    out = F.build(coop, {'rabbit': ['Rabbit', 'ตรากระต่าย']}, {'series': {}}, {'series': {}}, {}, oae, moc, today=dt.date(2026, 12, 12))
    by = {f['npk']: f for f in out['formulas']}
    u = by['46-0-0']
    assert u['src'] == 'oae' and u['median'] == round(18867 * 50 / 1000) and u['y1'] == round((18867 / 16733 - 1) * 100, 1)
    assert u['retail'] == {'median': 1150, 'low': 1020, 'high': 1280, 'count': 2} and len(u['items']) == 2
    assert by['18-46-0']['src'] == 'oae' and by['18-46-0']['retail'] is None
    assert by['16-8-8']['src'] == 'coop' and by['16-8-8']['median'] == 1000, 'formulas OAE lacks stay on the co-op price'
    assert [f['npk'] for f in out['formulas']][:8] == [k for k in S.OAE_FORMULAS], 'OAE formulas lead, in order'
    assert {r['npk'] for v in out['nutrients'].values() for r in v} <= set(S.OAE_FORMULAS), 'nutrient costs compare wholesale only'
    assert out['national']['month'] == '2026-10-01' and out['national']['published'] == '2026-11-18'
    assert out['imports']['urea']['bag'] == round(14368 * 50 / 1000) and out['imports']['urea']['y1'] == round((14368 / 14721 - 1) * 100, 1)
    assert out['retail_gap'] == round(((1150 / 943 - 1) + (1130 / 1045 - 1) + (1220 / 1160 - 1)) / 3 * 100)


def test_stale_oae_falls_back_to_coop():
    oae, coop, moc = stores()
    out = F.build(coop, {}, {'series': {}}, {'series': {}}, {}, oae, moc, today=dt.date(2027, 3, 1))   # October is 151 days old
    assert out['national'] is None and all(f['src'] == 'coop' for f in out['formulas'])
    assert {f['npk']: f['median'] for f in out['formulas']}['46-0-0'] == 1150


def test_blend_compares_like_with_like():
    import fertpages as P
    oae, coop, moc = stores()
    out = F.build(coop, {}, {'series': {}}, {'series': {}}, {}, oae, moc, today=dt.date(2026, 12, 12))
    rows = {r['npk']: r for r in P.blend_table(out)['rows']}
    assert rows['16-20-0']['shop'] == round(20900 * 50 / 1000), 'wholesale blend vs wholesale ready-made'
    assert rows['16-8-8']['shop'] is None and rows['16-8-8']['saving'] is None, 'no saving claimed against a retail price'


if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('test_'):
            fn(); print('ok', name)
