"""Offline tests for the LINE bot, using rice.ag's real prices.json. Run: python3 linebot/test_bot.py"""
import base64
import copy
import datetime
import hashlib
import hmac
import json
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bot  # noqa: E402
from line_api import valid_signature  # noqa: E402
from store import MemoryStore  # noqa: E402

RAW = json.loads((HERE.parent / 'src/static/data/prices.json').read_text(encoding='utf-8'))
NEWEST = max(bot.EPOCH + datetime.timedelta(days=RAW['series'][i]['d'][-1]) for i in bot.IDS)
FERT = json.loads((HERE.parent / 'src/static/data/fertilizer.json').read_text(encoding='utf-8'))
FERT_DAY = datetime.date.fromisoformat(FERT['national']['published'])     # the day OAE posted its newest month


def fert():
    return bot.parse_fert(FERT, FERT_DAY)


def prices():
    return bot.parse_prices(RAW, today=NEWEST)


class FakeLine:
    def __init__(self, limit=None, used=0):
        self.replies, self.casts, self.limit, self.used = [], [], limit, used
        self.units, self.quota_calls = [], 0

    def reply(self, token, messages):
        assert 1 <= len(messages) <= 5
        self.replies.append((token, messages))

    def multicast(self, user_ids, messages, retry_key, unit=None):
        assert len(user_ids) <= 500
        self.casts.append((list(user_ids), messages, retry_key))
        self.units.append(unit)
        return 'ok'

    def quota(self):
        self.quota_calls += 1
        return self.limit, self.used


class UnitRefusingLine(FakeLine):
    """A channel where LINE answers 400 to customAggregationUnits."""
    def multicast(self, user_ids, messages, retry_key, unit=None):
        if unit:
            raise bot.UnitRejected('400: invalid customAggregationUnits')
        return super().multicast(user_ids, messages, retry_key)


def first_weekday_after(day):
    day += datetime.timedelta(days=1)
    while day.weekday() >= 5:
        day += datetime.timedelta(days=1)
    return day


def ev(kind, uid='U1', **extra):
    e = {'type': kind, 'replyToken': f'rt-{kind}', 'source': {'type': 'user', 'userId': uid}}
    e.update(extra)
    return e


def msg(t, uid='U1'):
    return ev('message', uid, message={'type': 'text', 'text': t})


def pb(data, uid='U1'):
    return ev('postback', uid, postback={'data': data})


class Prices(unittest.TestCase):
    def test_parses_all_five_with_source_and_dates(self):
        p = prices()
        self.assertEqual(set(p['items']), set(bot.IDS))
        self.assertEqual(p['source_th'], 'กรมการค้าภายใน')
        self.assertIn('dit.go.th', p['source_url'])
        self.assertIsNotNone(p['updated'])
        for it in p['items'].values():
            self.assertGreater(it['thb'], 1000)   # baht per tonne
            self.assertTrue(it['name'].startswith('ข้าวเปลือก'))

    def test_message_has_price_source_and_both_dates(self):
        p = prices()
        it = p['items']['dit_paddy']
        t = bot.price_message(p, ['dit_paddy'])['text']
        self.assertIn(it['name'], t)
        self.assertIn(f'{it["thb"] / 1000:,.2f} บาท/กก.', t)
        self.assertIn(f'ตันละ {it["thb"]:,.0f} บาท', t)
        self.assertIn(f'ราคา ณ วันที่ {bot.thai_date(it["date"])}', t)
        self.assertIn('ที่มา: กรมการค้าภายใน (pricelist.dit.go.th)', t)
        self.assertIn('อัปเดตล่าสุด: ' + bot.thai_datetime(p['updated']), t)
        self.assertIn('https://rice.ag/prices/thailand-paddy/', t)
        self.assertNotIn(p['items']['dit_paddy_hm']['name'], t)

    def test_all_varieties_link_home_and_fit_one_message(self):
        p = prices()
        t = bot.price_message(p, bot.IDS)['text']
        for i in bot.IDS:
            self.assertIn(p['items'][i]['name'], t)
        self.assertIn('https://rice.ag/\n', t)
        self.assertLess(len(t), 5000)

    def test_change_arrows(self):
        raw = copy.deepcopy(RAW)
        s = raw['series']['dit_paddy']
        s['thb'][-2], s['thb'][-1] = 10000, 9900
        t = bot.price_message(bot.parse_prices(raw), ['dit_paddy'])['text']
        self.assertIn('▼ -100 บาท/ตัน จากราคาครั้งก่อน', t)
        s['thb'][-1] = 10000
        t = bot.price_message(bot.parse_prices(raw), ['dit_paddy'])['text']
        self.assertIn('เท่ากับราคาครั้งก่อน', t)

    def test_thai_dates(self):
        self.assertEqual(bot.thai_date(datetime.date(2026, 12, 9)), '9 ธ.ค. 2569')
        dt = datetime.datetime(2026, 12, 11, 3, 45, tzinfo=datetime.timezone.utc)
        self.assertEqual(bot.thai_datetime(dt), '11 ธ.ค. 2569 เวลา 10:45 น.')

    def test_stale_or_broken_data_refused(self):
        with self.assertRaises(bot.DataError):
            bot.parse_prices(RAW, today=NEWEST + datetime.timedelta(days=bot.STALE_DAYS + 1))
        with self.assertRaises(bot.DataError):
            bot.parse_prices(b'{not json')
        raw = copy.deepcopy(RAW)
        del raw['series']['dit_paddy_hm']
        with self.assertRaises(bot.DataError):
            bot.parse_prices(raw)


