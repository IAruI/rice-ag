"""rice.ag LINE bot: the logic, with no Google Cloud or network code in it.

Everyone gets all five DIT paddy prices every morning by default, with the source and the dates;
farmers can narrow it to the varieties they grow. An empty choice means all five. Replies to users are free on LINE; only the daily send
counts toward the monthly message allowance (one message per user per send).
"""
import datetime
import json
import re
import urllib.parse
import uuid
from zoneinfo import ZoneInfo

BKK = ZoneInfo('Asia/Bangkok')


class UnitRejected(Exception):
    """LINE refused the customAggregationUnits tag on a send (the message itself was not sent)."""
EPOCH = datetime.date(1970, 1, 1)
SITE = 'https://rice.ag'

# The five DIT paddy series on rice.ag, in the homepage order.
# (series id, button label <= 20 chars, rice.ag page)
VARIETIES = [
    ('dit_paddy', 'ข้าวเจ้า', 'thailand-paddy'),
    ('dit_paddy_supan', 'เจ้านาปี สุพรรณบุรี', 'thailand-paddy'),
    ('dit_paddy_glu', 'ข้าวเหนียว', 'glutinous-paddy'),
    ('dit_paddy_hm', 'หอมมะลิ', 'hom-mali-paddy'),
    ('dit_paddy_pathum', 'ปทุมธานี', 'thailand-paddy'),
]
IDS = [v[0] for v in VARIETIES]
LABEL = {v[0]: v[1] for v in VARIETIES}
HUB = {v[0]: v[2] for v in VARIETIES}
STALE_DAYS = 7          # no price newer than this: send nothing rather than old data
MULTICAST_MAX = 500     # LINE limit per multicast request
TH_MONTHS = ['ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.', 'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.']

# Number shortcuts match the menu cards under the chat: 1 rice price, 2 varieties, 3 fertilizer, 4 website, 0 stop.
CMD_PRICE = {'1', 'ราคา', 'ราคาล่าสุด', 'ราคาวันนี้', 'ราคาข้าว', 'price'}
CMD_PICK = {'2', 'เลือกพันธุ์', 'เลือก', 'เปลี่ยน', 'เปลี่ยนพันธุ์', 'เมนู', 'menu'}
CMD_FERT = {'3', 'ปุ๋ย', 'ราคาปุ๋ย', 'fertilizer'}
CMD_SITE = {'4', 'เว็บ', 'เว็บไซต์', 'rice.ag', 'web'}
CMD_STOP = {'0', 'หยุด', 'ยกเลิก', 'stop'}
THAI_DIGITS = str.maketrans('๐๑๒๓๔๕๖๗๘๙', '0123456789')
HELP = ('แตะเมนูด้านล่าง หรือพิมพ์ตัวเลข\n'
        '1 ราคาข้าวล่าสุด\n2 เลือกพันธุ์ข้าว\n3 ราคาปุ๋ย\n4 เว็บไซต์ rice.ag\n0 หยุดรับราคาข้าว')
CMD_START = {'เริ่ม', 'start'}
CMD_STATUS = {'สถานะ', 'status'}
CMD_ID = {'ไอดี', 'myid', 'id'}


class DataError(Exception):
    """The price file is missing, broken or too old to send."""


# ---------- formatting ----------

def thai_date(d):
    return f'{d.day} {TH_MONTHS[d.month - 1]} {d.year + 543}'


def thai_datetime(dt):
    dt = dt.astimezone(BKK)
    return f'{thai_date(dt.date())} เวลา {dt:%H:%M} น.'


def baht(n):
    return f'{n:,.0f}'


def schedule_text(mode, send_time):
    if mode == 'weekdays':
        return f'ทุกวันจันทร์–ศุกร์ เวลา {send_time} น.'
    if mode == 'new_data':
        return f'ทุกวันที่มีราคาใหม่ เวลา {send_time} น.'
    return f'ทุกวัน เวลา {send_time} น.'


def ordered(ids):
    """Keep only known varieties, in the fixed order, no duplicates."""
    s = set(ids or [])
    return [i for i in IDS if i in s]


# ---------- prices ----------

