#!/usr/bin/env python3
"""Offline test of pipeline/fetch_prices.py against copies of each source's real page layout
(captured Oct 2026). Run: python3 tests/test_prices.py"""
import datetime as dt, gzip, io, json, shutil, sys, tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'pipeline'))
import fetch_prices as fp  # noqa: E402

# --- VFA daily post (the post's own tables, captured 19 Nov 2026)
VFA_POST_HTML = (ROOT / 'tests' / 'fixtures' / 'vfa_post.html').read_text(encoding='utf-8')

# --- TREA weekly page: grade names are an image in a rowspan cell; tables nested in a layout table
TREA_WEEKLY = """<html><body><form><table><tr><td><table><tr><td>Item</td><td>30 Sep 2026</td><td>7 Oct 2026</td>
<td>14 Oct 2026</td><td>21 Oct 2026</td><td>28 Oct 2026</td></tr>
<tr><td rowspan="9"><img src="price_eng-1.jpg.jpg"></td><td>1239</td><td>1236</td><td>1238</td><td>1236</td><td>1230</td></tr>
<tr><td>1178</td><td>1175</td><td>1177</td><td>1190</td><td>1184</td></tr>
<tr><td>469</td><td>468</td><td>478</td><td>477</td><td>475</td></tr>
<tr><td>687</td><td>686</td><td>703</td><td>717</td><td>759</td></tr>
<tr><td>480</td><td>485</td><td>495</td><td>500</td><td>498</td></tr>
<tr><td><font>474</font></td><td>479</td><td>489</td><td>494</td><td>492</td></tr>
<tr><td>455</td><td>460</td><td>472</td><td>478</td><td>478</td></tr>
<tr><td>389</td><td>397</td><td>416</td><td>424</td><td>431</td></tr>
<tr><td>829</td><td>841</td><td>843</td><td>841</td><td>883</td></tr></table></td></tr>
<tr><td></td></tr><tr><td><table><tr><td rowspan="2"><img src="x.jpg"></td><td>489</td><td>500</td><td>510</td><td>515</td><td>512</td></tr>
<tr><td>483</td><td>494</td><td>504</td><td>509</td><td>NQ</td></tr></table></td></tr>
<tr><td>Unit : U.S. Dollars per metric ton ( milled rice basis ), F.O.B. prices</td></tr>
<tr><td>Exchange Rates of US DOLLAR*</td></tr>
<tr><td><table><tr><td>Item</td><td>23 Sep 2026</td><td>30 Sep 2026</td><td>7 Oct 2026</td><td>14 Oct 2026</td><td>21 Oct 2026</td></tr>
<tr><td><img src="price_eng-3.jpg"></td><td>32.9256</td><td>33.3061</td><td>33.3992</td><td>33.3223</td><td>33.3971</td></tr></table></td></tr>
</table></form></body></html>"""

TREA_AVG = """<html><body><table><tr><td>Item</td>{m}<td>Avg.</td></tr>
<tr><td>Thai Hom Mali Rice Premium Quality (crop 2024/25)</td><td>1,334</td><td>1,331</td><td>1,300</td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td>1,306</td></tr>
<tr><td>Thai Hom Mali Rice Premium Quality (crop 2025/26)</td><td>1,203</td><td>1,200</td><td>1,175</td><td>1,210</td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td>1,209</td></tr>
<tr><td>White Rice 5%</td><td>408</td><td>409</td><td>381</td><td>403</td><td>440</td><td>494</td><td>467</td><td></td><td></td><td></td><td></td><td></td><td>429</td></tr>
<tr><td>Remark : FOB Prices quoted include a single white woven polypropylene (PP) bag each of 50 kg.</td></tr>
</table></body></html>""".replace('{m}', ''.join(f'<td>{m}</td>' for m in fp.MONTHS))

DIT_HTML = """<html><body><div><h2>ประเภท : ขายส่ง สินค้า : ราคาขายส่งข้าว ผลิตภัณฑ์ข้าวและกระสอบป่าน {name} {unit}</h2></div>
<table><tr><th>วันที่</th><th>ราคา ต่ำสุด - สูงสุด (บาท)</th><th>ราคาเฉลี่ย (บาท)</th></tr>
<tr><td>27 ต.ค. 2569</td><td>{lo} - {hi}</td><td>{avg}</td></tr>
<tr><td>28 ต.ค. 2569</td><td>{lo} - {hi}</td><td>{avg}</td></tr>
<tr><td>ราคาเฉลี่ย</td><td>{lo} - {hi}</td><td>{avg}</td></tr></table></body></html>"""