class Signature(unittest.TestCase):
    def test_signature(self):
        body = b'{"events":[]}'
        sig = base64.b64encode(hmac.new(b'secret', body, hashlib.sha256).digest()).decode()
        self.assertTrue(valid_signature('secret', body, sig))
        self.assertFalse(valid_signature('other', body, sig))
        self.assertFalse(valid_signature('secret', body, ''))


class Webhook(unittest.TestCase):
    def setUp(self):
        self.store, self.line = MemoryStore(), FakeLine(limit=300, used=12)
        self.bot = bot.Bot(self.store, self.line, prices, admin_id='UADMIN', log=lambda *a: None, get_fert=fert)

    def send(self, *events):
        self.bot.handle({'events': list(events)})
        return self.line.replies[-1][1]

    def test_buttons_within_line_limits(self):
        items = bot.picker_items()
        self.assertLessEqual(len(items), 13)
        for it in items:
            self.assertLessEqual(len(it['action']['label']), 20)
            self.assertLessEqual(len(it['action']['data']), 300)

    def test_follow_defaults_to_all_then_narrow(self):
        m = self.send(ev('follow'))
        self.assertEqual(self.store.get('U1')['varieties'], bot.IDS)      # every variety by default
        self.assertTrue(self.store.get('U1')['active'])
        self.assertEqual(len(m), 1)                                        # one welcome with today's prices
        self.assertIn('quickReply', m[0])
        for i in bot.IDS:
            self.assertIn(f"• {prices()['items'][i]['name']}:", m[0]['text'])
        self.assertIn('ปุ๋ยยูเรีย 46-0-0', m[0]['text'])
        self.assertIn('ทุกวัน เวลา 07:00 น.', m[0]['text'])
        self.assertNotIn('ไม่ขายของ', m[0]['text'])
        for v in ('dit_paddy', 'dit_paddy_supan', 'dit_paddy_hm', 'dit_paddy_pathum'):
            m = self.send(pb(f'a=toggle&v={v}'))                         # tap to take a variety out
        self.assertEqual(self.store.get('U1')['varieties'], ['dit_paddy_glu'])
        self.assertIn('ข้าวเหนียว', m[0]['text'])
        m = self.send(pb('a=done'))
        self.assertEqual(len(m), 2)
        self.assertIn('เรียบร้อย', m[0]['text'])
        self.assertIn('ข้าวเปลือกเหนียว', m[1]['text'])
        self.assertNotIn('หอมมะลิ', m[1]['text'])

    def test_all_button_and_done_without_choice(self):
        self.send(ev('follow'))
        for v in bot.IDS:
            self.send(pb(f'a=toggle&v={v}'))
        self.assertEqual(self.store.get('U1')['varieties'], [])
        m = self.send(pb('a=done'))                                       # nothing ticked means all five
        self.assertIn('เรียบร้อย', m[0]['text'])
        self.assertEqual(self.store.get('U1')['varieties'], bot.IDS)
        self.send(pb('a=toggle&v=dit_paddy'), pb('a=all'))
        self.assertEqual(self.store.get('U1')['varieties'], bot.IDS)

    def test_follow_without_fertilizer_data_still_welcomes(self):
        def broken():
            raise ValueError('no data')
        line = FakeLine(limit=300, used=12)
        bot.Bot(MemoryStore(), line, prices, log=lambda *a: None, get_fert=broken).handle({'events': [ev('follow')]})
        m = line.replies[-1][1]
        self.assertEqual(len(m), 1)
        self.assertNotIn('ปุ๋ยยูเรีย', m[0]['text'])
        self.assertIn(f"• {prices()['items']['dit_paddy_hm']['name']}:", m[0]['text'])
        self.assertIn('quickReply', m[0])

    def test_returning_follower_keeps_their_choice(self):
        self.send(ev('follow'), pb('a=toggle&v=dit_paddy'))
        self.bot.handle({'events': [ev('unfollow')]})
        m = self.send(ev('follow'))
        self.assertNotIn('dit_paddy', self.store.get('U1')['varieties'])
        self.assertNotIn(f"• {prices()['items']['dit_paddy']['name']}:", m[0]['text'])   # only their varieties
        self.assertIn(f"• {prices()['items']['dit_paddy_hm']['name']}:", m[0]['text'])

    def test_commands(self):
        self.send(ev('follow'))
        self.assertIn('ข้าวเปลือกเจ้า', self.send(msg(' ราคา '))[0]['text'])
        self.send(msg('หยุด'))
        self.assertFalse(self.store.get('U1')['active'])
        self.send(msg('เริ่ม'))
        self.assertTrue(self.store.get('U1')['active'])
        self.assertIn('quickReply', self.send(msg('เลือกพันธุ์'))[0])
        self.assertIn('1 ราคาข้าวล่าสุด', self.send(msg('สวัสดี'))[0]['text'])

    def test_number_shortcuts_including_thai_digits(self):
        self.send(ev('follow'))
        self.assertIn('ข้าวเปลือกหอมมะลิ', self.send(msg('1'))[0]['text'])
        self.assertIn('ข้าวเปลือกหอมมะลิ', self.send(msg('๑'))[0]['text'])
        self.assertIn('quickReply', self.send(msg('2'))[0])
        self.assertIn('ราคาปุ๋ย', self.send(msg('3'))[0]['text'])
        self.assertIn('https://rice.ag/', self.send(msg('4'))[0]['text'])
        self.send(msg('๐'))
        self.assertFalse(self.store.get('U1')['active'])
        footer = self.send(msg('1'))[0]['text'].splitlines()[-1]
        self.assertEqual(footer, 'พิมพ์ 2 เปลี่ยนพันธุ์ข้าว · 0 หยุดรับ')

    def test_quick_reply_labels_within_limit(self):
        for it in bot.help_items():
            self.assertLessEqual(len(it['action']['label']), 20)

    def test_price_for_someone_who_has_not_chosen_shows_all(self):
        t = self.send(msg('ราคา', uid='U9'))[0]['text']
        for i in bot.IDS:
            self.assertIn(prices()['items'][i]['name'], t)

    def test_myid_returns_own_user_id(self):
        self.assertEqual(self.send(msg('ไอดี', uid='Uabc123'))[0]['text'], 'Uabc123')

    def test_status_only_for_admin(self):
        self.send(ev('follow'), pb('a=all'))
        self.assertNotIn('ผู้รับราคา', self.send(msg('สถานะ'))[0]['text'])
        t = self.send(msg('สถานะ', uid='UADMIN'))[0]['text']
        self.assertIn('ผู้รับราคา: 1 คน', t)
        self.assertIn('12/300', t)

    def test_unfollow_and_groups(self):
        self.send(ev('follow'), pb('a=all'))
        self.bot.handle({'events': [ev('unfollow')]})
        self.assertFalse(self.store.get('U1')['active'])
        n = len(self.line.replies)
        g = msg('ราคา'); g['source'] = {'type': 'group', 'groupId': 'C1', 'userId': 'U1'}
        self.bot.handle({'events': [g]})
        self.assertEqual(len(self.line.replies), n)

    def test_price_outage_reply(self):
        def broken():
            raise bot.DataError('down')
        b = bot.Bot(self.store, self.line, broken, log=lambda *a: None)
        b.handle({'events': [msg('ราคา')]})
        self.assertIn('ขออภัย', self.line.replies[-1][1][0]['text'])


