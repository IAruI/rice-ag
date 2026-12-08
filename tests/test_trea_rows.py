"""TREA weekly table parsing, from the live layout of Dec 2026 (3 Hom Mali crop rows, blanks)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'pipeline'))
from bs4 import BeautifulSoup
import fetch_prices as fp

V = [['1230', '', '', '', ''], ['1184', '1187', '1192', '1182', '1177'], ['', '1080', '1055', '1075', '1086'],
     ['475', '476', '478', '480', '478'], ['759', '806', '779', '772', '769'], ['498', '505', '516', '526', '524'],
     ['492', '499', '510', '520', '518'], ['478', '483', '492', '503', '505'], ['431', '432', '434', '445', '459'],
     ['883', '885', '889', '881', '878']]
PB = [['512', '528', '531', '541', '539'], ['506', '522', '525', '535', '533']]


def html(crops):
    rows = crops + V[3:]
    h = '<table><tr><td>Item</td>' + ''.join(f'<td>{d} Nov 2026</td>' for d in (4, 11, 18, 25, 28)) + '</tr>'
    for i, r in enumerate(rows):
        h += '<tr>' + (f'<td rowspan="{len(rows)}"><img src="x.jpg"></td>' if i == 0 else '') + ''.join(f'<td>{v}</td>' for v in r) + '</tr>'
    h += '<tr><td colspan="6">Parboiled Rice Quotes</td></tr>'
    for i, r in enumerate(PB):
        h += '<tr>' + ('<td rowspan="2"><img src="y.jpg"></td>' if i == 0 else '') + ''.join(f'<td>{v}</td>' for v in r) + '</tr>'
    return BeautifulSoup(h + '<tr><td>Exchange Rates</td></tr></table>', 'html.parser').find('tr')


def test_three_crops():
    m = dict(fp.trea_map_rows(fp.trea_weekly_rows(html(V[:3]), 5)))
    assert m['hm_prem_new'] == [1184, 1080, 1055, 1075, 1086]
    assert m['hm_prem_old'] == [1230, 1187, 1192, 1182, 1177]
    assert m['w5'] == [492, 499, 510, 520, 518] and m['pb100'][0] == 506 and m['hm_brk_a1s'][0] == 475


def test_two_crops():
    m = dict(fp.trea_map_rows(fp.trea_weekly_rows(html(V[1:3]), 5)))
    assert m['hm_prem_new'][1] == 1080 and m['w5'][0] == 492


if __name__ == '__main__':
    test_three_crops(); test_two_crops(); print('ok')