def fao_json(uuid):
    pts = [{'price_value': 419.06, 'price_value_dollar': 419.06, 'date': '2026-09-01', 'periodicity': 'monthly'},
           {'price_value': 441.42, 'price_value_dollar': 441.42, 'date': '2026-08-01', 'periodicity': 'monthly'}]
    if uuid.startswith('eb6de409'):
        pts += [{'price_value': 480.0, 'price_value_dollar': 480.0, 'date': '2026-09-25', 'periodicity': 'weekly'},
                {'price_value': 470.0, 'price_value_dollar': 470.0, 'date': '2000-01-07', 'periodicity': 'weekly'},
                {'price_value': 0.0, 'price_value_dollar': 0.0, 'date': '2000-01-14', 'periodicity': 'weekly'}]  # unquoted
    return {'uuid': uuid, 'datapoints': pts}


def wb_xlsx():
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Monthly Prices'
    ws.append(['World Bank Commodity Price Data (The Pink Sheet)'])
    ws.append(['monthly prices in nominal US dollars, 1960 to present'])
    ws.append(['(monthly series are available only in nominal US dollars)'])
    ws.append(['Updated on October 02, 2026'])
    ws.append([None, 'Crude oil, average', 'Rice, Thai 5% ', 'Rice, Thai 25% ', 'Rice, Thai A.1', 'Rice, Viet Namese 5%'])
    ws.append([None, '($/bbl)', '($/mt)', '($/mt)', '($/mt)', '($/mt)'])
    ws.append(['1960M01', 1.6, 104.5, '…', '…', '…'])
    ws.append(['1960M02', 1.6, 105.0, 0, 0, '…'])  # real file has zeros for missing months
    ws.append(['2026M09', 70, 482, 461, 473.2, 418.5])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


USDA_CSV_NAME = 'export-prices-for-thailand-vietnam-india-and-pakistan.csv'


# --- USDA ERS Rice Outlook, Table 10 (layout of the Nov 2026 file: country row, label row, years, months, notes)
ERS_ROWS = [
    ['Table 10. United States, Thailand, and Vietnam price quotes, U.S. dollars per metric ton'] + [None] * 11,
    [None, None, 'United States', None, None, '      Thailand 5/', '  Thailand', None, None, None, None, 'Vietnam '],
    ['Month/year or market year', 'Southern long-grain milled', ' Southern long-grain rough', 'California medium-grain milled',
     'Jasmine, fragrant', '100% nonbrokens, Grade B', '5% brokens, parboiled', '100% nonbrokens, parboiled', '15%    brokens',
     '25%    brokens', 'A.1 super', '5% brokens'],
    ['2025/26', 567.1, 282.2, 879.1, 1118.1, 401.2, 'NA', 403.5, 385.4, 376.9, 357.9, 386.7],
    ['Sep 2026', 648, 378, 920, 1138, 483, 'NA', 488, 461, 435, 382, 425],
    ['Oct 2026 ', 700, 395, 920, 1139, 485, 'NA', 489, 466, 445, 400, 426],
    ['July 2023', 725, 420, 1650, 854, 571, 543, 'NQ', 534, 506, 446, 541],
    ['NQ = no quotes; NA = Not available.'] + [None] * 11]


def ers_xlsx(rows=ERS_ROWS):
    import openpyxl
    wb = openpyxl.Workbook()
    wb.active.title = 'Table 9'
    wb.active.append(['Table 9. U.S. rice exports by type and class'])
    ws = wb.create_sheet('Table 10')
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


class R:
    def __init__(self, body, ctype='text/html'):
        self.content = body if isinstance(body, bytes) else body.encode('utf-8')
        self.text = self.content.decode('utf-8', 'replace')

    def raise_for_status(self):
        pass

    def json(self):
        return json.loads(self.text)