def _iso_utc(s):
    if not s:
        return None
    return datetime.datetime.fromisoformat(s.replace('Z', '+00:00'))


def parse_prices(raw, today=None):
    """Read rice.ag's prices.json into what the bot needs. Raises DataError if it can't be trusted."""
    if isinstance(raw, (bytes, str)):
        try:
            raw = json.loads(raw)
        except ValueError as e:
            raise DataError(f'prices.json is not valid JSON: {e}')
    try:
        series = raw['series']
    except (KeyError, TypeError):
        raise DataError('prices.json has no "series"')
    src = (raw.get('sources') or {}).get('dit') or {}
    name = src.get('name') or ''
    m = re.search(r'\(([^)]+)\)', name)
    out = dict(
        source_th=m.group(1) if m else (name or 'กรมการค้าภายใน'),
        source_url=src.get('url') or 'https://pricelist.dit.go.th/',
        updated=_iso_utc(src.get('last_ok')) or _iso_utc(raw.get('generated')),
        items={},
    )
    for sid in IDS:
        s = series.get(sid)
        if not s or not s.get('d') or not s.get('thb') or len(s['d']) != len(s['thb']):
            raise DataError(f'series {sid} missing or broken')
        pts = [(d, v) for d, v in zip(s['d'], s['thb']) if v is not None]
        if not pts:
            raise DataError(f'series {sid} has no prices')
        d, v = pts[-1]
        prev = pts[-2][1] if len(pts) > 1 else None
        out['items'][sid] = dict(id=sid, name=s.get('th') or LABEL[sid], thb=v, prev=prev,
                                 date=EPOCH + datetime.timedelta(days=d))
    newest = max(i['date'] for i in out['items'].values())
    out['newest'] = newest
    if today and (today - newest).days > STALE_DAYS:
        raise DataError(f'newest paddy price is {newest}, older than {STALE_DAYS} days')
    return out


def price_message(p, ids):
    """One text message with the chosen varieties, the source and both dates."""
    ids = ordered(ids) or IDS
    items = [p['items'][i] for i in ids]
    same_date = len({i['date'] for i in items}) == 1
    lines = ['🌾 ราคาข้าวเปลือก (ข้าวแห้ง ความชื้น 15%)']
    if same_date:
        lines.append(f'ราคา ณ วันที่ {thai_date(items[0]["date"])}')
    for it in items:
        lines.append('')
        lines.append(it['name'] + ('' if same_date else f' (ราคา ณ {thai_date(it["date"])})'))
        lines.append(f'{it["thb"] / 1000:,.2f} บาท/กก. · ตันละ {baht(it["thb"])} บาท')
        if it['prev'] is not None:
            diff = it['thb'] - it['prev']
            if diff > 0:
                lines.append(f'▲ +{baht(diff)} บาท/ตัน จากราคาครั้งก่อน')
            elif diff < 0:
                lines.append(f'▼ -{baht(-diff)} บาท/ตัน จากราคาครั้งก่อน')
            else:
                lines.append('เท่ากับราคาครั้งก่อน')
    host = urllib.parse.urlparse(p['source_url']).netloc or p['source_url']
    lines += ['', f'ที่มา: {p["source_th"]} ({host})']
    if p.get('updated'):
        lines.append(f'อัปเดตล่าสุด: {thai_datetime(p["updated"])}')
    hubs = {HUB[i] for i in ids}
    link = f'{SITE}/prices/{hubs.pop()}/' if len(hubs) == 1 else f'{SITE}/'
    lines += ['ราคาอ้างอิงขายส่ง โรงสีอาจรับซื้อต่ำกว่านี้ตามความชื้นและคุณภาพ',
              f'ดูกราฟและราคาย้อนหลัง: {link}',
              '',
              'พิมพ์ 2 เปลี่ยนพันธุ์ข้าว · 0 หยุดรับ']
    return {'type': 'text', 'text': '\n'.join(lines)}


WELCOME_ORDER = ['dit_paddy_hm', 'dit_paddy_pathum', 'dit_paddy_glu', 'dit_paddy', 'dit_paddy_supan']
WELCOME_FERT = (('46-0-0', 'ปุ๋ยยูเรีย 46-0-0'), ('16-20-0', 'ปุ๋ยสูตร 16-20-0'))


