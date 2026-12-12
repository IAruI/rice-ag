"""Put the always-visible menu under the LINE chat. deploy.sh runs it; safe to run again.

Needs LINE_TOKEN (the channel access token) in the environment. Uses only the standard library,
so it runs in Cloud Shell as is. Creates the new menu first, makes it the default for everyone,
then deletes older copies, so the menu never disappears in between.
"""
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

API = 'https://api.line.me/v2/bot'
DATA_API = 'https://api-data.line.me/v2/bot'
NAME = 'riceag-main'
IMAGE = Path(__file__).resolve().parent / 'richmenu.png'
W, H = 2500, 1686   # LINE's full-size rich menu, two by two; must match richmenu.png


def menu():
    cols, rows = 2, 2
    xs = [0, W // 2, W]
    ys = [0, H // 2, H]
    actions = [
        {'type': 'message', 'label': 'ราคาข้าว', 'text': 'ราคา'},
        {'type': 'message', 'label': 'เลือกพันธุ์', 'text': 'เลือกพันธุ์'},
        {'type': 'message', 'label': 'ราคาปุ๋ย', 'text': 'ปุ๋ย'},
        {'type': 'uri', 'label': 'rice.ag', 'uri': 'https://rice.ag/'},
    ]
    return {
        'size': {'width': W, 'height': H},
        'selected': True,                 # open by default when someone opens the chat
        'name': NAME,
        'chatBarText': 'เมนู ข้าว·ปุ๋ย',
        'areas': [{'bounds': {'x': xs[i % cols], 'y': ys[i // cols], 'width': xs[i % cols + 1] - xs[i % cols],
                              'height': ys[i // cols + 1] - ys[i // cols]}, 'action': a}
                  for i, a in enumerate(actions)],
    }


def call(method, url, token, body=None, ctype='application/json'):
    req = urllib.request.Request(url, data=body, method=method,
                                 headers={'Authorization': f'Bearer {token}', 'Content-Type': ctype})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        sys.exit(f'LINE refused {method} {url}: {e.code} {e.read().decode(errors="replace")[:300]}')
    return json.loads(raw) if raw else {}


def main():
    token = os.environ.get('LINE_TOKEN')
    if not token:
        sys.exit('LINE_TOKEN is not set')
    old = [m['richMenuId'] for m in call('GET', f'{API}/richmenu/list', token).get('richmenus', [])
           if m.get('name') == NAME]
    new = call('POST', f'{API}/richmenu', token, json.dumps(menu()).encode())['richMenuId']
    call('POST', f'{DATA_API}/richmenu/{new}/content', token, IMAGE.read_bytes(), 'image/png')
    call('POST', f'{API}/user/all/richmenu/{new}', token)
    for rid in old:
        call('DELETE', f'{API}/richmenu/{rid}', token)
    print(f'Menu is live under the chat ({new}); removed {len(old)} older copy(ies).')


if __name__ == '__main__':
    main()