USDA_CSV = '''TABLE_NAME,TABLE_NUMBER,COMMODITY_DESCRIPTION,CLASS_DESCRIPTION,YEAR,REFERENCE_PERIOD_DESCRIPTION,LOCATION_DESCRIPTION,STATISTIC_DESCRIPTION,VALUE,UNIT_DESCRIPTION
"Thailand milled rice prices, f.o.b. Bangkok, 1985/86 to present",25,RICE,100-PERCENT GRADE B,1985,August,THAILAND,FREIGHT ON BOARD PRICE,193.38,DOLLARS PER METRIC TON
"Thailand milled rice prices, f.o.b. Bangkok, 1985/86 to present",25,RICE,FRAGRANT WHITE RICE,1985,August,THAILAND,FREIGHT ON BOARD PRICE,NA,DOLLARS PER METRIC TON
"Milled rice export price quotes, India",27,RICE,5-PERCENT BROKEN,2025,August,INDIA,FREIGHT ON BOARD PRICE,352,DOLLARS PER METRIC TON
"Milled rice export price quotes, India",27,RICE,5-PERCENT BROKEN,2025,January,INDIA,FREIGHT ON BOARD PRICE,360,DOLLARS PER METRIC TON
"Milled rice export price quotes, India",27,RICE,5-PERCENT BROKEN,2025,MARKETING,INDIA,FREIGHT ON BOARD PRICE,355,DOLLARS PER METRIC TON
''' + ''.join(f'"x",28,RICE,GRADE {i},2020,March,PAKISTAN,FREIGHT ON BOARD PRICE,400,DOLLARS PER METRIC TON\n' for i in range(10))


def fake_get(url, headers=None, timeout=None, params=None):
    if 'rice-yearbook' in url:
        return R('<a href="/media/5668/export-prices-for-thailand-vietnam-india-and-pakistan.csv?v=123">CSV</a>')
    if USDA_CSV_NAME in url:
        return R(USDA_CSV)
    if 'fredgraph' in url:
        return R('observation_date,EXTHUS\n1985-08-01,26.80\n1998-12-01,36.5\n')
    if 'api.worldbank.org' in url:
        return R(json.dumps([{'page': 1}, [{'date': '1960', 'value': 20.8}, {'date': '1961', 'value': None}]]))
    if 'price_eng.html' in url:
        return R(TREA_WEEKLY)
    if 'AVG%20prices%202026' in url:
        return R(TREA_AVG)
    if 'AVG%20prices' in url:
        raise fp.requests.HTTPError('404')
    if 'FpmaSeriePrice' in url:
        return R(json.dumps(fao_json(url.rstrip('/').split('/')[-1])))
    if 'commodity-markets' in url:
        return R('<a href="https://thedocs.worldbank.org/x/CMO-Historical-Data-Monthly.xlsx">xls</a>')
    if url.endswith('.xlsx'):
        return R(wb_xlsx())
    if '/api/publications/v1.0' in url:
        return R(json.dumps({'rows': [{'title': 'Rice Outlook: September 2026', 'releaseDate': '2026-09-15', 'url': '/publications/1'},
                                      {'title': 'Rice Outlook: October 2026', 'releaseDate': '2026-10-14', 'url': '/publications/2'}]}))
    if url.endswith('/publications/2'):
        return R('<a href="/media/30370/rice-outlook-monthly-tables.xlsx?v=1">Tables</a>')
    if 'rice-outlook-monthly-tables.xlsx' in url:
        return R(ers_xlsx())
    if 'vietfood.org.vn/thi-truong/gia-xuat-khau/page/' in url:
        return R('<html>no more posts</html>')
    if url == fp.VFA_LIST:   # one post inside the test's "today", one after it (skipped)
        return R('<a href="https://vietfood.org.vn/gia-gao-xuat-khau-cua-cac-nuoc-tren-the-gioi-ngay-28-10-2026/">a</a>'
                 '<a href="https://vietfood.org.vn/gia-gao-xuat-khau-cua-cac-nuoc-tren-the-gioi-ngay-3-11-2026/">b</a>')
    if 'gia-gao-xuat-khau-cua-cac-nuoc-tren-the-gioi-ngay-28-10-2026' in url:
        return R(VFA_POST_HTML)
    if 'frankfurter' in url:
        y = url.split('/v1/')[1][:4]
        return R(json.dumps({'rates': {f'{y}-10-27': {'THB': 33.77}, f'{y}-10-28': {'THB': 33.775}} if y == '2026' else {}}))
    raise AssertionError(url)


