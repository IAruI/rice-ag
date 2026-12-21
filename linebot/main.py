"""Google Cloud Run functions entry points.

webhook     public; LINE calls it for every follow, tap and message (checked by signature)
daily_send  private; Cloud Scheduler calls it once a day
"""
import datetime
import json
import os
import time

import functions_framework
import requests

import bot
from line_api import LineClient, valid_signature
from store import FirestoreStore

# GitHub first (updated the moment the price bot commits), the live site as a fallback.
PRICE_URLS = [u for u in os.environ.get('PRICES_URLS', ','.join([
    'https://raw.githubusercontent.com/IAruI/rice-ag/main/src/static/data/prices.json',
    'https://rice.ag/static/data/prices.json',
])).split(',') if u]
FERT_URLS = [u for u in os.environ.get('FERT_URLS', ','.join([
    'https://raw.githubusercontent.com/IAruI/rice-ag/main/src/static/data/fertilizer.json',
    'https://rice.ag/static/data/fertilizer.json',
])).split(',') if u]
MODE = os.environ.get('SEND_MODE', 'weekdays')       # 'weekdays' (Mon-Fri), 'daily' or 'new_data'
SEND_TIME = os.environ.get('SEND_TIME_LABEL', '07:00')
CACHE_SECONDS = 600

_cache = {'at': 0.0, 'p': None}
_fcache = {'at': 0.0, 'f': None}
_store = _line = None


def get_store():
    global _store
    if _store is None:
        _store = FirestoreStore()
    return _store


def get_line():
    global _line
    if _line is None:
        _line = LineClient(os.environ['LINE_CHANNEL_ACCESS_TOKEN'])
    return _line


def get_prices(fresh=False):
    if not fresh and _cache['p'] and time.time() - _cache['at'] < CACHE_SECONDS:
        return _cache['p']
    today = datetime.datetime.now(bot.BKK).date()
    errors = []
    for url in PRICE_URLS:
        try:
            r = requests.get(url, timeout=20)
            r.raise_for_status()
            p = bot.parse_prices(r.content, today=today)
            _cache.update(at=time.time(), p=p)
            return p
        except Exception as e:
            errors.append(f'{url}: {type(e).__name__}: {e}')
    raise bot.DataError('no usable price file: ' + ' | '.join(errors))


def get_fert():
    if _fcache['f'] and time.time() - _fcache['at'] < CACHE_SECONDS:
        return _fcache['f']
    today = datetime.datetime.now(bot.BKK).date()
    errors = []
    for url in FERT_URLS:
        try:
            r = requests.get(url, timeout=20)
            r.raise_for_status()
            f = bot.parse_fert(r.content, today)
            _fcache.update(at=time.time(), f=f)
            return f
        except Exception as e:
            errors.append(f'{url}: {type(e).__name__}: {e}')
    raise bot.DataError('no usable fertilizer file: ' + ' | '.join(errors))


@functions_framework.http
def webhook(request):
    body = request.get_data()
    if not valid_signature(os.environ.get('LINE_CHANNEL_SECRET', ''), body, request.headers.get('X-Line-Signature', '')):
        return ('bad signature', 401)
    b = bot.Bot(get_store(), get_line(), get_prices, mode=MODE, send_time=SEND_TIME,
                admin_id=os.environ.get('ADMIN_USER_ID') or None, get_fert=get_fert)
    b.handle(json.loads(body or b'{}'))
    return ('OK', 200)


@functions_framework.http
def daily_send(request):
    try:
        result = bot.daily_send(get_store(), get_line(), lambda: get_prices(fresh=True), mode=MODE)
    except Exception as e:
        # 500 makes Cloud Scheduler retry; the retry keys stop LINE from sending anyone a duplicate
        print(json.dumps({'severity': 'ERROR', 'message': f'daily send failed: {type(e).__name__}: {e}'}))
        return (f'error: {e}', 500)
    print(json.dumps({'severity': 'INFO', 'message': 'daily send', **result}))
    return (json.dumps(result), 200, {'Content-Type': 'application/json'})