class Fertilizer(unittest.TestCase):
    def test_message_is_short_dated_and_sourced(self):
        t = bot.fert_message(fert())['text']
        lines = t.splitlines()
        self.assertEqual(lines[0], '🌱 ราคาปุ๋ย บาท/กระสอบ 50 กก.')
        self.assertTrue(lines[1].startswith('อัปเดต ') and 'ราคาเดือน' in lines[1], lines[1])
        self.assertEqual(lines[2], 'ที่มา: สศก. ราคาขายส่ง กทม.')
        urea = next(f for f in FERT['formulas'] if f['npk'] == '46-0-0')
        self.assertIn(f"46-0-0 ยูเรีย  {urea['median']:,}", t)
        import re
        self.assertEqual(sum(1 for l in lines if re.match(r'\d+-\d+-\d+ ', l)), 8)   # the 8 OAE formulas, nothing to choose
        self.assertLess(len(t), 500)

    def test_falls_back_to_the_coop_then_refuses(self):
        later = FERT_DAY + datetime.timedelta(days=200)                     # OAE stopped updating
        f = copy.deepcopy(FERT)
        f['basis']['date'] = (later - datetime.timedelta(days=3)).isoformat()
        r = bot.parse_fert(f, later)
        self.assertEqual(r['src'], 'สหกรณ์ท่าบ่อ ราคาขายปลีก')
        with self.assertRaises(bot.DataError):
            bot.parse_fert(FERT, later)                                    # co-op list too old as well
        with self.assertRaises(bot.DataError):
            bot.parse_fert(b'{oops', FERT_DAY)

    def test_button_and_outage(self):
        store, line = MemoryStore(), FakeLine()
        b = bot.Bot(store, line, prices, log=lambda *a: None, get_fert=fert)
        b.handle({'events': [msg('ปุ๋ย')]})
        self.assertIn('ที่มา: สศก.', line.replies[-1][1][0]['text'])
        def broken():
            raise bot.DataError('down')
        bot.Bot(store, line, prices, log=lambda *a: None, get_fert=broken).handle({'events': [msg('3')]})
        self.assertIn('ขออภัย ดึงราคาปุ๋ยไม่ได้', line.replies[-1][1][0]['text'])


