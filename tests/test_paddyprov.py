"""Paddy-by-province pages: region ordering, fresh-paddy ceiling, urea in kilos of paddy."""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import paddyprov as pv

P = json.loads((ROOT / 'src/static/data/prices.json').read_text(encoding='utf-8'))
F = json.loads((ROOT / 'src/static/data/fertilizer.json').read_text(encoding='utf-8'))
ROWS = pv.provinces()


def fill(slug, lang='th'):
    return pv.province_fill(next(r for r in ROWS if r['slug'] == slug), P, F, lang, ROWS)


def test_regions():
    assert len(ROWS) == 77
    assert fill('chiang-rai')['cards'][0]['key'] == 'glu'
    assert fill('ubon-ratchathani')['cards'][0]['key'] == 'hm'
    assert fill('suphan-buri')['cards'][0]['key'] == 'white'
    assert fill('phitsanulok')['rk'] == 'north'


def test_numbers():
    c = fill('ubon-ratchathani')['cards'][0]
    assert abs(c['fresh'] - c['kg'] * 75 / 85) < 1e-9
    f = fill('ubon-ratchathani')
    if f['urea']:
        assert f['urea_kg'] == round(f['urea'] / f['main']['kg'])
    assert f['faq'] and all(q and a for q, a in f['faq'])


if __name__ == '__main__':
    test_regions(); test_numbers(); print('ok')