def welcome_message(p, f, ids, mode, send_time):
    """One message for a new (or unblocking) follower: today's prices at a glance, then what happens next.
    Built when they follow, so the numbers are always the latest. p or f may be None if a source is down."""
    lines = ['สวัสดีครับพี่น้องชาวนา 🌾 ยินดีต้อนรับสู่ Rice.ag ราคาข้าว-ปุ๋ยครับ']
    if p or f:
        srcs = ' / '.join(x for x in ('กรมการค้าภายใน' if p else '', f['src'].split()[0] if f else '') if x)
        lines += ['', f'📌 ราคาอ้างอิงล่าสุด ({srcs})']
        if p:
            items = [p['items'][i] for i in WELCOME_ORDER if i in chosen(ids)]
            same = len({i['date'] for i in items}) == 1
            if same:
                lines.append(f'ข้าวเปลือกแห้ง ราคา ณ {thai_date(items[0]["date"])}')
            for it in items:
                lines.append(f'• {it["name"]}: {it["thb"] / 1000:,.2f} บ./กก. ({baht(it["thb"])} บ./ตัน)'
                             + ('' if same else f' ณ {thai_date(it["date"])}'))
        if f:
            rows, where = dict(f['rows']), ('ขายส่ง กทม.' if 'ขายส่ง' in f['src'] else 'ขายปลีก')
            for k, nm in WELCOME_FERT:
                if k in rows:
                    lines.append(f'• {nm} ({where}): {baht(rows[k])} บ./กระสอบ')
            if f.get('month'):
                lines.append(f'ปุ๋ย ราคาเดือน {TH_MONTHS[f["month"].month - 1]} {f["month"].year + 543}')
    lines += ['', f'⏰ ระบบจะส่งราคาข้าวเปลือกให้ฟรี{schedule_text(mode, send_time)}',
              '👇 แตะ 4 ปุ่มใหญ่ใต้แชท ดูราคาข้าว ราคาปุ๋ย หรือเลือกพันธุ์ข้าวได้ตลอด 24 ชม.',
              '', '🛡️ ฟรี 100% ไม่ขอเลขบัตร ไม่ขอโอนเงิน']
    return text('\n'.join(lines), help_items())


# ---------- fertilizer (on request only; nothing to choose) ----------

FERT_ORDER = ['46-0-0', '16-20-0', '16-16-8', '15-15-15', '13-13-21', '18-46-0', '0-0-60', '21-0-0']
FERT_NAME = {'46-0-0': 'ยูเรีย', '18-46-0': 'DAP', '0-0-60': 'โพแทส'}
FERT_OAE_DAYS = 100     # OAE posts month M around the 18th of M+1; older than this and it has stopped updating
FERT_COOP_DAYS = 45     # the co-op list, used only if OAE is out of date


def parse_fert(raw, today):
    """rice.ag's fertilizer.json -> what the fertilizer reply needs: OAE Bangkok wholesale for the main formulas,
    or the Tha Bo co-op's retail list if OAE has fallen behind. Raises DataError if neither is current."""
    if isinstance(raw, (bytes, str)):
        try:
            raw = json.loads(raw)
        except ValueError as e:
            raise DataError(f'fertilizer.json is not valid JSON: {e}')
    F = raw if isinstance(raw, dict) else {}
    by = {f.get('npk'): f for f in F.get('formulas') or []}
    nat = F.get('national') or {}
    if nat.get('month') and (today - datetime.date.fromisoformat(nat['month'])).days <= FERT_OAE_DAYS:
        rows = [(k, by[k]['median']) for k in FERT_ORDER if k in by and by[k].get('src') == 'oae']
        if len(rows) >= 5:
            return dict(rows=rows, src='สศก. ราคาขายส่ง กทม.', month=datetime.date.fromisoformat(nat['month']),
                        updated=datetime.date.fromisoformat(nat['published']) if nat.get('published') else None,
                        retail_gap=F.get('retail_gap'))
    b = F.get('basis') or {}
    if b.get('date') and (today - datetime.date.fromisoformat(b['date'])).days <= FERT_COOP_DAYS:
        rows = [(k, by[k]['median']) for k in FERT_ORDER if k in by]
        if len(rows) >= 5:
            return dict(rows=rows, src='สหกรณ์ท่าบ่อ ราคาขายปลีก', month=None,
                        updated=datetime.date.fromisoformat(b['date']), retail_gap=None)
    raise DataError('no current fertilizer prices')