class Daily(unittest.TestCase):
    # 00:00 UTC = 07:00 Bangkok on the first weekday after the newest price, so the weekday guard never interferes
    NOW = datetime.datetime.combine(first_weekday_after(NEWEST), datetime.time(0, 0), datetime.timezone.utc)

    def subscribe(self, store, uid, varieties, active=True, created=None):
        store.update(uid, varieties=varieties, active=active,
                     created=created or datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc))

    def test_groups_retry_keys_and_once_a_day(self):
        store, line = MemoryStore(), FakeLine(limit=300, used=0)
        self.subscribe(store, 'A', ['dit_paddy_hm'])
        self.subscribe(store, 'B', ['dit_paddy_hm'])
        self.subscribe(store, 'C', bot.IDS)
        self.subscribe(store, 'D', ['dit_paddy'], active=False)    # stopped
        self.subscribe(store, 'E', [])                               # never narrowed it: gets all five
        r = bot.daily_send(store, line, prices, now=self.NOW, log=lambda *a: None)
        self.assertEqual((r['status'], r['sent'], r['groups']), ('sent', 4, 2))
        sent_to = sorted(u for c in line.casts for u in c[0])
        self.assertEqual(sent_to, ['A', 'B', 'C', 'E'])
        hm = [c for c in line.casts if 'A' in c[0]][0]
        self.assertIn('ข้าวเปลือกหอมมะลิ', hm[1][0]['text'])
        self.assertNotIn('ข้าวเปลือกเหนียว', hm[1][0]['text'])
        keys = [c[2] for c in line.casts]
        self.assertEqual(len(set(keys)), len(keys))
        again = bot.daily_send(store, line, prices, now=self.NOW, log=lambda *a: None)
        self.assertEqual(again['status'], 'skipped')
        self.assertEqual(len(line.casts), 2)

    def test_same_retry_keys_if_the_day_is_rerun(self):
        def run():
            store, line = MemoryStore(), FakeLine()
            self.subscribe(store, 'A', ['dit_paddy'])
            bot.daily_send(store, line, prices, now=self.NOW, log=lambda *a: None)
            return line.casts[0][2]
        self.assertEqual(run(), run())

    def test_allowance_short_sends_oldest_first(self):
        store, line = MemoryStore(), FakeLine(limit=300, used=299)
        for i, uid in enumerate(['new', 'old', 'mid']):
            day = {'new': 9, 'old': 1, 'mid': 5}[uid]
            self.subscribe(store, uid, ['dit_paddy'], created=datetime.datetime(2026, 12, day, tzinfo=datetime.timezone.utc))
        r = bot.daily_send(store, line, prices, now=self.NOW, log=lambda *a: None)
        self.assertEqual((r['sent'], r['skipped']), (1, 2))
        self.assertEqual(line.casts[0][0], ['old'])
        self.assertEqual(store.get_meta()['last_skipped'], 2)

    def test_chunks_of_500(self):
        store, line = MemoryStore(), FakeLine()
        for n in range(600):
            self.subscribe(store, f'U{n:04d}', ['dit_paddy'])
        r = bot.daily_send(store, line, prices, now=self.NOW, log=lambda *a: None)
        self.assertEqual(r['sent'], 600)
        self.assertEqual([len(c[0]) for c in line.casts], [500, 100])

    def test_new_data_mode_skips_repeat_price(self):
        store, line = MemoryStore(), FakeLine()
        self.subscribe(store, 'A', ['dit_paddy'])
        store.set_meta(last_send_date='2000-01-01', last_price_date=NEWEST.isoformat())
        r = bot.daily_send(store, line, prices, mode='new_data', now=self.NOW, log=lambda *a: None)
        self.assertEqual(r['status'], 'skipped')
        self.assertEqual(line.casts, [])
        r = bot.daily_send(store, line, prices, mode='daily', now=self.NOW, log=lambda *a: None)
        self.assertEqual(r['sent'], 1)

    def test_weekend_in_bangkok_sends_nothing(self):
        # Fri 23:30 UTC is Sat 06:30 in Bangkok; Sat and Sun 07:00 Bangkok; all skipped without touching LINE
        for when in (datetime.datetime(2026, 12, 18, 23, 30, tzinfo=datetime.timezone.utc),
                     datetime.datetime(2026, 12, 19, 0, 0, tzinfo=datetime.timezone.utc),
                     datetime.datetime(2026, 12, 20, 0, 0, tzinfo=datetime.timezone.utc)):
            store, line = MemoryStore(), FakeLine()
            self.subscribe(store, 'A', ['dit_paddy'])
            def no_prices():
                raise AssertionError('prices fetched on a weekend')
            r = bot.daily_send(store, line, no_prices, now=when, log=lambda *a: None)
            self.assertEqual(r, {'status': 'skipped', 'reason': 'weekend'}, when)
            self.assertEqual((line.casts, line.quota_calls), ([], 0))
            self.assertFalse(store.get_meta())                          # nothing recorded as sent

    def test_monday_morning_sends(self):
        # Sun 23:30 UTC is Mon 06:30 in Bangkok: a weekday
        when = datetime.datetime(2026, 12, 20, 23, 30, tzinfo=datetime.timezone.utc)
        store, line = MemoryStore(), FakeLine()
        self.subscribe(store, 'A', ['dit_paddy'])
        p = bot.parse_prices(RAW, NEWEST)
        p['newest'] = datetime.date(2026, 12, 18)
        r = bot.daily_send(store, line, lambda: p, now=when, log=lambda *a: None)
        self.assertEqual((r['status'], r['unit']), ('sent', 'morning_20261221'))

    def test_daily_mode_still_sends_on_weekends(self):
        store, line = MemoryStore(), FakeLine()
        self.subscribe(store, 'A', ['dit_paddy'])
        sat = datetime.datetime(2026, 12, 19, 0, 0, tzinfo=datetime.timezone.utc)
        p = bot.parse_prices(RAW, NEWEST)
        p['newest'] = datetime.date(2026, 12, 18)
        r = bot.daily_send(store, line, lambda: p, mode='daily', now=sat, log=lambda *a: None)
        self.assertEqual(r['sent'], 1)

    def test_every_batch_carries_the_same_morning_unit(self):
        store, line = MemoryStore(), FakeLine()
        for n in range(650):
            self.subscribe(store, f'U{n:04d}', ['dit_paddy'])            # one group, two chunks
        self.subscribe(store, 'HM', ['dit_paddy_hm'])
        self.subscribe(store, 'ALL', [])
        r = bot.daily_send(store, line, prices, now=self.NOW, log=lambda *a: None)
        unit = 'morning_' + self.NOW.astimezone(bot.BKK).strftime('%Y%m%d')
        self.assertEqual(len(line.casts), 4)
        self.assertEqual(line.units, [unit] * 4)
        self.assertEqual(r['unit'], unit)
        self.assertRegex(unit, r'^[A-Za-z0-9_]{1,30}$')

    def test_unit_refused_still_sends_everyone_without_it(self):
        store, line, logs = MemoryStore(), UnitRefusingLine(), []
        for uid, v in (('A', ['dit_paddy']), ('B', ['dit_paddy_hm']), ('C', [])):
            self.subscribe(store, uid, v)
        r = bot.daily_send(store, line, prices, now=self.NOW, log=logs.append)
        self.assertEqual((r['status'], r['sent'], r['unit']), ('sent', 3, None))
        self.assertEqual(sorted(u for c in line.casts for u in c[0]), ['A', 'B', 'C'])
        self.assertEqual(line.units, [None] * 3)
        self.assertTrue(any('statistics unit' in m for m in logs))

    def test_weekday_wording(self):
        self.assertEqual(bot.schedule_text('weekdays', '07:00'), 'ทุกวันจันทร์–ศุกร์ เวลา 07:00 น.')
        line = FakeLine()
        bot.Bot(MemoryStore(), line, prices, mode='weekdays', log=lambda *a: None).handle({'events': [ev('follow')]})
        self.assertIn('ทุกวันจันทร์–ศุกร์ เวลา 07:00 น.', line.replies[-1][1][0]['text'])

    def test_stale_data_sends_nothing(self):
        store, line = MemoryStore(), FakeLine()
        self.subscribe(store, 'A', ['dit_paddy'])
        late = self.NOW + datetime.timedelta(days=bot.STALE_DAYS + 2)
        with self.assertRaises(bot.DataError):
            bot.daily_send(store, line, lambda: bot.parse_prices(RAW), now=late, log=lambda *a: None)
        self.assertEqual(line.casts, [])


