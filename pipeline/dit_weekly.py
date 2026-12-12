#!/usr/bin/env python3
"""Saturday check of DIT's recommended retail fertilizer prices (.github/workflows/dit_weekly.yml).

DIT (กรมการค้าภายใน) publishes these lists only now and then, so rice.ag shows them only when one is fresh:

1. Find the newest announcement on DIT's page (pipeline/dit_watch.py).
2. Date it: the scanned PDF's creation date, or else the timestamp in its file name.
3. Under 7 days old: read it in, if it isn't already, with tools/dit_fert_ocr.py, trying each table layout in
   data/dit_layouts.json. A reading is kept only if the OCR tool's own checks pass (all 77 provinces, the two tables
   agree) and every formula's national median is within 35% of the previous list's. Then mark it live.
4. Otherwise mark it not live, so nothing from DIT is shown. If a fresh list exists but couldn't be read safely, or
   DIT's page couldn't be checked, write alert.md: the workflow turns it into a GitHub issue, which GitHub emails
   to the repo owner.

Writes data/dit_check.json (and data/dit_fert.json when a new list is read). pipeline/fert_local.py shows a live
list's national prices until the next check, and never more than 8 days after this check ran.

    python3 pipeline/dit_weekly.py
"""
import datetime as dt, json, re, statistics, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'pipeline'))
STORE = ROOT / 'data' / 'dit_fert.json'
CHECK = ROOT / 'data' / 'dit_check.json'
LAYOUTS = ROOT / 'data' / 'dit_layouts.json'
ALERT = ROOT / 'alert.md'
MAX_AGE = 7          # days: older lists are not shown
MAX_SHIFT = 0.35     # a formula's national median may move at most this much from the previous list
BKK = dt.timezone(dt.timedelta(hours=7))


def _load(p, default):
    try:
        return json.loads(Path(p).read_text(encoding='utf-8'))
    except Exception:
        return default


def pdf_date(pdf, url=''):
    """Date the list was scanned (PDF CreationDate), else the upload timestamp in DIT's file name, else None."""
    try:
        info = subprocess.run(['pdfinfo', str(pdf)], capture_output=True, text=True, timeout=60).stdout
        m = re.search(r'CreationDate:\s+\w{3} (\w{3}) +(\d{1,2}) [\d:]+ (\d{4})', info)
        if m:
            return dt.datetime.strptime(' '.join(m.groups()), '%b %d %Y').date()
    except Exception:
        pass
    m = re.search(r'/(\d{4})(\d{2})(\d{2})\d{6}_\d+\.pdf', url or '')
    if m:
        try:
            return dt.date(*map(int, m.groups()))
        except ValueError:
            return None
    return None


def national_medians(ann):
    deltas = [v[0] for v in ann['prov'].values() if v and v[0] is not None]
    return {f: statistics.median(p + d for p in bs.values() for d in deltas) for f, bs in ann['base'].items() if bs and deltas}


def plausible(new, prev):
    """(ok, reason). Every formula the previous list had must be present and within MAX_SHIFT of its median."""
    if not prev:
        return True, 'no earlier list to compare with'
    a, b = national_medians(new), national_medians(prev)
    for f, old in b.items():
        if f not in a:
            return False, f'{f} missing from the new reading'
        if abs(a[f] / old - 1) > MAX_SHIFT:
            return False, f'{f} national median {a[f]:.0f} vs {old:.0f} on the previous list: likely a column misread'
    return True, 'close to the previous list'


