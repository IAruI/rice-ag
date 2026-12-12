#!/usr/bin/env python3
"""Offline tests for pipeline/source_alert.py (the daily source health check)."""
import datetime as dt, json, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'pipeline'))
import source_alert as A  # noqa: E402

NOW = dt.datetime(2026, 12, 12, 12, 0, tzinfo=dt.timezone.utc)


def sandbox(**over):
    """A raw folder where every source is healthy as of NOW, with per-source overrides."""
    t = Path(tempfile.mkdtemp())
    ok = {'last_ok': '2026-12-12T03:00:00Z', 'last_attempt': '2026-12-12T03:00:00Z', 'last_error': None}
    for src in A.EXPECT:
        store = {'lists': {'2026-12-01': []}} if src == 'coop_thabo' else {'series': {'x': {'2026-12-10': 1.0}}}
        store['status'] = dict(ok)
        if src in over:
            store.update(over[src])
        (t / f'{src}.json').write_text(json.dumps(store), encoding='utf-8')
    (t / 'prices.json').write_text(json.dumps({'stale': {}}), encoding='utf-8')
    return t


def run(t):
    return A.check(NOW, raw=t, prices=t / 'prices.json')


def test_all_ok():
    assert run(sandbox()) == []


def test_one_bad_run_is_not_an_alert():
    t = sandbox(trea={'status': {'last_ok': '2026-12-11T10:40:00Z', 'last_attempt': '2026-12-12T03:00:00Z', 'last_error': 'HTTPError: 503'}})
    assert run(t) == []          # worked 25 hours ago: a blip, not a break


def test_broken_source():
    t = sandbox(vfa={'status': {'last_ok': '2026-12-09T10:40:00Z', 'last_attempt': '2026-12-12T03:00:00Z',
                                'last_error': 'ValueError: no VFA price posts found'}})
    p = run(t)
    assert len(p) == 1 and 'Vietnam Food Association' in p[0] and '9 Dec 2026' in p[0] and 'no VFA price posts' in p[0], p


def test_quiet_source():
    t = sandbox(vfa={'series': {'vn:5-tam': {'2026-11-19': 470.0}}}, fao={'series': {'m:x': {'2026-11-01': 400.0}}})
    p = run(t)
    assert len(p) == 1 and 'nothing new since 19 Nov 2026' in p[0], p     # FAO's 1 Nov figure is normal for a monthly source


def test_late_monthly_source():
    t = sandbox(fert_oae={'series': {'46-0-0': {'2026-08-01': 19050.0}}})
    p = run(t)
    assert len(p) == 1 and 'OAE' in p[0] and 'still for August 2026' in p[0], p
    t = sandbox(fert_oae={'series': {'46-0-0': {'2026-10-01': 18867.0}}})
    assert run(t) == [], 'October posted in mid-November is on time in December'


def test_hidden_series_and_missing_file():
    t = sandbox()
    (t / 'prices.json').write_text(json.dumps({'stale': {'vn_jas': '2026-10-01'}}), encoding='utf-8')
    (t / 'ers.json').unlink()
    p = run(t)
    assert any('`vn_jas` is off the site' in x for x in p) and any('ers.json' in x for x in p), p


def test_text_is_stable_day_to_day():
    t = sandbox(vfa={'series': {'vn:5-tam': {'2026-11-19': 470.0}}})
    a = A.check(NOW, raw=t, prices=t / 'prices.json')
    b = A.check(NOW + dt.timedelta(days=1), raw=t, prices=t / 'prices.json')
    assert a == b, 'the issue would be re-posted every day'


if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('test_'):
            fn(); print('ok', name)
