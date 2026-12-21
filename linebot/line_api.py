"""Thin LINE Messaging API client (reply, multicast, monthly allowance, per-unit statistics)."""
import base64
import hashlib
import hmac

import requests

from bot import UnitRejected

API = 'https://api.line.me/v2/bot'


class QuotaExceeded(Exception):
    pass


def valid_signature(channel_secret, body, signature):
    """LINE signs each webhook body with the channel secret (HMAC-SHA256, base64)."""
    if not channel_secret or not signature:
        return False
    digest = hmac.new(channel_secret.encode(), body, hashlib.sha256).digest()
    return hmac.compare_digest(base64.b64encode(digest).decode(), signature)


class LineClient:
    def __init__(self, token, session=None, timeout=15):
        self.s = session or requests.Session()
        self.s.headers.update({'Authorization': f'Bearer {token}'})
        self.timeout = timeout

    def reply(self, token, messages):
        r = self.s.post(f'{API}/message/reply', json={'replyToken': token, 'messages': messages}, timeout=self.timeout)
        if r.status_code >= 400:
            raise RuntimeError(f'reply failed {r.status_code}: {r.text[:300]}')

    def multicast(self, user_ids, messages, retry_key, unit=None):
        body = {'to': user_ids, 'messages': messages}
        if unit:
            body['customAggregationUnits'] = [unit]   # LINE allows one unit name per send
        r = self.s.post(f'{API}/message/multicast', json=body,
                        headers={'X-Line-Retry-Key': retry_key}, timeout=self.timeout)
        if r.status_code == 409:   # this retry key was already accepted today: not sent twice
            return 'duplicate'
        if r.status_code == 429:
            raise QuotaExceeded(f'LINE refused the send (429): {r.text[:300]}')
        if unit and r.status_code in (400, 403) and 'customAggregationUnit' in r.text:
            raise UnitRejected(f'{r.status_code}: {r.text[:300]}')
        if r.status_code >= 400:
            raise RuntimeError(f'multicast failed {r.status_code}: {r.text[:300]}')
        return 'ok'

    def quota(self):
        """(monthly limit or None if unlimited, messages used this month)."""
        q = self.s.get(f'{API}/message/quota', timeout=self.timeout)
        q.raise_for_status()
        c = self.s.get(f'{API}/message/quota/consumption', timeout=self.timeout)
        c.raise_for_status()
        q = q.json()
        limit = q.get('value') if q.get('type') == 'limited' else None
        return limit, int(c.json().get('totalUsage', 0))
