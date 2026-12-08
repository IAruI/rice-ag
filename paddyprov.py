"""Paddy prices by province: /prices/province/ and /prices/province/<slug>/ (Dec 2026).

There is no daily, machine-readable paddy price for each province: provincial commerce offices
publish weekly PDFs in different layouts. So each province page is built from what is reliable:
  - the national DIT reference paddy prices (daily), ordered by what that region grows,
  - the fresh-paddy (25% moisture) dry-weight ceiling, which is what farmers actually sell,
  - the province's own DIT recommended urea price, turned into kilos of paddy per bag,
  - general harvest season and main varieties for the region,
  - dated local price reports, hand-entered in data/paddy_reports.json:
      [{"date": "2026-12-08", "province": "<slug>", "type": "hm|white|glu|pathum",
        "low": 15000, "high": 16500, "moisture": 15, "source": "...", "url": "https://..."}]
"""
import json
from pathlib import Path

import pricepages as pp

ROOT = Path(__file__).parent
FRESH, STD = 25.0, 15.0                    # typical harvest moisture, standard moisture of the reference price
FRESH_K = (100 - FRESH) / (100 - STD)      # dry-weight share of a kilo of fresh paddy

TYPES = {  # key -> DIT series
    'white': 'dit_paddy', 'napi': 'dit_paddy_supan', 'hm': 'dit_paddy_hm', 'glu': 'dit_paddy_glu', 'pathum': 'dit_paddy_pathum'}
TYPE_NAME = {'white': ('ข้าวเปลือกเจ้า', 'White paddy'), 'napi': ('ข้าวเปลือกเจ้านาปี', 'Wet-season white paddy'),
             'hm': ('ข้าวเปลือกหอมมะลิ', 'Hom Mali paddy'), 'glu': ('ข้าวเปลือกเหนียว', 'Glutinous paddy'),
             'pathum': ('ข้าวเปลือกปทุมธานี', 'Pathum Thani paddy')}

UPPER_NORTH = {'chiang-mai', 'chiang-rai', 'lampang', 'lamphun', 'mae-hong-son', 'nan', 'phayao', 'phrae'}

