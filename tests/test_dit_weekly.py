#!/usr/bin/env python3
"""Offline tests for the Saturday DIT check (pipeline/dit_weekly.py): no network, no OCR."""
import copy, datetime as dt, json, sys, tempfile, types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'pipeline'))
import dit_weekly as W  # noqa: E402

REAL = json.loads((ROOT / 'data/dit_fert.json').read_text(encoding='utf-8'))
PREV = max(REAL['announcements'], key=lambda a: a['date'])


def page(no, stamp):
    return ('<p>ประกาศ ฉบับที่ %d พ.ศ. 2569 เรื่อง ราคาจำหน่ายปลีกแนะนำปุ๋ยเคมี</p>'
            '<a href="/media/abc/%s_1234.pdf">PDF</a>' % (no, stamp)).encode('utf-8')


def fake_get(html):
    def get(url):
        return types.SimpleNamespace(content=html if 'law/act' in url else b'%PDF-1.4 not a real scan')
    return get


def fake_ocr(shift=1.0, fail=False):
    """Stands in for tools/dit_fert_ocr.py: writes the previous list again under the new number, prices scaled."""
    def run(cmd, **kw):
        if fail:
            return types.SimpleNamespace(returncode=1, stderr='delta mismatch for เชียงใหม่')
        out = Path(cmd[cmd.index('--out') + 1])
        a = copy.deepcopy(PREV)
        a.update(no=int(cmd[cmd.index('--no') + 1]), date=cmd[cmd.index('--date') + 1], url=cmd[cmd.index('--url') + 1])
        a['base'] = {f: {b: round(v * shift) for b, v in bs.items()} for f, bs in a['base'].items()}
        out.write_text(json.dumps({'announcements': [a]}, ensure_ascii=False), encoding='utf-8')
        return types.SimpleNamespace(returncode=0, stderr='')
    return run


def sandbox():
    t = Path(tempfile.mkdtemp())
    (t / 'dit_fert.json').write_text(json.dumps(REAL, ensure_ascii=False), encoding='utf-8')
    (t / 'layouts.json').write_text((ROOT / 'data/dit_layouts.json').read_text(encoding='utf-8'), encoding='utf-8')
    W.STORE, W.CHECK, W.ALERT, W.LAYOUTS = t / 'dit_fert.json', t / 'dit_check.json', t / 'alert.md', t / 'layouts.json'
    return t


def test_date_from_file_name():
    assert W.pdf_date('/nonexistent.pdf', 'https://www.dit.go.th/media/x/20260627102448_6738.pdf') == dt.date(2026, 6, 27)
    assert W.pdf_date('/nonexistent.pdf', 'https://www.dit.go.th/media/x/list.pdf') is None


def test_plausible():
    assert W.plausible(PREV, PREV)[0]
    worse = copy.deepcopy(PREV)
    worse['base']['21-0-0'] = {b: v * 2 for b, v in worse['base']['21-0-0'].items()}
    ok, why = W.plausible(worse, PREV)
    assert not ok and '21-0-0' in why
    missing = copy.deepcopy(PREV); missing['base'].pop('46-0-0')
    assert not W.plausible(missing, PREV)[0]


def test_old_list_not_shown_and_no_alert():
    t = sandbox()
    r = W.check(today=dt.date(2026, 12, 12), get=fake_get(page(9, '20260627102448')), ocr=fake_ocr())
    assert r['live'] is False and r['age_days'] > 7 and not (t / 'alert.md').exists()


def test_fresh_list_read_and_shown():
    t = sandbox()
    r = W.check(today=dt.date(2026, 12, 12), get=fake_get(page(10, '20261210093000')), ocr=fake_ocr(shift=1.05))
    assert r['live'] is True and r['no'] == 10 and r['date'] == '2026-12-10', r
    st = json.loads((t / 'dit_fert.json').read_text(encoding='utf-8'))
    assert any(a['no'] == 10 and a['date'] == '2026-12-10' for a in st['announcements'])
    assert not (t / 'alert.md').exists()
    # next Saturday the same list is 8 days old: hidden, nothing re-read
    r2 = W.check(today=dt.date(2026, 12, 18), get=fake_get(page(10, '20261210093000')), ocr=fake_ocr(fail=True))
    assert r2['live'] is False and r2['age_days'] == 8 and not (t / 'alert.md').exists()


def test_fresh_but_misread_is_held_back_with_alert():
    t = sandbox()
    r = W.check(today=dt.date(2026, 12, 12), get=fake_get(page(10, '20261210093000')), ocr=fake_ocr(shift=1.6))
    assert r['live'] is False and 'rejected' in r['notes'][0]
    assert 'No.10/2569' in (t / 'alert.md').read_text(encoding='utf-8') and '@IAruI' in (t / 'alert.md').read_text(encoding='utf-8')
    st = json.loads((t / 'dit_fert.json').read_text(encoding='utf-8'))
    assert not any(a['no'] == 10 for a in st['announcements']), 'a rejected reading must not be stored'


def test_ocr_failure_alerts():
    t = sandbox()
    r = W.check(today=dt.date(2026, 12, 12), get=fake_get(page(10, '20261210093000')), ocr=fake_ocr(fail=True))
    assert r['live'] is False and (t / 'alert.md').exists()


def test_broken_page_alerts():
    t = sandbox()
    r = W.check(today=dt.date(2026, 12, 12), get=fake_get(b'<html>nothing here</html>'), ocr=fake_ocr())
    assert r['live'] is False and r['status'].startswith('check failed') and (t / 'alert.md').exists()


if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('test_'):
            fn(); print('ok', name)
