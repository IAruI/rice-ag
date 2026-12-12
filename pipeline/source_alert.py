#!/usr/bin/env python3
"""Daily health check of every data source, run after the price and fertilizer updates.

Writes alert.md (repo root) when something needs a person, and deletes it when all is well. The daily workflow turns
alert.md into one GitHub issue (opened, updated, or closed when things recover); GitHub emails it to the owner.

A source needs attention when:
  - its last runs failed: the latest attempt errored and it hasn't worked for FAIL_HOURS (three scheduled runs), or
  - it works but publishes nothing new: its newest data point is older than the gap expected for that source, or
  - a rice series was taken off the site because its newest price is too old (fetch_prices.STALE_DAYS).
The text names dates, not ages, so it stays the same from day to day and the issue isn't re-posted daily.
"""
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / 'data' / 'raw'
PRICES = ROOT / 'src' / 'static' / 'data' / 'prices.json'
ALERT = ROOT / 'alert.md'
FAIL_HOURS = 30

# source file: (name shown in the alert, days without a new data point before it's flagged)
# Monthly sources date each figure on the 1st of its month and publish it weeks later, hence the longer gaps.
EXPECT = {
    'trea': ('TREA (Thai export prices, weekly)', 14),
    'dit': ('DIT (Thai domestic prices, daily)', 7),
    'vfa': ('Vietnam Food Association (Viet Nam, India, Pakistan export prices)', 14),
    'fao': ('FAO FPMA (monthly export prices)', 75),
    'ers': ('USDA Rice Outlook (Thai 15%, monthly)', 75),
    'wb': ('World Bank Pink Sheet (rice, monthly)', 75),
    'fx': ('ECB exchange rate', 7),
    'fert_wb': ('World Bank Pink Sheet (fertilizer, monthly)', 75),
    # OAE posts month M around the 18th of M+1, so its newest figure is normally 48-80 days old; MOC after the 20th
    'fert_oae': ('OAE Bangkok wholesale fertilizer prices (the main fertilizer price)', 85),
    'fert_moc': ('Ministry of Commerce fertilizer import statistics', 85),
    'coop_thabo': ('Tha Bo co-op fertilizer price list', 45),
}
MONTHLY = {'fao', 'ers', 'wb', 'fert_wb', 'fert_oae', 'fert_moc'}   # figures dated the 1st of the month they cover


def newest(store):
    if 'lists' in store:
        return max(store['lists'], default=None)
    return max((max(s) for s in store.get('series', {}).values() if s), default=None)


def fdate(iso):
    return dt.date.fromisoformat(iso[:10]).strftime('%-d %b %Y')


def check(now=None, raw=RAW, prices=PRICES):
    now = now or dt.datetime.now(dt.timezone.utc)
    problems = []
    for src, (name, gap) in EXPECT.items():
        f = raw / f'{src}.json'
        if not f.exists():
            problems.append(f'- **{name}**: no stored data at all (`data/raw/{src}.json` missing).')
            continue
        store = json.loads(f.read_text(encoding='utf-8'))
        st = store.get('status') or {}
        ok = st.get('last_ok')
        if st.get('last_error') and (not ok or now - dt.datetime.fromisoformat(ok.replace('Z', '+00:00')) > dt.timedelta(hours=FAIL_HOURS)):
            since = f'has not worked since {fdate(ok)}' if ok else 'has never worked'
            problems.append(f"- **{name}** {since}. Last error: `{st['last_error']}`")
            continue
        last = newest(store)
        if last and (now.date() - dt.date.fromisoformat(last[:10])).days > gap:
            if src in MONTHLY:
                month = dt.date.fromisoformat(last[:10]).strftime('%B %Y')
                problems.append(f'- **{name}**: the newest figure is still for {month}; the next month is overdue. '
                                'The fetch itself works, so either the source is late or its page changed.')
            else:
                problems.append(f'- **{name}**: nothing new since {fdate(last)} (expected at least every {gap} days). '
                                'The fetch itself works, so either the source paused or its page changed.')
    if prices.exists():
        stale = json.loads(prices.read_text(encoding='utf-8')).get('stale') or {}
        for sid, last in sorted(stale.items()):
            problems.append(f'- Rice series `{sid}` is off the site: newest price {fdate(last)}.')
    return problems


def main():
    problems = check()
    if not problems:
        ALERT.unlink(missing_ok=True)
        print('source_alert: all sources OK')
        return
    import hashlib   # the workflow compares this, not the text, to decide whether the list changed
    sig = hashlib.sha1('\n'.join(problems).encode()).hexdigest()[:12]
    ALERT.write_text('# rice.ag data sources need attention\n\n' + '\n'.join(problems) +
                     '\n\nThis issue is updated by the daily price job and closes itself when every source is working.'
                     f'\n\n@IAruI\n<!-- sig:{sig} -->\n', encoding='utf-8')
    print('source_alert:\n' + '\n'.join(problems), file=sys.stderr)


if __name__ == '__main__':
    main()
