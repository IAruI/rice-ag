"""Open rate of the weekday morning prices, from LINE's own statistics. Run it in Cloud Shell:

    cd ~/rice-ag/linebot
    LINE_TOKEN=$(gcloud secrets versions access latest --secret=LINE_CHANNEL_ACCESS_TOKEN) python3 report.py
    ... python3 report.py 20261221 20261222     # chosen send dates (Bangkok)
    ... python3 report.py --check               # can this channel use statistics units? (sends 1 test message to you)

For each send date it shows LINE's delivered count, unique opens and unique link taps for the unit
morning_YYYYMMDD that daily_send puts on every batch of that morning. LINE reports a value only when at least
20 people did it, and only a few days after sending. Standard library only, so it runs in Cloud Shell as is.
"""
import datetime
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from zoneinfo import ZoneInfo

API = 'https://api.line.me/v2/bot'
BKK = ZoneInfo('Asia/Bangkok')
HIDDEN = '<20 (hidden by LINE privacy threshold)'
ADMIN_FILE = os.path.expanduser('~/.riceag_linebot_admin')


def call(method, url, token, body=None, headers=None):
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json',
                                          **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read() or b'{}')
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors='replace')
        try:
            return e.code, json.loads(text)
        except ValueError:
            return e.code, {'message': text[:300]}


def unit_name(day):
    return f'morning_{day:%Y%m%d}'          # must match bot.morning_unit


def day_row(day, get):
    """One send date -> dict with delivered, opens, clicks, open rate and per-link taps. `get(path)` -> (status, json)."""
    d = f'{day:%Y%m%d}'
    to = f'{day + datetime.timedelta(days=1):%Y%m%d}'   # LINE's dates are Japan time; 07:00 Bangkok is the same date
    row = {'date': d, 'unit': unit_name(day)}
    st, dl = get(f'/message/delivery/multicast?date={d}')
    row['delivered'] = dl.get('success') if st == 200 and dl.get('status') == 'ready' else None
    row['delivered_note'] = '' if row['delivered'] is not None else (dl.get('status') or dl.get('message') or f'HTTP {st}')
    q = urllib.parse.urlencode({'customAggregationUnit': row['unit'], 'from': d, 'to': to})
    st, ag = get(f'/insight/message/event/aggregation?{q}')
    if st != 200:
        row.update(opens=None, clicks=None, note=f'statistics unavailable: HTTP {st} {ag.get("message", "")}'.strip())
        return row
    ov = ag.get('overview') or {}
    row['opens'], row['clicks'] = ov.get('uniqueImpression'), ov.get('uniqueClick')
    row['links'] = [(c.get('url'), c.get('uniqueClick')) for c in (ag.get('clicks') or [])]
    row['rate'] = (row['opens'] / row['delivered']) if row['opens'] is not None and row['delivered'] else None
    row['note'] = '' if row['opens'] is not None else HIDDEN + ' or not counted yet (wait a few days after sending)'
    return row


def fmt(v):
    return HIDDEN if v is None else f'{v:,}'


def print_row(r):
    rate = f'{r["rate"]:.0%}' if r.get('rate') is not None else '-'
    dl = f'{r["delivered"]:,}' if r['delivered'] is not None else f'- ({r["delivered_note"]})'
    print(f'{r["date"]}  delivered {dl}  |  opened {fmt(r.get("opens"))}  |  open rate {rate}  |  link taps {fmt(r.get("clicks"))}')
    for url, n in r.get('links') or []:
        print(f'          {url}: {fmt(n)}')
    if r.get('note'):
        print(f'          note: {r["note"]}')


def weekdays_back(n, today):
    out, d = [], today
    while len(out) < n:
        d -= datetime.timedelta(days=1)
        if d.weekday() < 5:
            out.append(d)
    return sorted(out)


def check(token):
    """Is the statistics-unit feature usable on this channel? Reads the month's unit count, then sends you one
    short test message tagged with a unit (1 message from the allowance, 1 of the 1,000 unit names this month)."""
    st, info = call('GET', f'{API}/message/aggregation/info', token)
    print(f'unit names used this month: HTTP {st} {info}')
    admin = os.environ.get('ADMIN_USER_ID') or (open(ADMIN_FILE).read().strip() if os.path.exists(ADMIN_FILE) else '')
    if not admin:
        print('No ADMIN_USER_ID (deploy.sh saves it to ~/.riceag_linebot_admin), so no test send.')
        return st == 200
    body = {'to': [admin], 'messages': [{'type': 'text', 'text': 'rice.ag test: statistics unit check ✅'}],
            'customAggregationUnits': ['riceag_check']}
    st2, res = call('POST', f'{API}/message/multicast', token, body, {'X-Line-Retry-Key': str(uuid.uuid4())})
    print(f'test multicast with customAggregationUnits: HTTP {st2} {res or ""}')
    ok = st == 200 and st2 == 200
    print('OK: units work on this channel.' if ok else 'NOT OK: keep the old send; the bot falls back to no unit anyway.')
    return ok


def main(argv):
    token = os.environ.get('LINE_TOKEN')
    if not token:
        sys.exit('Set LINE_TOKEN (see the top of this file).')
    if '--check' in argv:
        sys.exit(0 if check(token) else 1)
    today = datetime.datetime.now(BKK).date()
    days = [datetime.datetime.strptime(a, '%Y%m%d').date() for a in argv if a.isdigit()] or weekdays_back(7, today)
    print('Morning prices, open rate = unique opens / delivered (LINE statistics, a few days behind)')
    for day in days:
        print_row(day_row(day, lambda path: call('GET', API + path, token)))


if __name__ == '__main__':
    main(sys.argv[1:])