# General regional patterns (Thai Rice Department / OAE crop calendars), not province-specific data.
REGIONS = {
    'northeast': dict(order=['hm', 'glu', 'white', 'pathum'],
                      th=dict(name='ภาคอีสาน', grow='ข้าวหอมมะลิ (ขาวดอกมะลิ 105, กข15) และข้าวเหนียว กข6 เป็นหลัก ส่วนใหญ่เป็นนาน้ำฝนปลูกปีละครั้ง',
                              harvest='นาปีเกี่ยวราว ต.ค.–ธ.ค. หอมมะลิเกี่ยวมากช่วง พ.ย.–ธ.ค. ช่วงนี้ข้าวออกสู่ตลาดมาก ราคามักอ่อนตัว'),
                      en=dict(name='Northeast', grow='Mainly Hom Mali (KDML105, RD15) and RD6 glutinous rice, mostly rain-fed, one crop a year',
                              harvest='Main crop cut Oct–Dec, Hom Mali mostly Nov–Dec, when supply peaks and prices often soften')),
    'north_upper': dict(order=['glu', 'hm', 'white', 'pathum'],
                        th=dict(name='ภาคเหนือตอนบน', grow='ข้าวเหนียว (กข6 สันป่าตอง) เป็นหลัก รองลงมาคือข้าวหอมมะลิและข้าวเจ้า',
                                harvest='นาปีเกี่ยวราว ต.ค.–พ.ย. นาปรังในพื้นที่ชลประทานเกี่ยวราว มี.ค.–พ.ค.'),
                        en=dict(name='Upper North', grow='Mainly glutinous rice (RD6, San Pa Tong), then Hom Mali and white rice',
                                harvest='Main crop cut Oct–Nov; irrigated dry-season crop Mar–May')),
    'north': dict(order=['white', 'napi', 'pathum', 'hm', 'glu'],
                  th=dict(name='ภาคเหนือตอนล่าง', grow='ข้าวเจ้าพันธุ์ไม่ไวแสงเป็นหลัก ปลูกได้ปีละ 2–3 รอบในเขตชลประทาน',
                          harvest='นาปีเกี่ยวราว ส.ค.–พ.ย. นาปรังเกี่ยวราว ก.พ.–พ.ค.'),
                  en=dict(name='Lower North', grow='Mainly non-photosensitive white rice, 2–3 crops a year where irrigated',
                          harvest='Main crop cut Aug–Nov; dry-season crop Feb–May')),
    'central': dict(order=['white', 'napi', 'pathum', 'hm', 'glu'],
                    th=dict(name='ภาคกลาง', grow='ข้าวเจ้า (กข41, กข79 ฯลฯ) และข้าวหอมปทุมธานี ปลูกได้ปีละ 2–3 รอบในเขตชลประทาน',
                            harvest='เกี่ยวได้เกือบทั้งปี นาปีเกี่ยวมากช่วง ส.ค.–พ.ย. นาปรังช่วง ก.พ.–พ.ค.'),
                    en=dict(name='Central', grow='White rice (RD41, RD79 and others) and Pathum Thani fragrant rice, 2–3 crops a year where irrigated',
                            harvest='Harvests most of the year; main crop mostly Aug–Nov, dry-season crop Feb–May')),
    'east': dict(order=['white', 'hm', 'pathum', 'napi', 'glu'],
                 th=dict(name='ภาคตะวันออก', grow='ข้าวเจ้าและข้าวหอมมะลิ (โดยเฉพาะฉะเชิงเทรา ปราจีนบุรี สระแก้ว)',
                         harvest='นาปีเกี่ยวราว ต.ค.–ธ.ค. นาปรังในเขตชลประทาน'),
                 en=dict(name='East', grow='White rice and Hom Mali (especially Chachoengsao, Prachin Buri, Sa Kaeo)',
                         harvest='Main crop cut Oct–Dec; some irrigated dry-season rice')),
    'south': dict(order=['white', 'napi', 'pathum', 'hm', 'glu'],
                  th=dict(name='ภาคใต้', grow='ข้าวเจ้าและข้าวพื้นเมือง เช่น ข้าวสังข์หยดพัทลุง พื้นที่นาน้อยกว่าภาคอื่น',
                          harvest='นาปีเกี่ยวช้ากว่าภาคอื่น ราว ม.ค.–มี.ค.'),
                  en=dict(name='South', grow='White rice and local varieties such as Sangyod Phatthalung; less rice land than other regions',
                          harvest='Main crop cut later than elsewhere, around Jan–Mar')),
}


def region_key(row):
    return 'north_upper' if row['slug'] in UPPER_NORTH else row['region']


def provinces():
    rows = json.loads((ROOT / 'data/provinces.json').read_text(encoding='utf-8'))
    return [dict(th=r[0], en=r[1], slug=r[2], region=r[3]) for r in rows]