def fert_message(f):
    """Short and plain: when, where from, then formula and price."""
    top = f'อัปเดต {thai_date(f["updated"])}' if f['updated'] else ''
    if f['month']:
        top += f' · ราคาเดือน {TH_MONTHS[f["month"].month - 1]} {f["month"].year + 543}'
    lines = ['🌱 ราคาปุ๋ย บาท/กระสอบ 50 กก.', top.strip(), f'ที่มา: {f["src"]}', '']
    lines += [f'{k}{" " + FERT_NAME[k] if k in FERT_NAME else ""}  {baht(v)}' for k, v in f['rows']]
    if f.get('retail_gap'):
        lines += ['', f'ซื้อที่ร้านมักแพงกว่านี้ราว {f["retail_gap"]}%']
    lines.append(f'{SITE}/fertilizer/')
    return {'type': 'text', 'text': '\n'.join(l for l in lines if l is not None)}


# ---------- LINE message pieces ----------

def text(t, quick=None):
    m = {'type': 'text', 'text': t}
    if quick:
        m['quickReply'] = {'items': quick}
    return m


def picker_items():
    items = [{'type': 'action', 'action': {'type': 'postback', 'label': LABEL[i], 'data': f'a=toggle&v={i}',
                                           'displayText': LABEL[i]}} for i in IDS]
    items.append({'type': 'action', 'action': {'type': 'postback', 'label': 'ทุกพันธุ์', 'data': 'a=all',
                                               'displayText': 'ทุกพันธุ์'}})
    items.append({'type': 'action', 'action': {'type': 'postback', 'label': 'เสร็จแล้ว', 'data': 'a=done',
                                               'displayText': 'เสร็จแล้ว'}})
    return items


def help_items():
    return [{'type': 'action', 'action': {'type': 'message', 'label': label, 'text': t}}
            for label, t in (('1 ราคาข้าว', 'ราคา'), ('2 เลือกพันธุ์', 'เลือกพันธุ์'), ('3 ราคาปุ๋ย', 'ปุ๋ย'), ('4 rice.ag', 'เว็บ'))]


def chosen(ids):
    """The varieties a user gets: their choice, or all five when they haven't narrowed it."""
    return ordered(ids) or list(IDS)


def chosen_text(ids):
    ids = chosen(ids)
    names = '\n'.join(f'• {LABEL[i]}' for i in ids)
    return f'ตอนนี้เลือกไว้:\n{names}\n\nแตะชื่อพันธุ์เพื่อเพิ่มหรือเอาออก แล้วกด "เสร็จแล้ว"'


# ---------- webhook ----------