def fake_post(url, headers=None, timeout=None, data=None):
    code = data['proname']
    if code in ('R11007', 'R11029', 'R11018'):
        return R(DIT_HTML.format(name='ข้าวขาว 5%', unit='บาท/100 กก.', lo=1550, hi=1560, avg='1,555.00'))
    return R(DIT_HTML.format(name='ข้าวเปลือกเจ้า', unit='บาท/ตัน', lo=8600, hi=9700, avg='9,150.00'))


def main():
    tmp = Path(tempfile.mkdtemp())
    fp.RAW, fp.OUT = tmp / 'raw', tmp / 'out'
    fp.TODAY = dt.date(2026, 10, 29)
    with mock.patch.object(fp.requests, 'get', fake_get), mock.patch.object(fp.requests, 'post', fake_post), \
            mock.patch.object(sys, 'argv', ['x']):
        fp.main()
        out = json.loads((fp.OUT / 'prices.json').read_text())
        S = out['series']
        epoch = dt.date(1970, 1, 1)
        day = lambda s, i: (epoch + dt.timedelta(days=S[s]['d'][i])).isoformat()

        # TREA weekly rows mapped by position
        assert S['th_5']['v'][-1] == 492 and day('th_5', -1) == '2026-10-28', S['th_5']['v'][-5:]
        assert S['th_hm']['v'][-1] == 1184
        assert S['th_glu']['v'][-1] == 883
        assert S['th_pb']['v'][-1] == 509 and day('th_pb', -1) == '2026-10-21', 'NQ must be skipped'
        # splice: weekly TREA from 2026-09-30, then FAO weekly earlier, then WB 1960
        assert '2026-09-25' in [day('th_5', i) for i in range(len(S['th_5']['d']))]
        assert day('th_5', 0) == '1960-01-01' and S['th_5']['v'][0] == 104.5
        assert S['th_5']['src'] == ['trea', 'fao', 'wb'], S['th_5']['src']
        # TREA monthly archive -> newest Hom Mali crop chosen per month (before weekly starts)
        hm = {day('th_hm', i): S['th_hm']['v'][i] for i in range(len(S['th_hm']['d']))}
        assert hm['2026-01-01'] == 1203, hm
        # Viet Nam: VFA's daily post first, FAO only before it; WB only before FAO ('…' cells skipped)
        assert S['vn_5']['v'][-1] == 470 and day('vn_5', -1) == '2026-10-28' and S['vn_5']['src'] == ['vfa', 'fao'], S['vn_5']
        assert S['vn_jas']['v'][-1] == 587 and S['in_5']['v'][-1] == 401 and S['pk_5']['v'][-1] == 417
        assert S['in_pb5']['v'][-1] == 396, 'India parboiled 5% from VFA'
        # Thai 15%: newest Rice Outlook's Table 10 (monthly), the yearly USDA file only before it
        assert S['th_15']['v'][-1] == 466 and day('th_15', -1) == '2026-10-01' and S['th_15']['src'][0] == 'ers', S['th_15']
        assert '2026-11-03' not in str(out['sources']['vfa']), 'posts after today are not fetched'
        # DIT: THB -> USD at the day's rate; /100 kg -> /t
        assert S['dit_paddy']['thb'][-1] == 9150 and abs(S['dit_paddy']['v'][-1] - 9150 / 33.775) < 0.1
        assert S['dit_w5']['thb'][-1] == 15550 and abs(S['dit_w5']['v'][-1] - 15550 / 33.775) < 0.1
        assert all(out['sources'][k]['last_ok'] for k in out['sources']), out['sources']
        # Thai export grades are also given in baht at the day's rate; pre-FX dates have no baht value
        assert S['th_5']['thb'][-1] == round(492 * 33.775), S['th_5']['thb'][-3:]
        assert 'thb' in S['vn_5'], 'every series has baht too, for the Thai pages (Dec 2026)'
        # latest date contributed by each source, for the "updated" notes under each chart
        assert day('th_5', -1) == (epoch + dt.timedelta(days=S['th_5']['srclast']['trea'])).isoformat()
        assert set(S['th_5']['srclast']) == {'trea', 'fao', 'wb'}
        assert out['sources']['trea']['sched_en']
        # USDA: marketing year Aug-Jul (Jan of MY 2025 is Jan 2026); MARKETING averages and NA skipped
        in5 = {day('in_5', i): S['in_5']['v'][i] for i in range(len(S['in_5']['d']))}
        assert in5 == {'2025-08-01': 352, '2026-01-01': 360, '2026-10-28': 401}, in5   # USDA fills only before VFA
        assert S['in_5']['src'] == ['vfa', 'usda'], S['in_5']['src']
        assert day('th_100b', 0) == '1985-08-01' and S['th_100b']['src'][-1] == 'usda'
        # baht before 1999: Fed monthly, then World Bank annual
        i85 = S['th_100b']['d'].index((dt.date(1985, 8, 1) - epoch).days)
        assert S['th_100b']['thb'][i85] == round(193.38 * 26.80), S['th_100b']['thb'][i85]
        assert S['th_5']['thb'][0] == round(104.5 * 20.8), S['th_5']['thb'][0]

        # second run with a broken TREA page: history kept, error recorded, others still OK
        global TREA_WEEKLY
        good = TREA_WEEKLY
        TREA_WEEKLY = good.replace('<tr><td>829</td>', '<tr><td>x</td>')
        fp.main()
        out2 = json.loads((fp.OUT / 'prices.json').read_text())
        assert out2['sources']['trea']['last_error'] and 'TREA weekly table' in out2['sources']['trea']['last_error']
        assert out2['series']['th_5']['v'][-1] == 492, 'stored history must survive a failed pull'
        assert out2['sources']['fao']['last_error'] is None
        TREA_WEEKLY = good
    print('all price pipeline tests passed;', len(S), 'series')
    shutil.rmtree(tmp)