def read_list(pdf, no, date, url, layouts, prev, ocr=None):
    """Try each known layout. Returns (announcement or None, notes)."""
    notes = []
    for lay in layouts:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'dit.json'
            cmd = [sys.executable, str(ROOT / 'tools' / 'dit_fert_ocr.py'), str(pdf), '--no', str(no), '--date', date,
                   '--url', url, '--first-page', str(lay.get('first_page', 3)), '--out', str(out)]
            for t in lay['tables']:
                cmd += ['--layout', t]
            p = (ocr or subprocess.run)(cmd, capture_output=True, text=True, timeout=1500)
            if p.returncode != 0 or not out.exists():
                notes.append(f"layout {lay.get('seen', '?')}: OCR checks failed ({(p.stderr or '').strip().splitlines()[-1:] or ['no output']})")
                continue
            ann = next((a for a in json.loads(out.read_text(encoding='utf-8'))['announcements'] if a['no'] == no), None)
        if not ann:
            notes.append(f"layout {lay.get('seen', '?')}: nothing written")
            continue
        ok, why = plausible(ann, prev)
        if ok:
            notes.append(f"layout {lay.get('seen', '?')}: read, {why}")
            return ann, notes
        notes.append(f"layout {lay.get('seen', '?')}: rejected, {why}")
    return None, notes


def check(today=None, get=None, ocr=None):
    today = today or dt.datetime.now(BKK).date()
    store = _load(STORE, {'announcements': []})
    res = dict(checked=dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), live=False)
    alert = None
    try:
        import dit_watch
        if get is None:
            from fetch_prices import get
        found = dit_watch.find(get(dit_watch.URL).content.decode('utf-8', 'replace'))
        if not found:
            raise ValueError('no fertilizer announcements found on the DIT page (layout change?)')
        no, year, url = max(found, key=lambda x: (x[1], x[0]))
        res.update(no=no, year=year, url=url)
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / 'list.pdf'
            pdf.write_bytes(get(url).content)
            d = pdf_date(pdf, url)
            if not d:
                raise ValueError(f'could not date No.{no}/{year} ({url})')
            res['date'] = d.isoformat()
            age = (today - d).days
            res['age_days'] = age
            if age > MAX_AGE:
                res['status'] = f'newest list No.{no} is {age} days old: not shown'
            else:
                have = next((a for a in store['announcements'] if a['no'] == no and a['date'][:4] == d.isoformat()[:4]), None)
                if have:
                    res.update(live=True, date=have['date'], status=f'No.{no} ({age} days old) already read: shown')
                else:
                    prev = max(store['announcements'], key=lambda a: a['date'], default=None)
                    ann, notes = read_list(pdf, no, d.isoformat(), url, _load(LAYOUTS, {}).get('layouts', []), prev, ocr)
                    res['notes'] = notes
                    if ann:
                        store['announcements'] = sorted([a for a in store['announcements'] if not (a['no'] == no and a['date'][:4] == ann['date'][:4])]
                                                        + [ann], key=lambda a: a['date'])
                        STORE.write_text(json.dumps(store, ensure_ascii=False, indent=1), encoding='utf-8')
                        res.update(live=True, status=f'No.{no} ({age} days old) read automatically: shown')
                    else:
                        res['status'] = f'No.{no} ({age} days old) could not be read safely: not shown'
                        alert = (f'# New DIT fertilizer price list needs reading (No.{no}/{year})\n\n'
                                 f'@IAruI DIT published recommended retail fertilizer prices No.{no}/{year}, dated {d.isoformat()}, '
                                 'but the Saturday check could not read it safely, so it is **not on rice.ag**.\n\n'
                                 f'PDF: {url}\n\nWhat was tried:\n' + ''.join(f'- {n}\n' for n in notes) +
                                 '\nMost likely the table layout changed. Read it with `tools/dit_fert_ocr.py` (see its header) and add '
                                 'the new layout to `data/dit_layouts.json`, then run the "DIT fertilizer check" workflow again. '
                                 'It only appears on the site while it is under 7 days old.\n')
    except Exception as e:
        res['status'] = f'check failed: {type(e).__name__}: {e}'[:300]
        alert = ('# DIT fertilizer check failed\n\n'
                 f'@IAruI The Saturday check of DIT recommended fertilizer prices failed, so no DIT prices are shown.\n\n'
                 f'Error: `{res["status"]}`\n\nIf DIT changed its page, `pipeline/dit_watch.py` needs updating.\n')
    CHECK.write_text(json.dumps(res, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    if alert:
        ALERT.write_text(alert, encoding='utf-8')
    elif ALERT.exists():
        ALERT.unlink()
    print('dit_weekly:', res.get('status'))
    return res


if __name__ == '__main__':
    check()