class Bot:
    """Handles LINE webhook events. store, line and get_prices are injected so tests need no cloud."""

    def __init__(self, store, line, get_prices, mode='daily', send_time='07:00', admin_id=None, log=print, get_fert=None):
        self.store, self.line, self.get_prices, self.get_fert = store, line, get_prices, get_fert
        self.mode, self.send_time, self.admin_id, self.log = mode, send_time, admin_id, log

    def handle(self, body):
        for ev in body.get('events', []):
            try:
                self.event(ev)
            except Exception as e:  # one bad event must not drop the others
                self.log(f'event failed: {type(e).__name__}: {e}')

    def event(self, ev):
        src = ev.get('source') or {}
        if src.get('type') != 'user' or not src.get('userId'):
            return  # groups and rooms are not supported
        uid, token, kind = src['userId'], ev.get('replyToken'), ev.get('type')
        if kind == 'follow':
            self.store.follow(uid)
            cur = ordered((self.store.get(uid) or {}).get('varieties'))
            if not cur:                       # new followers get every variety until they narrow it
                cur = list(IDS)
                self.store.update(uid, varieties=cur, active=True)
            # Value first, no setup: one message with today's prices, built now so it is never stale (free reply).
            msgs = [welcome_message(self.prices_or_none(), self.fert_or_none(), cur, self.mode, self.send_time)]
            self.reply(token, msgs)
        elif kind == 'unfollow':
            self.store.update(uid, active=False)
        elif kind == 'postback':
            self.postback(uid, token, (ev.get('postback') or {}).get('data', ''))
        elif kind == 'message' and (ev.get('message') or {}).get('type') == 'text':
            self.command(uid, token, ev['message'].get('text', ''))

    def postback(self, uid, token, data):
        q = dict(urllib.parse.parse_qsl(data))
        sub = self.store.get(uid) or {}
        cur = ordered(sub.get('varieties'))
        a = q.get('a')
        if a == 'toggle' and q.get('v') in IDS:
            v = q['v']
            cur = ordered([i for i in cur if i != v] if v in cur else cur + [v])
            self.store.update(uid, varieties=cur, active=True)
            self.reply(token, [text(chosen_text(cur), picker_items())])
        elif a == 'all':
            self.store.update(uid, varieties=list(IDS), active=True)
            self.reply(token, [text(chosen_text(IDS), picker_items())])
        elif a == 'done':
            self.done(uid, token, cur)

    def done(self, uid, token, cur):
        cur = chosen(cur)            # nothing ticked means all five
        self.store.update(uid, varieties=cur, active=True)
        names = ', '.join(LABEL[i] for i in cur)
        msgs = [text(f'เรียบร้อย ✅ จะส่งราคาให้{schedule_text(self.mode, self.send_time)}\n'
                     f'พันธุ์ที่เลือก: {names}\n'
                     'พิมพ์ "ราคา" เพื่อดูราคาได้ทุกเมื่อ')]
        p = self.prices_or_none()
        if p:
            msgs.append(price_message(p, cur))
        self.reply(token, msgs)

    def command(self, uid, token, raw):
        t = raw.strip().lower().translate(THAI_DIGITS)
        sub = self.store.get(uid) or {}
        cur = ordered(sub.get('varieties'))
        if t in CMD_PICK:
            self.reply(token, [text(chosen_text(cur), picker_items())])
        elif t in CMD_PRICE:
            p = self.prices_or_none()
            if p:
                self.reply(token, [price_message(p, cur or IDS)])
            else:
                self.reply(token, [text('ขออภัย ดึงราคาไม่ได้ในขณะนี้ ลองใหม่อีกครั้งภายหลัง', help_items())])
        elif t in CMD_FERT:
            try:
                self.reply(token, [fert_message(self.get_fert())])
            except Exception as e:
                self.log(f'fertilizer unavailable: {type(e).__name__}: {e}')
                self.reply(token, [text('ขออภัย ดึงราคาปุ๋ยไม่ได้ในขณะนี้ ลองใหม่อีกครั้งภายหลัง', help_items())])
        elif t in CMD_STOP:
            self.store.update(uid, active=False)
            self.reply(token, [text('หยุดส่งราคาแล้ว พิมพ์ "เริ่ม" เมื่อต้องการรับราคาอีกครั้ง', help_items())])
        elif t in CMD_SITE:
            self.reply(token, [text(f'กราฟและราคาย้อนหลังทุกพันธุ์: {SITE}/', help_items())])
        elif t in CMD_START:
            self.store.update(uid, varieties=chosen(cur), active=True)
            self.reply(token, [text(f'เริ่มส่งราคาอีกครั้ง {schedule_text(self.mode, self.send_time)}', help_items())])
        elif t in CMD_ID:
            self.reply(token, [text(uid)])  # your own LINE user ID, for the admin setting in deploy.sh
        elif t in CMD_STATUS and self.admin_id and uid == self.admin_id:
            self.reply(token, [text(self.status())])
        else:
            self.reply(token, [text(HELP, help_items())])

    def status(self):
        subs = self.store.active()
        meta = self.store.get_meta() or {}
        try:
            limit, used = self.line.quota()
            q = f'{used}/{limit}' if limit is not None else f'{used} (ไม่จำกัด)'
        except Exception as e:
            q = f'อ่านไม่ได้ ({type(e).__name__})'
        last = meta.get('last_send_date') or '-'
        return (f'ผู้รับราคา: {len(subs)} คน\nข้อความเดือนนี้: {q}\n'
                f'ส่งล่าสุด: {last} ({meta.get("last_sent", 0)} คน, ข้าม {meta.get("last_skipped", 0)} คน)')

    def fert_or_none(self):
        if not self.get_fert:
            return None
        try:
            return self.get_fert()
        except Exception as e:
            self.log(f'fertilizer unavailable: {type(e).__name__}: {e}')
            return None

    def prices_or_none(self):
        try:
            return self.get_prices()
        except Exception as e:
            self.log(f'prices unavailable: {type(e).__name__}: {e}')
            return None

    def reply(self, token, messages):
        if token:
            self.line.reply(token, messages[:5])