def reports():
    p = ROOT / 'data/paddy_reports.json'
    try:
        return json.loads(p.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []


def card(data, key, lang):
    """One paddy type: dry price/kg, fresh-paddy ceiling/kg, per tonne, week and month change (baht)."""
    st = pp.stats(data, TYPES[key])
    if not st or not st['thb']:
        return None
    s = st['s']
    return dict(key=key, id=st['id'], name=TYPE_NAME[key][0 if lang == 'th' else 1], full=st['th'] if lang == 'th' else st['en'],
                kg=st['thb'] / 1000, fresh=st['thb'] / 1000 * FRESH_K, t=st['thb'], date=st['date'],
                w1=pp.change(s, 7, s.get('thb')), m1=st['m1_thb'], hub='glutinous-paddy' if key == 'glu' else
                ('hom-mali-paddy' if key == 'hm' else 'thailand-paddy'))


def cards(data, order, lang):
    return [c for c in (card(data, k, lang) for k in order) if c]


def province_fill(row, data, fert, lang, allrows):
    th = lang == 'th'
    rk = region_key(row)
    R = REGIONS[rk]
    cs = cards(data, R['order'], lang)
    main = cs[0] if cs else None
    frow = next((r for r in ((fert.get('local') or {}).get('dit') or {}).get('provinces', []) if r['slug'] == row['slug']), None)
    urea = (frow or {}).get('cheap', {}).get('46-0-0')
    urea_kg = round(urea / main['kg']) if urea and main else None
    reps = [dict(r, type_name=TYPE_NAME.get(r.get('type'), ('ข้าวเปลือก', 'Paddy'))[0 if th else 1])
            for r in sorted([r for r in reports() if r.get('province') == row['slug']], key=lambda r: r['date'], reverse=True)[:8]]
    near = [r for r in allrows if region_key(r) == rk and r['slug'] != row['slug']]
    name = row['th'] if th else row['en']
    d = pp.fdate(main['date'], lang) if main else ''
    faq = []
    if main:
        if th:
            faq = [(f"ราคาข้าวเปลือก{name}วันนี้กิโลละกี่บาท",
                    f"ราคาอ้างอิงกรมการค้าภายใน ณ {d}: " + ' '.join(f"{c['name']} กิโลละ {c['kg']:.2f} บาท" for c in cs[:3])
                    + f" (ข้าวเปลือกแห้ง ความชื้น 15%) ราคาที่โรงสีใน{name}จ่ายจริงขึ้นกับคุณภาพ ความชื้น และค่าขนส่ง"),
                   (f"ข้าวเปลือกสดใน{name}ขายได้กิโลละเท่าไร",
                    f"ข้าวเกี่ยวสดความชื้นราว 25% มีเนื้อข้าวแห้งเพียง {FRESH_K * 100:.0f}% ของน้ำหนัก เพดานราคาจึงอยู่ที่ราว "
                    + ' '.join(f"{c['name']} {c['fresh']:.2f} บาท" for c in cs[:3]) + " ต่อกิโล ก่อนหักค่าอบและสิ่งเจือปน")]
            if urea_kg:
                faq.append((f"ปุ๋ยยูเรียใน{name}ต้องขายข้าวเปลือกกี่กิโลต่อกระสอบ",
                            f"ยูเรีย 46-0-0 ราคาแนะนำต่ำสุดใน{name} กระสอบละ {urea:,} บาท เท่ากับ{main['name']}ราว {urea_kg} กิโลกรัม (ที่ราคา {main['kg']:.2f} บาท/กก.)"))
        else:
            faq = [(f"What is the paddy price in {name} today?",
                    f"DIT reference prices on {d}: " + ', '.join(f"{c['name']} {c['kg']:.2f} baht/kg" for c in cs[:3])
                    + f" (dry paddy, 15% moisture). What mills in {name} pay depends on quality, moisture and transport."),
                   (f"What is fresh paddy worth in {name}?",
                    f"Fresh paddy at about 25% moisture is only {FRESH_K * 100:.0f}% dry rice by weight, so the ceiling is about "
                    + ', '.join(f"{c['name']} {c['fresh']:.2f}" for c in cs[:3]) + " baht/kg before drying and dockage.")]
            if urea_kg:
                faq.append((f"How much paddy buys a bag of urea in {name}?",
                            f"The lowest recommended urea price in {name} is {urea:,} baht a bag, about {urea_kg} kg of {main['name'].lower()} at {main['kg']:.2f} baht/kg."))
    return dict(row=row, name=name, region=R['th' if th else 'en'], rk=rk, cards=cs, main=main, date=d,
                urea=urea, urea_kg=urea_kg, reports=reps, near=near, faq=faq, fresh_pct=FRESH)


def index_fill(data, lang, allrows):
    groups = []
    for rk in ('northeast', 'north_upper', 'north', 'central', 'east', 'south'):
        rows = sorted([r for r in allrows if region_key(r) == rk], key=lambda r: r['th'] if lang == 'th' else r['en'])
        groups.append(dict(rk=rk, name=REGIONS[rk]['th' if lang == 'th' else 'en']['name'], rows=rows,
                           types=[TYPE_NAME[k][0 if lang == 'th' else 1] for k in REGIONS[rk]['order'][:2]]))
    return dict(groups=groups, cards=cards(data, ['white', 'napi', 'glu', 'hm', 'pathum'], lang))