if __name__ == '__main__':
    main()


def test_vfa_post():
    v = fp.parse_vfa_post(VFA_POST_HTML)
    assert v['vn:jasmine'] == 587 and v['in:5-tam'] == 401 and v['pk:5-tam'] == 417 and v['in:gao-do-5-stxd'] == 396, v
    assert v['th:hom-mali-92'] == 1058 and v['vn:5-tam'] == 470, v
    assert all(150 <= x <= 3000 for x in v.values()) and len(v) >= 20, v
    assert fp.vfa_grade('Gạo đỏ 5% SXTĐ') == 'gao-do-5-stxd' and fp.vfa_num('1.056') == 1056
    assert fp.parse_vfa_post('<table><tr><td>Giá vàng</td></tr></table>') == {}


def test_ers_quotes():
    q = fp.parse_ers_quotes(ERS_ROWS)
    assert q['15-brokens'] == [('2026-09-01', 461), ('2026-10-01', 466), ('2023-07-01', 534)], q['15-brokens']
    assert '2026-09-01' not in dict(q['5-brokens-parboiled']), 'NA cells skipped'
    assert dict(q['5-brokens'])['2026-10-01'] == 426     # Viet Nam
    gone = [r[:8] + r[9:] for r in ERS_ROWS]               # no 15% column
    shifted = ERS_ROWS[:3] + [r[:8] + [r[3]] + r[9:] if isinstance(r[1], (int, float)) else r for r in ERS_ROWS[3:]]
    for bad in (gone, shifted):                            # shifted: the 15% column now holds California prices
        try:
            fp.parse_ers_quotes(bad)
            raise AssertionError('should fail')
        except ValueError:
            pass


# Tests that build prices.json from whole raw stores use this frozen copy (data/raw as committed on 17 Dec 2026,
# gzipped), never the live data/raw: these tests gate the daily price job, and a source posting again (VFA, 20 Dec)
# once made one fail and stopped every price update for 5 days. Live data is checked by the pipeline itself.
FIXTURE = ROOT / 'tests' / 'fixtures' / 'raw-2026-12-17'


def frozen_raw(tmp):
    (tmp / 'raw').mkdir(parents=True)
    for f in FIXTURE.glob('*.json.gz'):
        (tmp / 'raw' / f.name[:-3]).write_bytes(gzip.decompress(f.read_bytes()))