# ---------- daily send ----------

def morning_unit(day):
    """LINE statistics unit shared by every batch of one morning's send, e.g. morning_20261221 (Bangkok date).
    One unit for all varieties so the day's opens pass LINE's 20-user privacy floor."""
    return f'morning_{day:%Y%m%d}'


def daily_send(store, line, get_prices, mode='weekdays', now=None, log=print):
    """Send each active subscriber one message with their varieties. Safe to retry the same day."""
    now = (now or datetime.datetime.now(datetime.timezone.utc)).astimezone(BKK)
    today = now.date()
    if mode == 'weekdays' and today.weekday() >= 5:
        # Saturday or Sunday in Bangkok: a manual or misfired run sends nothing and uses no allowance
        return dict(status='skipped', reason='weekend')
    meta = store.get_meta() or {}
    if meta.get('last_send_date') == today.isoformat():
        return dict(status='skipped', reason='already sent today')
    p = get_prices()                     # raises if the data is missing, broken or stale
    if (today - p['newest']).days > STALE_DAYS:
        raise DataError(f'newest paddy price is {p["newest"]}, older than {STALE_DAYS} days')
    if mode == 'new_data' and meta.get('last_price_date') == p['newest'].isoformat():
        return dict(status='skipped', reason='no new price since last send')

    subs = store.active()                 # anyone who hasn't narrowed their choice gets all five
    subs.sort(key=lambda x: str(x[1].get('created') or ''))   # oldest subscribers first if the allowance runs short
    limit, used = line.quota()
    room = len(subs) if limit is None else max(0, limit - used)
    skipped = subs[room:]
    subs = subs[:room]
    if skipped:
        log(f'WARNING: monthly LINE allowance short: {len(skipped)} subscribers not sent today ({used}/{limit} used)')

    groups = {}
    for uid, s in subs:
        groups.setdefault(tuple(chosen(s.get('varieties'))), []).append(uid)
    sent, unit = 0, morning_unit(today)
    for key, uids in sorted(groups.items()):
        msg = price_message(p, list(key))
        for n in range(0, len(uids), MULTICAST_MAX):
            chunk = uids[n:n + MULTICAST_MAX]
            # same key on a retry today, so LINE drops the duplicate instead of sending twice
            retry_key = str(uuid.uuid5(uuid.NAMESPACE_URL, f'rice.ag/{today}/{",".join(key)}/{n}'))
            try:
                line.multicast(chunk, [msg], retry_key, unit=unit)
            except UnitRejected as e:
                # the statistics tag must never cost farmers their prices: send this and later batches without it
                log(f'WARNING: LINE refused the statistics unit {unit}, sending without it: {e}')
                unit = None
                line.multicast(chunk, [msg], str(uuid.uuid5(uuid.NAMESPACE_URL, f'rice.ag/{today}/{",".join(key)}/{n}/nounit')))
            sent += len(chunk)
    store.set_meta(last_send_date=today.isoformat(), last_price_date=p['newest'].isoformat(),
                   last_sent=sent, last_skipped=len(skipped))
    return dict(status='sent', sent=sent, skipped=len(skipped), groups=len(groups), price_date=p['newest'].isoformat(),
                unit=unit)