class RichMenu(unittest.TestCase):
    def test_menu_object_and_image_meet_line_rules(self):
        import richmenu
        from PIL import Image
        m = richmenu.menu()
        self.assertLessEqual(len(m['chatBarText']), 14)
        self.assertEqual((m['size']['width'], m['size']['height']), (2500, 1686))
        self.assertEqual(sum(a['bounds']['width'] * a['bounds']['height'] for a in m['areas']), 2500 * 1686)
        for a in m['areas']:
            b = a['bounds']
            self.assertLessEqual(b['x'] + b['width'], 2500)
            self.assertLessEqual(b['y'] + b['height'], 1686)
            self.assertLessEqual(len(a['action']['label']), 20)
        texts = [a['action'].get('text') for a in m['areas']]
        self.assertIn(texts[0], bot.CMD_PRICE)
        self.assertIn(texts[1], bot.CMD_PICK)
        self.assertIn(texts[2], bot.CMD_FERT)
        with Image.open(richmenu.IMAGE) as im:
            self.assertEqual(im.size, (2500, 1686))
        self.assertLess(richmenu.IMAGE.stat().st_size, 1024 * 1024)

    def test_new_menu_is_live_before_old_one_is_deleted(self):
        import richmenu
        calls = []

        def fake_call(method, url, token, body=None, ctype='application/json'):
            calls.append((method, url.split('/v2/bot')[1], ctype))
            if url.endswith('/richmenu/list'):
                return {'richmenus': [{'richMenuId': 'old1', 'name': richmenu.NAME},
                                      {'richMenuId': 'other', 'name': 'someone-else'}]}
            if method == 'POST' and url.endswith('/richmenu'):
                return {'richMenuId': 'new1'}
            return {}
        orig, richmenu.call = richmenu.call, fake_call
        os.environ['LINE_TOKEN'] = 't'
        try:
            richmenu.main()
        finally:
            richmenu.call = orig
        self.assertEqual([c[:2] for c in calls], [
            ('GET', '/richmenu/list'), ('POST', '/richmenu'), ('POST', '/richmenu/new1/content'),
            ('POST', '/user/all/richmenu/new1'), ('DELETE', '/richmenu/old1')])
        self.assertEqual(calls[2][2], 'image/png')