def test_stale_series_hidden():
    """A series whose newest price is older than STALE_DAYS is left off the site, and off its group."""
    tmp = Path(tempfile.mkdtemp())
    frozen_raw(tmp)
    old = fp.RAW, fp.OUT, fp.TODAY
    try:
        fp.RAW, fp.OUT = tmp / 'raw', tmp / 'out'
        fp.TODAY = dt.date(2027, 1, 10)         # VFA (newest 19 Nov) is past its 45 days; FAO (1 Nov) within its 90; TREA, DIT fresh
        with mock.patch.object(sys, 'argv', ['x', '--no-fetch']):
            fp.main()
        out = json.loads((fp.OUT / 'prices.json').read_text())
    finally:
        fp.RAW, fp.OUT, fp.TODAY = old
        shutil.rmtree(tmp, ignore_errors=True)
    assert 'vn_jas' not in out['series'] and 'vn_jas' in out['stale'] and 'in_5' in out['stale'], out['stale']
    assert 'us_lg' in out['series'] and 'th_15' in out['series'] and 'th_5' in out['series'] and 'dit_paddy' in out['series']
    assert all(s in out['series'] for g in out['groups'] for s in g['series'])


def test_stopped_source_falls_back():
    """When VFA has stopped (newest 19 Nov, past its 30 days), Viet Nam 5% and 25% take FAO monthly data instead of
    leaving the site; grades only VFA covers are hidden. Before the limit, VFA stays the source."""
    tmp = Path(tempfile.mkdtemp())
    frozen_raw(tmp)
    old = fp.RAW, fp.OUT, fp.TODAY
    try:
        fp.RAW, fp.OUT = tmp / 'raw', tmp / 'out'
        outs = {}
        for day in (dt.date(2026, 12, 17), dt.date(2026, 12, 20)):
            fp.TODAY = day
            with mock.patch.object(sys, 'argv', ['x', '--no-fetch']):
                fp.main()
            outs[day] = json.loads((fp.OUT / 'prices.json').read_text())
    finally:
        fp.RAW, fp.OUT, fp.TODAY = old
        shutil.rmtree(tmp, ignore_errors=True)
    before, after = outs[dt.date(2026, 12, 17)], outs[dt.date(2026, 12, 20)]
    assert before['series']['vn_5']['src'][0] == 'vfa' and before['series']['vn_25']['src'][0] == 'vfa'
    for sid in ('vn_5', 'vn_25'):
        s = after['series'][sid]
        assert s['src'][0] == 'fao' and 'vfa' not in s['src'], s['src']   # FAO months, no VFA days mixed in
        assert s['d'][-1] == (dt.date(2026, 11, 1) - dt.date(1970, 1, 1)).days
    for sid in ('in_5', 'pk_5', 'in_pb5', 'vn_jas'):
        assert sid not in after['series'] and sid in after['stale'], sid
    assert all(s in after['series'] for g in after['groups'] for s in g['series'])


def test_bad_points_dropped():
    """Known source errors (BAD_POINTS) never reach prices.json, built here from the real raw stores."""
    tmp = Path(tempfile.mkdtemp())
    frozen_raw(tmp)
    old = fp.RAW, fp.OUT
    try:
        fp.RAW, fp.OUT = tmp / 'raw', tmp / 'out'
        with mock.patch.object(sys, 'argv', ['x', '--no-fetch']):
            fp.main()
        s = json.loads((fp.OUT / 'prices.json').read_text())['series']['dit_hm']
    finally:
        fp.RAW, fp.OUT = old
        shutil.rmtree(tmp, ignore_errors=True)
    days = {(dt.date(1970, 1, 1) + dt.timedelta(days=d)).isoformat() for d in s['d']}
    assert days and not days & {'2022-11-10', '2022-11-11', '2022-11-14', '2022-11-15'}


if __name__ == '__main__':
    test_vfa_post(); print('vfa post ok')
    test_ers_quotes(); print('ers quotes ok')
    test_stale_series_hidden(); print('stale series ok')
    test_stopped_source_falls_back(); print('fallback ok')
    test_bad_points_dropped(); print('bad points ok')