if __name__ == '__main__':
    unittest.main(verbosity=1)


class Report(unittest.TestCase):
    """report.py: open rate from LINE's per-unit statistics."""
    def fake(self, delivered, overview, clicks=None, agg_status=200):
        def get(path):
            if path.startswith('/message/delivery/multicast'):
                return 200, {'status': 'ready', 'success': delivered}
            self.assertIn('customAggregationUnit=morning_20261221', path)
            self.assertIn('from=20261221', path)
            self.assertIn('to=20261222', path)
            if agg_status != 200:
                return agg_status, {'message': 'not allowed'}
            return 200, {'overview': overview, 'messages': [], 'clicks': clicks or []}
        return get

    def test_populated(self):
        import report
        r = report.day_row(datetime.date(2026, 12, 21), self.fake(
            55, {'uniqueImpression': 41, 'uniqueClick': 22, 'uniqueMediaPlayed': None, 'uniqueMediaPlayed100Percent': None},
            [{'seq': 1, 'url': 'https://rice.ag/', 'click': 30, 'uniqueClick': 22, 'uniqueClickOfRequest': None}]))
        self.assertEqual((r['delivered'], r['opens'], r['clicks']), (55, 41, 22))
        self.assertAlmostEqual(r['rate'], 41 / 55)
        self.assertEqual(r['links'], [('https://rice.ag/', 22)])
        self.assertEqual(r['note'], '')

    def test_below_privacy_threshold(self):
        import io, contextlib, report
        r = report.day_row(datetime.date(2026, 12, 21), self.fake(
            55, {'uniqueImpression': None, 'uniqueClick': None, 'uniqueMediaPlayed': None, 'uniqueMediaPlayed100Percent': None}))
        self.assertEqual((r['opens'], r['rate']), (None, None))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            report.print_row(r)
        self.assertIn('<20 (hidden by LINE privacy threshold)', out.getvalue())

    def test_statistics_error_is_reported_not_raised(self):
        import report
        r = report.day_row(datetime.date(2026, 12, 21), self.fake(55, {}, agg_status=403))
        self.assertIsNone(r['opens'])
        self.assertIn('HTTP 403', r['note'])

    def test_weekdays_back_skips_weekends(self):
        import report
        days = report.weekdays_back(5, datetime.date(2026, 12, 21))     # a Monday
        self.assertEqual([d.isoformat() for d in days], ['2026-12-14', '2026-12-15', '2026-12-16', '2026-12-17', '2026-12-18'])
        self.assertEqual(report.unit_name(datetime.date(2026, 12, 21)), bot.morning_unit(datetime.date(2026, 12, 21)))
