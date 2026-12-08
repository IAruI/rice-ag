#!/usr/bin/env python3
"""rice.ag static site builder. Usage: python3 build.py  -> dist/"""
import json, shutil, hashlib, datetime, os, re
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, select_autoescape
import pricepages as pp
import fertpages as fp
import paddyprov as pv
try:
    import og as ogmod
    OG_OK = ogmod.available()
except Exception:
    OG_OK = False

ROOT = Path(__file__).parent
SRC, DIST = ROOT / 'src', ROOT / 'dist'
BASE_URL = 'https://rice.ag'
# Thai is the default language and lives at the root; English is under /en/ (Dec 2026).
PREFIX = {'th': '', 'en': '/en'}
TODAY = datetime.date.today().isoformat()
I18N = json.loads((SRC / 'i18n.json').read_text(encoding='utf-8'))

env = Environment(loader=FileSystemLoader([str(SRC / 'templates'), str(SRC / 'pages')]),
                  autoescape=select_autoescape(['html']), trim_blocks=True, lstrip_blocks=True)

# ---- weekly brief helpers (see pipeline/brief.py)
TH_MONTHS = ['ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.', 'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.']

def fdate(iso, lang='en'):
    d = datetime.date.fromisoformat(str(iso)[:10])
    return f"{d.day} {TH_MONTHS[d.month - 1]} {d.year + 543}" if lang == 'th' else d.strftime('%-d %b %Y')

def spark(history, w=280, h=56):
    """Inline SVG line for [[date, value], ...]."""
    vals = [v for _, v in (history or []) if v is not None]
    if len(vals) < 2:
        return ''
    lo, hi = min(vals), max(vals)
    rng = (hi - lo) or 1
    pts = ' '.join(f"{i * w / (len(vals) - 1):.1f},{h - 4 - (v - lo) / rng * (h - 8):.1f}" for i, v in enumerate(vals))
    return (f'<svg viewBox="0 0 {w} {h}" preserveAspectRatio="none" role="img" aria-hidden="true">'
            f'<polyline points="{pts}" fill="none" stroke="currentColor" stroke-width="2" vector-effect="non-scaling-stroke" '
            f'stroke-linejoin="round" stroke-linecap="round"/></svg>')

def onibars(history, w=280, h=56):
    """Bars above/below zero for the last ONI seasons; El Nino and La Nina bars coloured."""
    vals = [v for _, v in (history or [])]
    if not vals:
        return ''
    m = max(2.0, max(abs(v) for v in vals))
    bw = w / len(vals)
    mid = h / 2
    out = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-hidden="true"><line x1="0" x2="{w}" y1="{mid}" y2="{mid}" class="bf-zero"/>']
    for i, v in enumerate(vals):
        bh = abs(v) / m * (mid - 2)
        cls = 'bf-warm' if v >= 0.5 else 'bf-cool' if v <= -0.5 else 'bf-neu'
        out.append(f'<rect x="{i * bw + 1:.1f}" y="{(mid - bh if v >= 0 else mid):.1f}" width="{max(bw - 2, 1):.1f}" height="{max(bh, .5):.1f}" rx="1.5" class="{cls}"/>')
    out.append('</svg>')
    return ''.join(out)

env.filters.update(fdate=fdate, spark=spark, onibars=onibars,
                   pxnum=pp.num, pxpct=pp.pct, pxkg=pp.kg,
                   pxdate=lambda d, lang='en': pp.fdate(d if isinstance(d, datetime.date) else datetime.date.fromisoformat(str(d)[:10]), lang),
                   pxsrc=lambda r, lang='en': pp.srcnames(r, lang),
                   pxmonth=lambda d, lang='en': pp.fdate(datetime.date.fromisoformat(str(d)[:10]), lang, monthly=True))
PRICES = pp.load_prices()
PADDY_FAQ_HUBS = ('thailand-paddy', 'glutinous-paddy')   # the paddy questions people search for
# Paddy cards at the top of the homepage, in the order Thai searchers ask for them:
# white paddy, wet-season (na pi) paddy, glutinous, Hom Mali, Pathum Thani.
PADDY_HOME = ('dit_paddy', 'dit_paddy_supan', 'dit_paddy_glu', 'dit_paddy_hm', 'dit_paddy_pathum')
env.globals.update(hubs=pp.HUBS)
_PROV = {r[2]: (r[1], r[0]) for r in json.loads((ROOT / 'data/provinces.json').read_text(encoding='utf-8'))} if (ROOT / 'data/provinces.json').exists() else {}
env.filters.update(
    daysago=lambda d: (datetime.date.today() - datetime.date.fromisoformat(str(d)[:10])).days if d else None,
    fbrand=lambda b, lang='en': fp.bname(b, lang, ((FERT.get('local') or {}).get('brand_names') or {})),
    provname=lambda slug, lang='en': (_PROV.get(slug, (slug, slug))[1] if lang == 'th' else _PROV.get(slug, (slug, slug))[0]))
# Cloudflare Web Analytics: set CF_ANALYTICS_TOKEN in Netlify (Site configuration > Environment variables).
# Empty = no analytics script on the site.
CF_ANALYTICS_TOKEN = os.environ.get('CF_ANALYTICS_TOKEN', '').strip()
env.globals.update(
    ONI_CAT={'en': {'neutral': 'Neutral', 'el_nino_weak': 'Weak El Niño', 'el_nino_moderate': 'Moderate El Niño',
                    'el_nino_strong': 'Strong El Niño', 'el_nino_very_strong': 'Very strong El Niño',
                    'la_nina_weak': 'Weak La Niña', 'la_nina_moderate': 'Moderate La Niña',
                    'la_nina_strong': 'Strong La Niña', 'la_nina_very_strong': 'Very strong La Niña'},
             'th': {'neutral': 'ภาวะปกติ', 'el_nino_weak': 'เอลนีโญกำลังอ่อน', 'el_nino_moderate': 'เอลนีโญกำลังปานกลาง',
                    'el_nino_strong': 'เอลนีโญกำลังแรง', 'el_nino_very_strong': 'เอลนีโญกำลังแรงมาก',
                    'la_nina_weak': 'ลานีญากำลังอ่อน', 'la_nina_moderate': 'ลานีญากำลังปานกลาง',
                    'la_nina_strong': 'ลานีญากำลังแรง', 'la_nina_very_strong': 'ลานีญากำลังแรงมาก'}},
    INDIA={'en': {'open': 'Exports open', 'watch': 'Watch: curbs possible', 'restricted': 'Exports restricted', 'unknown': 'Not checked'},
           'th': {'open': 'ส่งออกได้ตามปกติ', 'watch': 'จับตา: อาจจำกัดการส่งออก', 'restricted': 'จำกัดการส่งออก', 'unknown': 'ยังไม่ได้ตรวจ'}})

def load_brief():
    """A missing or broken brief.json only blanks /brief/; it never stops the rest of the site building."""
    try:
        return json.loads((SRC / 'static/data/brief.json').read_text(encoding='utf-8'))
    except Exception:
        return {}

def load_fert():
    """fertilizer.json plus the derived bits the page needs. Missing data blanks the page, never the build."""
    try:
        F = json.loads((SRC / 'static/data/fertilizer.json').read_text(encoding='utf-8'))
    except Exception:
        return {}
    by = {f['npk']: f for f in F.get('formulas', [])}
    F['key'] = [by[k] for k in ('46-0-0', '16-20-0', '15-15-15', '0-0-60', '21-0-0', '16-8-8', '13-13-21', '18-46-0') if k in by]
    F['urea'] = by.get('46-0-0')
    un = next((r for r in F.get('nutrients', {}).get('N', []) if r['npk'] == '46-0-0'), None)
    # yearly averages of the world series (complete years, plus the current year to date)
    years = {}
    for k in ('urea', 'dap', 'kcl'):
        for d, v in (F.get('world', {}).get(k, {}).get('hist') or []):
            years.setdefault(int(d[:4]), {}).setdefault(k, []).append(v)
    rows = []
    for y in sorted(years, reverse=True)[:12]:
        r = {'year': y, 'months': max(len(v) for v in years[y].values()), 'urea_chg': None}
        for k, v in years[y].items():
            r[k] = round(sum(v) / len(v))
        rows.append(r)
    for i, r in enumerate(rows[:-1]):
        prev = rows[i + 1]
        r['urea_chg'] = round((r['urea'] / prev['urea'] - 1) * 100, 1) if r.get('urea') and prev.get('urea') else None
    F['years'] = rows
    F['calc'] = {'formulas': {k: f['median'] for k, f in by.items()}, 'urea_n': un['baht_per_kg'] if un else None}
    sv = F.setdefault('survey', {})
    if sv.get('month'):
        y, m = map(int, sv['month'].split('-'))
        sv['month_th'] = f"{pp.TH_MONTHS_LONG[m - 1]} {y + 543}"
        sv['month_en'] = datetime.date(y, m, 1).strftime('%B %Y')
    return F

def afford_chart(A, lang):
    if not A:
        return ''
    S = {'r': dict(en='Tonnes of urea per tonne of Thai 5% rice', th='ยูเรีย (ตัน) ต่อข้าวขาว 5% 1 ตัน',
                   d=[(datetime.date.fromisoformat(a) - pp.EPOCH).days for a, _ in A['hist']], v=[b for _, b in A['hist']])}
    return pp.svg_chart({'series': S}, ['r'], years=70, lang=lang, label=S['r'][lang], unit='ตัน' if lang == 'th' else 't')

def fert_lead(F, lang):
    by = {f['npk']: f for f in F.get('formulas', [])}
    u, a, b = by.get('46-0-0'), by.get('16-20-0'), by.get('15-15-15')
    if not u:
        return ''
    w = (F.get('world') or {}).get('urea')
    if lang == 'th':
        out = f"ปุ๋ยยูเรีย 46-0-0 กระสอบ 50 กก. ราคาหน้าร้านราว {pp.num(u['median'])} บาท"
        out += f" ({pp.num(u['low'])}–{pp.num(u['high'])})" if u['count'] > 1 else ''
        out += f" สูตร 16-20-0 ราว {pp.num(a['median'])} บาท" if a else ''
        out += f" และ 15-15-15 ราว {pp.num(b['median'])} บาท" if b else ''
        out += f" ราคายูเรียตลาดโลก {pp.num(w['usd'])} ดอลลาร์ต่อตัน ({pp.fdate(datetime.date.fromisoformat(w['date']), 'th', True)})" if w else ''
        return out
    out = f"Urea (46-0-0) costs about {pp.num(u['median'])} baht for a 50 kg bag at Thai shops"
    out += f" ({pp.num(u['low'])}–{pp.num(u['high'])})" if u['count'] > 1 else ''
    out += f"; 16-20-0 about {pp.num(a['median'])} baht" if a else ''
    out += f" and 15-15-15 about {pp.num(b['median'])} baht" if b else ''
    out += '.'
    out += f" World urea was ${pp.num(w['usd'])} per tonne in {datetime.date.fromisoformat(w['date']).strftime('%B %Y')}." if w else ''
    return out

FERT = load_fert()

ORG = {"@type": "Organization", "@id": BASE_URL + "/#org", "name": "rice.ag", "url": BASE_URL + "/",
       "logo": BASE_URL + "/icon-512.png"}

PAGES = [
    dict(key='prices', path='/', src='shared/prices.html', section='prices', js=['prices.js'],
         title={'en': 'Rice prices today: Thai, Viet Nam, US export FOB & Thai paddy prices in USD/t | rice.ag',
                'th': 'ราคาข้าววันนี้: ราคาส่งออกข้าวไทย เวียดนาม สหรัฐฯ และราคาข้าวเปลือก (ดอลลาร์/ตัน) | rice.ag'},
         desc={'en': 'Free daily-updated rice price charts: Thai 5%, Hom Mali, jasmine, glutinous and parboiled export prices, Viet Nam, US, Uruguay and Pakistan FOB quotes, and Thai paddy prices, all in USD per tonne. Download the data.',
               'th': 'กราฟราคาข้าวอัปเดตทุกวัน ฟรี: ราคาส่งออกข้าวขาว 5% ข้าวหอมมะลิ ข้าวหอมไทย ข้าวเหนียว ข้าวนึ่ง ราคา FOB เวียดนาม สหรัฐฯ อุรุกวัย ปากีสถาน และราคาข้าวเปลือกไทย เป็นดอลลาร์ต่อตัน ดาวน์โหลดข้อมูลได้'}),
    dict(key='brief', path='/brief/', src='shared/brief.html', section='brief',
         title={'en': 'Weekly rice early-warning brief: El Niño, Thai export & paddy prices, baht, India policy | rice.ag',
                'th': 'สรุปสัญญาณเตือนตลาดข้าวรายสัปดาห์: เอลนีโญ ราคาส่งออกและข้าวเปลือก ค่าเงินบาท นโยบายอินเดีย | rice.ag'},
         desc={'en': 'Five signals that move Thai rice prices, read by the same rules every week: El Niño (ONI), Thai 5% FOB, Thai paddy in baht, USD/THB and India\'s rice export policy. Updated automatically.',
               'th': 'ห้าสัญญาณที่ขับเคลื่อนราคาข้าวไทย อ่านด้วยกฎเดียวกันทุกสัปดาห์: เอลนีโญ (ONI) ราคาส่งออกข้าวขาว 5% ราคาข้าวเปลือกเป็นบาท ค่าเงินบาท และนโยบายส่งออกข้าวของอินเดีย อัปเดตอัตโนมัติ'}),
    dict(key='home', path='/tools/', src='home', section='tools',
         title={'en': 'Free rice tools: grain scanner, moisture calculator & photo guide | rice.ag',
                'th': 'เครื่องมือเรื่องข้าวฟรี: เครื่องสแกนเมล็ดข้าว คำนวณความชื้น และวิธีถ่ายภาพ | rice.ag'},
         desc={'en': 'Photograph a rice sample and get head rice vs. broken %, kernel length and shape, colour consistency and suspect foreign objects in seconds. Free, private, runs in your browser.',
               'th': 'ถ่ายภาพตัวอย่างข้าว แล้วรู้ผลต้นข้าวและข้าวหัก ความยาวและรูปร่างเมล็ด ความสม่ำเสมอของสี และสิ่งแปลกปลอมที่น่าสงสัยภายในไม่กี่วินาที ฟรี ปลอดภัย ทำงานในเบราว์เซอร์'}),
    dict(key='scanner', path='/scanner/', src='shared/scanner.html', section='scanner', app=True,
         title={'en': 'Rice Grain Scanner — measure broken rice, length & colour from a photo | rice.ag',
                'th': 'เครื่องสแกนเมล็ดข้าว — วัดข้าวหัก ความยาว และสีจากภาพถ่าย | rice.ag'},
         desc={'en': 'Free online rice grain analyser. Counts whole, head and broken kernels (ISO 7301 / Codex classes), measures length in mm with a coin, checks colour and flags suspect objects. Photos never leave your device.',
               'th': 'เครื่องวิเคราะห์เมล็ดข้าวออนไลน์ฟรี นับเมล็ดเต็ม ต้นข้าว และข้าวหัก (ตาม ISO 7301 / Codex) วัดความยาวเป็นมิลลิเมตรด้วยเหรียญ ตรวจสี และชี้วัตถุที่น่าสงสัย ภาพไม่ออกจากอุปกรณ์ของคุณ'}),
    dict(key='guide', path='/guide/', src='guide', section='guide', kind='article',
         title={'en': 'How to photograph rice for grain analysis | rice.ag', 'th': 'วิธีถ่ายภาพข้าวเพื่อวิเคราะห์เมล็ด | rice.ag'},
         desc={'en': 'A 2-minute setup for accurate rice scans: sample size, black background, spacing, coin for scale, lighting, and a lightbox trick for chalkiness.',
               'th': 'เตรียมถ่ายภาพ 2 นาทีเพื่อผลสแกนที่แม่นยำ: ขนาดตัวอย่าง พื้นหลังสีดำ การเกลี่ยเมล็ด เหรียญอ้างอิงขนาด แสง และเทคนิคกล่องไฟสำหรับวัดท้องไข่'}),
    dict(key='methodology', path='/methodology/', src='methodology', section='scanner', kind='article',
         title={'en': 'How the rice.ag grain scanner works — methods, accuracy & limits', 'th': 'หลักการทำงานของเครื่องสแกนข้าว rice.ag — วิธีการ ความแม่นยำ และข้อจำกัด'},
         desc={'en': 'The image-analysis pipeline behind rice.ag, the ISO 7301 and Codex definitions it uses, test results, and what a photo cannot measure.',
               'th': 'ขั้นตอนการวิเคราะห์ภาพของ rice.ag นิยามตาม ISO 7301 และ Codex ที่ใช้ ผลการทดสอบ และสิ่งที่ภาพถ่ายวัดไม่ได้'}),
    dict(key='moisture', path='/tools/moisture-calculator/', src='shared/moisture.html', body='moisture', section='moisture',
         title={'en': 'Paddy moisture & drying shrink calculator | rice.ag', 'th': 'เครื่องคำนวณความชื้นข้าวเปลือกและน้ำหนักหายจากการอบ | rice.ag'},
         desc={'en': 'Calculate paddy weight after drying to 14% moisture, and back-calculate the true intake moisture from your drying records. Free, instant.',
               'th': 'คำนวณน้ำหนักข้าวเปลือกหลังอบแห้งถึงความชื้น 14% และย้อนคำนวณความชื้นจริงตอนรับซื้อจากบันทึกการอบ ฟรี ทันที'}),
    dict(key='learn', path='/learn/', src='learn', section='learn',
         title={'en': 'Learn: rice quality, grading & processing | rice.ag', 'th': 'ความรู้: คุณภาพข้าว การจำแนกเกรด และการแปรรูป | rice.ag'},
         desc={'en': 'Practical guides on rice grading, broken rice, moisture and drying, and noodle rice varieties, written by people who mill rice.',
               'th': 'คู่มือเชิงปฏิบัติเรื่องการจำแนกเกรดข้าว ข้าวหัก ความชื้นและการอบ และพันธุ์ข้าวสำหรับทำเส้น เขียนโดยคนที่สีข้าวจริง'}),
    dict(key='broken', path='/learn/broken-rice-grading/', src='broken', section='learn', kind='article',
         title={'en': 'Broken rice grading explained: whole, head rice, brokens & chips (ISO 7301, Codex) | rice.ag',
                'th': 'การจำแนกข้าวหัก: เมล็ดเต็ม ต้นข้าว ข้าวหัก และปลายข้าว (ISO 7301, Codex) | rice.ag'},
         desc={'en': 'What counts as whole, head rice, broken and chips; why broken % is measured by weight; and how to check a sample quickly.',
               'th': 'อะไรคือเมล็ดเต็ม ต้นข้าว ข้าวหัก และปลายข้าว ทำไมข้าวหักจึงวัดเป็นร้อยละโดยน้ำหนัก และวิธีตรวจตัวอย่างอย่างรวดเร็ว'}),
    dict(key='chainat', path='/learn/chainat-1-noodle-rice/', src='chainat', section='learn', kind='article',
         title={'en': 'Chainat 1 rice: the Thai high-amylose variety behind rice noodles | rice.ag',
                'th': 'ข้าวชัยนาท 1: ข้าวอมิโลสสูงของไทยสำหรับทำเส้นก๋วยเตี๋ยว | rice.ag'},
         desc={'en': 'Origin, grain traits and why noodle makers choose Chainat 1 (ชัยนาท 1) — and why single-variety supply matters for consistent noodles.',
               'th': 'ที่มา ลักษณะเมล็ด และเหตุผลที่ผู้ผลิตเส้นเลือกข้าวชัยนาท 1 รวมถึงความสำคัญของข้าวพันธุ์เดียวไม่ปนต่อคุณภาพเส้นที่สม่ำเสมอ'}),
    dict(key='shrink', path='/learn/moisture-and-drying-shrink/', src='shrink', section='learn', kind='article',
         title={'en': 'Paddy moisture, drying shrink and how to check your moisture meter | rice.ag',
                'th': 'ความชื้นข้าวเปลือก น้ำหนักหายจากการอบ และวิธีตรวจเครื่องวัดความชื้น | rice.ag'},
         desc={'en': 'The dry-matter formula every paddy buyer and seller should know, with worked examples and a simple way to catch a meter that reads low.',
               'th': 'สูตรน้ำหนักเนื้อแห้งที่ผู้ซื้อและผู้ขายข้าวเปลือกควรรู้ พร้อมตัวอย่างการคำนวณ และวิธีง่าย ๆ ในการจับเครื่องวัดความชื้นที่อ่านค่าต่ำเกินจริง'}),
    dict(key='about', path='/about/', src='about', section='about',
         title={'en': 'About rice.ag — free rice tools, prices and guides', 'th': 'เกี่ยวกับ rice.ag — เครื่องมือ ราคาข้าว และความรู้เรื่องข้าว ฟรี'},
         desc={'en': 'rice.ag is a free, independent site with a rice grain scanner, a paddy moisture calculator, daily rice prices and practical rice guides.',
               'th': 'rice.ag เป็นเว็บไซต์อิสระที่ให้ใช้ฟรี มีเครื่องสแกนเมล็ดข้าว เครื่องคำนวณความชื้นข้าวเปลือก ราคาข้าวรายวัน และความรู้เรื่องข้าวเชิงปฏิบัติ'}),
]

if FERT.get('formulas'):
    _u = (FERT.get('urea') or {}).get('median')
    _a = next((f['median'] for f in FERT['formulas'] if f['npk'] == '16-20-0'), None)
    _b = next((f['median'] for f in FERT['formulas'] if f['npk'] == '15-15-15'), None)
    PAGES.append(dict(key='fertilizer', path='/fertilizer/', src='shared/fertilizer.html', section='fertilizer',
        title={'en': f"Fertilizer prices in Thailand today: urea 46-0-0 ฿{pp.num(_u)}/bag, 16-20-0, 15-15-15 | rice.ag",
               'th': f"ราคาปุ๋ยวันนี้: ยูเรีย 46-0-0 กระสอบละ {pp.num(_u)} บาท 16-20-0 {pp.num(_a)} 15-15-15 {pp.num(_b)} | rice.ag"},
        desc={'en': f"Thai fertilizer shop prices per 50 kg bag for {len(FERT['formulas'])} formulas and brands: urea, 16-20-0, 15-15-15, 0-0-60, 21-0-0. Cheapest source of N, P and K, a price calculator, and world urea, DAP and potash prices.",
              'th': f"ราคาปุ๋ยหน้าร้านต่อกระสอบ 50 กก. {len(FERT['formulas'])} สูตร หลายยี่ห้อ: ยูเรีย 46-0-0 16-20-0 15-15-15 0-0-60 21-0-0 สูตรไหนให้ธาตุอาหารถูกที่สุด เครื่องคำนวณความคุ้มค่า และราคาปุ๋ยตลาดโลก"}))

if FERT.get('formulas'):
    FPAGES = fp.formula_pages(FERT)
    for _f in FPAGES:
        _ff = {l: fp.formula_fill(_f, FERT, l) for l in ('en', 'th')}
        _nm = fp.INFO.get(_f['npk'], {})
        PAGES.append(dict(key='fformula', ff=_ff, path=f"/fertilizer/{_f['npk']}/", src='shared/fert_formula.html', section='fertilizer',
            title={'en': f"{_f['npk']}{(' ' + re.sub(r' *[(].*', '', _nm['en'])) if _nm.get('en') else ''} fertilizer price today: ฿{_f['median']:,} a bag, {_f['count']} brands | rice.ag",
                   'th': f"ราคาปุ๋ย {_f['npk']}{(' ' + re.sub(r' *[(].*', '', _nm['th'])) if _nm.get('th') else ''} วันนี้ กระสอบละ {_f['median']:,} บาท ({_f['count']} ยี่ห้อ) | rice.ag"},
            desc={l: _ff[l]['lead'] for l in _ff}))
    BLENDT = fp.blend_table(FERT)
    _b = BLENDT.get('best')
    PAGES.append(dict(key='fblend', path='/fertilizer/blend/', src='shared/fert_blend.html', section='fertilizer',
        title={'en': 'Blend your own fertilizer: cost vs ready-made 16-20-0, 15-15-15, 16-8-8 | rice.ag',
               'th': 'ผสมปุ๋ยใช้เอง สูตร 16-20-0 15-15-15 16-8-8 ถูกกว่าซื้อสำเร็จเท่าไร | rice.ag'},
        desc={'en': f"Make any N-P-K from urea, DAP and potash. At today's Thai shop prices{(', blending ' + _b['npk'] + ' saves about ' + format(_b['saving'], ',') + ' baht a bag') if _b else ''}. Free calculator.",
              'th': f"ผสมปุ๋ยทุกสูตรจากยูเรีย DAP และโพแทส ที่ราคาหน้าร้านวันนี้{(' สูตร ' + _b['npk'] + ' ผสมเองถูกกว่าราว ' + format(_b['saving'], ',') + ' บาทต่อกระสอบ') if _b else ''} พร้อมเครื่องคำนวณฟรี"}))
    RICE = fp.rice_defaults(FERT)
    _c = [e['cost'] for e in RICE['examples']] or [0]
    PAGES.append(dict(key='frice', path='/fertilizer/rice/', src='shared/fert_rice.html', section='fertilizer',
        title={'en': f"Rice fertilizer cost per rai: {min(_c):,}–{max(_c):,} baht, which formula for which soil | rice.ag",
               'th': f"ปุ๋ยนาข้าว ใช้สูตรไหน ต้นทุนไร่ละ {min(_c):,}–{max(_c):,} บาท ตามคำแนะนำกรมการข้าว | rice.ag"},
        desc={'en': "Rice Department fertilizer recommendations for rice by variety and soil, priced at today's Thai shop prices, with a cost-per-rai calculator.",
              'th': 'คำแนะนำการใช้ปุ๋ยนาข้าวของกรมการข้าว ตามพันธุ์ข้าวและชนิดดิน คิดราคาตามราคาปุ๋ยหน้าร้านวันนี้ พร้อมเครื่องคำนวณค่าปุ๋ยต่อไร่'}))
    BRANDS = fp.brand_pages(FERT)
    for _b in BRANDS:
        PAGES.append(dict(key='fbrand', brand=_b, path=f"/fertilizer/brand/{_b['slug']}/", src='shared/fert_brand.html', section='fertilizer',
            title={'en': f"{_b['en']} brand fertilizer prices today: {_b['nf']} formulas, ฿{_b['low']:,}–{_b['high']:,} a bag | rice.ag",
                   'th': f"ราคาปุ๋ยตรา{_b['th']} วันนี้ {_b['nf']} สูตร กระสอบละ {_b['low']:,}–{_b['high']:,} บาท | rice.ag"},
            desc={'en': f"Shop prices for {_b['en']} fertilizer in Thailand by formula, compared with the median price of the same formula across brands.",
                  'th': f"ราคาปุ๋ยตรา{_b['th']} หน้าร้านแยกตามสูตร เทียบกับราคากลางของสูตรเดียวกันจากทุกยี่ห้อ"}))
    AFFORD = fp.affordability(FERT, PRICES)
    WORLDS = []
    for _wp in fp.WORLD_PAGES:
        _wf = fp.world_fill(_wp, FERT)
        if not _wf:
            continue
        WORLDS.append(_wp)
        PAGES.append(dict(key='fworld', wf=_wf, path=f"/fertilizer/world/{_wp['slug']}/", src='shared/fert_world.html', section='fertilizer',
            title={'en': f"{_wp['title_en']} today: ${_wf['usd']:,.0f}/t ({datetime.date.fromisoformat(_wf['date']).strftime('%b %Y')}), chart since {_wf['first'][:4]} | rice.ag",
                   'th': f"{_wp['title_th']} วันนี้ {_wf['usd']:,.0f} ดอลลาร์/ตัน กราฟย้อนหลังตั้งแต่ปี {int(_wf['first'][:4]) + 543} | rice.ag"},
            desc={'en': f"{_wp['en']} world price: ${_wf['usd']:,.0f} per tonne in {datetime.date.fromisoformat(_wf['date']).strftime('%B %Y')}, monthly and yearly history since {_wf['first'][:4]} from the World Bank, record high, 10-year average, free CSV.",
                  'th': f"ราคา{_wp['th']}ตลาดโลก {_wf['usd']:,.0f} ดอลลาร์ต่อตัน ข้อมูลรายเดือนและรายปีจากธนาคารโลกตั้งแต่ปี {int(_wf['first'][:4]) + 543} สูงสุดเป็นประวัติการณ์ ค่าเฉลี่ย 10 ปี ดาวน์โหลด CSV ฟรี"}))
else:
    FPAGES, BLENDT, RICE, BRANDS, AFFORD, WORLDS = [], {}, {}, [], None, []

LOCAL = FERT.get('local') or {}
PROVS = fp.province_pages(FERT)
if PROVS:
    _d = LOCAL['dit']; _u = _d['national']['46-0-0']
    PAGES.append(dict(key='fprovs', path='/fertilizer/province/', src='shared/fert_provinces.html', section='fertilizer',
        title={'en': f"Fertilizer prices by province, all 77: recommended urea {_u['low']:,}–{_u['high']:,} baht a bag | rice.ag",
               'th': f"ราคาปุ๋ยรายจังหวัด 77 จังหวัด ราคาแนะนำยูเรียกระสอบละ {_u['low']:,}–{_u['high']:,} บาท | rice.ag"},
        desc={'en': f"Official recommended retail fertilizer prices for every Thai province (DIT No.{_d['no']}): urea, 16-20-0, 15-15-15, 0-0-60, 21-0-0 and DAP by brand, and how much delivery adds.",
              'th': f"ราคาจำหน่ายปลีกแนะนำปุ๋ยเคมีทุกจังหวัด (กรมการค้าภายใน ฉบับที่ {_d['no']}) ยูเรีย 16-20-0 15-15-15 0-0-60 21-0-0 และ 18-46-0 แยกยี่ห้อ พร้อมค่าขนส่งที่บวกเพิ่ม"}))
    for _r in PROVS:
        _pf = {l: fp.province_fill(_r, FERT, l) for l in ('en', 'th')}
        _t = next((t for t in _pf['en']['table'] if t['npk'] == '46-0-0'), None)
        _rng = f"{_t['low']:,}–{_t['high']:,}" if _t else ''
        PAGES.append(dict(key='fprov', pf=_pf, path=f"/fertilizer/province/{_r['slug']}/", src='shared/fert_province.html', section='fertilizer',
            title={'en': f"Fertilizer prices in {_r['en']}: recommended urea {_rng} baht a bag, 16-20-0, 15-15-15 | rice.ag",
                   'th': f"ราคาปุ๋ย{_r['th']} ราคาแนะนำยูเรียกระสอบละ {_rng} บาท 16-20-0 15-15-15 | rice.ag"},
            desc={'en': f"Recommended retail prices of urea, 16-20-0, 15-15-15, 0-0-60, 21-0-0 and DAP in {_r['en']} by brand, from the Department of Internal Trade, with reported shop prices and nearby provinces.",
                  'th': f"ราคาจำหน่ายปลีกแนะนำปุ๋ยยูเรีย 16-20-0 15-15-15 0-0-60 21-0-0 และ 18-46-0 จังหวัด{_r['th']} แยกยี่ห้อ จากกรมการค้าภายใน พร้อมราคาหน้าร้านที่มีรายงานและจังหวัดใกล้เคียง"}))
if LOCAL.get('reports') or LOCAL.get('coop'):
    PAGES.append(dict(key='freports', path='/fertilizer/reports/', src='shared/fert_reports.html', section='fertilizer',
        title={'en': 'Thai fertilizer price tracker 2026: shop prices reported by province, co-op and DIT | rice.ag',
               'th': 'ติดตามราคาปุ๋ยปี 2569: ราคาหน้าร้านรายจังหวัด สหกรณ์ และราคาแนะนำกรมการค้าภายใน | rice.ag'},
        desc={'en': 'Every dated Thai fertilizer shop price we can find, with links: provincial commerce office checks, news, a co-op price list and the official recommended prices, charted by formula.',
              'th': 'ราคาปุ๋ยหน้าร้านทุกรายการที่หาได้ พร้อมวันที่และลิงก์ที่มา จากสำนักงานพาณิชย์จังหวัด ข่าว สหกรณ์ และราคาแนะนำของทางการ แสดงเป็นกราฟแยกตามสูตร'}))

if FERT.get('formulas'):
    PAGES.append(dict(key='fguide', path='/learn/rice-basal-fertilizer/', src='fert_soil', section='learn', kind='article',
        title={'en': '16-20-0 or 16-16-8? Choosing basal fertilizer for rice by soil, with prices | rice.ag',
               'th': 'ปุ๋ยรองพื้นนาข้าว 16-20-0 หรือ 16-16-8 เลือกตามชนิดดิน พร้อมราคาวันนี้ | rice.ag'},
        desc={'en': "The Rice Department's basal fertilizer recommendations for rice on clay, loam and sandy soils, rates per rai, and what each costs at today's Thai shop prices.",
              'th': 'คำแนะนำปุ๋ยรองพื้นนาข้าวของกรมการข้าว สำหรับดินเหนียว ดินร่วน และดินทราย อัตราต่อไร่ และค่าปุ๋ยตามราคาหน้าร้านวันนี้'}))
    PAGES.append(dict(key='fguide', path='/learn/urea-for-rice/', src='fert_urea', section='learn', kind='article',
        title={'en': 'Urea for rice: when to apply, kg per rai and cost today | rice.ag',
               'th': 'ใส่ยูเรียนาข้าว ช่วงไหน กี่กิโลต่อไร่ คิดเป็นเงินเท่าไร | rice.ag'},
        desc={'en': "When to top-dress rice with urea, how many kg per rai for Hom Mali and non-sensitive varieties, ammonium sulfate as an alternative, and today's cost.",
              'th': 'ใส่ยูเรียนาข้าวช่วงไหน ข้าวหอมมะลิและข้าวไม่ไวแสงใช้กี่กิโลต่อไร่ ใช้แอมโมเนียมซัลเฟตแทนได้ไหม และค่าปุ๋ยวันนี้'}))

# one page per origin and per rice type (see pricepages.HUBS); titles carry the latest price
for _h in pp.HUBS:
    _f = {lang: pp.hub_fill(_h, PRICES, lang) for lang in ('en', 'th')}
    PAGES.append(dict(key='hub', hub=_h, fill=_f, path=f"/prices/{_h['slug']}/", src='shared/price_hub.html', section='prices',
                      title={l: _f[l]['title'] for l in _f}, desc={l: _f[l]['desc'] for l in _f}))

# paddy prices by province (Dec 2026): one page per province, titles carry that region's main paddy prices
PROVINCES = pv.provinces()
_pi = {l: pv.index_fill(PRICES, l, PROVINCES) for l in ('en', 'th')}
if _pi['th']['cards']:
    _c = {c['key']: c for c in _pi['th']['cards']}
    PAGES.append(dict(key='pprovs', pi=_pi, path='/prices/province/', src='shared/paddy_provinces.html', section='prices',
        title={'en': 'Paddy prices by province today, all 77 Thai provinces | rice.ag',
               'th': f"ราคาข้าวเปลือกรายจังหวัด วันนี้ 77 จังหวัด: เจ้า {_c['white']['kg']:.2f} หอมมะลิ {_c['hm']['kg']:.2f} บาท/กก. | rice.ag"},
        desc={'en': 'Today’s paddy prices for every Thai province, ordered by what each region grows, with fresh-paddy prices, a payout calculator and local fertilizer prices.',
              'th': 'ราคาข้าวเปลือกวันนี้ทุกจังหวัด เรียงตามข้าวที่ปลูกในแต่ละภาค ราคาข้าวสดความชื้น 25% คำนวณเงินที่จะได้จากการขายข้าว และราคาปุ๋ยในจังหวัดเทียบกับราคาข้าว'}))
    for _r in PROVINCES:
        _pv = {l: pv.province_fill(_r, PRICES, FERT, l, PROVINCES) for l in ('en', 'th')}
        _m = _pv['th']['cards']
        if not _m:
            continue
        _top = ' '.join(f"{c['name'].replace('ข้าวเปลือก', '')} {c['kg']:.2f}" for c in _m[:3])
        _fr = _m[0]
        _u = _pv['th']['urea_kg']
        PAGES.append(dict(key='pprov', pv=_pv, path=f"/prices/province/{_r['slug']}/", src='shared/paddy_province.html', section='prices',
            title={'en': f"Paddy price today in {_r['en']}: {_pv['en']['cards'][0]['name']} {_fr['kg']:.2f} baht/kg | rice.ag",
                   'th': f"ราคาข้าวเปลือกวันนี้ {_r['th']}: {_top} บาท/กก. | rice.ag"},
            desc={'en': f"Paddy prices for {_r['en']} on {pp.fdate(_fr['date'], 'en')}: per kilo and per tonne, fresh-paddy price at 25% moisture, payout calculator and local urea price against paddy.",
                  'th': (f"ราคาข้าวเปลือก{_r['th']}วันนี้ กิโลละกี่บาท: {_top} บาท ข้าวสดความชื้น 25% ไม่เกินกิโลละ {_fr['fresh']:.2f} บาท"
                         + (f" ยูเรีย 1 กระสอบเท่ากับข้าว {_u} กก." if _u else '') + " พร้อมเครื่องคำนวณเงินที่จะได้")}))


# homepage title and description carry the benchmark prices
def _home_numbers():
    home = PAGES[0]
    th5, vn5 = pp.stats(PRICES, 'th_5'), pp.stats(PRICES, 'vn_5')
    if th5 and vn5:
        home['title']['en'] = f"Rice prices today: Thai paddy, Thai 5% ${pp.num(th5['usd'])}/t, Vietnam 5% ${pp.num(vn5['usd'])}/t | rice.ag"
    # Thai: the top Search Console query is "ราคาข้าวเปลือกวันนี้", then "ข้าวเปลือกกิโลละกี่บาท" and glutinous paddy
    w, glu, hm = (pp.stats(PRICES, k) for k in ('dit_paddy', 'dit_paddy_glu', 'dit_paddy_hm'))
    if w and w['thb']:
        d = pp.fdate(w['date'], 'th')
        # Dec 2026 test (2-3 weeks, compare CTR in Search Console): no price and no date in the title,
        # so it never looks stale and shows every paddy type; prices stay in the description
        home['title']['th'] = "ราคาข้าวเปลือกวันนี้ หอมมะลิ เจ้า เหนียว ปทุมธานี (อัปเดตทุกวัน) + คำนวณหักความชื้น | rice.ag"
        # Google shows ~120-150 Thai characters: lead with today's per-kilo prices, then what else is on the page
        home['desc']['th'] = (f"ราคาข้าวเปลือกวันนี้ ข้าวเปลือกเจ้า กิโลละ {pp.kg(w['thb'])} บาท (ตันละ {pp.num(w['thb'])})"
                              + (f" ข้าวเปลือกเหนียว {pp.kg(glu['thb'])}" if glu and glu['thb'] else '')
                              + (f" หอมมะลิ {pp.kg(hm['thb'])} บาท" if hm and hm['thb'] else '')
                              + " อัปเดตทุกวันจากกรมการค้าภายใน พร้อมกราฟย้อนหลัง ราคาข้าวสาร ราคาส่งออก และราคาปุ๋ย")
_home_numbers()

def og_spec(p, lang):
    """(title, big number, unit, footer line, tag) for a page's share image, or None for the default image."""
    th = lang == 'th'
    TAGR, TAGF = ('ราคาข้าว' if th else 'Rice prices'), ('ราคาปุ๋ย' if th else 'Fertilizer')
    upd = 'อัปเดตทุกวัน' if th else 'updated daily'
    k = p['key']
    if k == 'prices' and th:
        st = pp.stats(PRICES, 'dit_paddy')
        if st and st['thb']:
            return ('ราคาข้าวเปลือกวันนี้', pp.kg(st['thb']), 'บาท/กก.',
                    f"ข้าวเปลือกเจ้า · {pp.when(st, lang)} · กรมการค้าภายใน · {upd}", TAGR)
    if k == 'prices':
        st = pp.stats(PRICES, 'th_5')
        if st:
            return (('ราคาข้าววันนี้' if th else 'Rice prices today'), f"${pp.num(st['usd'])}", ('ต่อตัน' if th else 'per tonne'),
                    (f"ข้าวขาว 5% ไทย FOB · {pp.when(st, lang)} · {upd}" if th else f"Thai 5% white rice FOB · {pp.when(st, lang)} · {upd}"), TAGR)
    if k == 'hub':
        h, st = p['hub'], p['fill'][lang]['primary']
        if st:
            if h.get('baht') and st.get('thb'):
                big, unit = pp.kg(st['thb']), ('บาท/กก.' if th else 'baht/kg')
            else:
                big, unit = f"${pp.num(st['usd'])}", ('ต่อตัน' if th else 'per tonne')
            name = st['th'] if th else st['en']
            return (h['h1'][lang], big, unit, f"{name} · {pp.when(st, lang)} · {pp.srcnames(st, lang)}", TAGR)
    if k == 'fertilizer' and FERT.get('urea'):
        return (('ราคาปุ๋ยวันนี้' if th else 'Fertilizer prices in Thailand'), pp.num(FERT['urea']['median']), ('บาท/กระสอบ' if th else 'baht a bag'),
                ('ยูเรีย 46-0-0 กระสอบ 50 กก. ราคาหน้าร้าน · ' if th else 'Urea 46-0-0, 50 kg bag, shop price · ') + (FERT['survey'].get('month_th' if th else 'month_en') or ''), TAGF)
    if k == 'fformula':
        f = p['ff'][lang]['f']
        return ((f"ราคาปุ๋ย {f['npk']} วันนี้" if th else f"{f['npk']} fertilizer price"), pp.num(f['median']), ('บาท/กระสอบ' if th else 'baht a bag'),
                (f"กระสอบ 50 กก. · {f['count']} ยี่ห้อ · ช่วง {pp.num(f['low'])}–{pp.num(f['high'])} บาท" if th else
                 f"50 kg bag · {f['count']} brands · {pp.num(f['low'])}–{pp.num(f['high'])} baht"), TAGF)
    if k == 'fbrand':
        b = p['brand']
        return ((f"ราคาปุ๋ยตรา{b['th']}" if th else f"{b['en']} fertilizer prices"), f"{pp.num(b['low'])}–{pp.num(b['high'])}", ('บาท/กระสอบ' if th else 'baht a bag'),
                (f"{b['nf']} สูตร · ราคาหน้าร้าน" if th else f"{b['nf']} formulas · shop prices"), TAGF)
    if k == 'fworld':
        w = p['wf']
        return (w['wp']['title_th'] if th else w['wp']['title_en'], f"${pp.num(w['usd'])}", ('ต่อตัน' if th else 'per tonne'),
                (f"ธนาคารโลก · {pp.fdate(datetime.date.fromisoformat(w['date']), 'th', True)} · ย้อนหลังถึงปี {int(w['first'][:4]) + 543}" if th else
                 f"World Bank · {datetime.date.fromisoformat(w['date']).strftime('%B %Y')} · history since {w['first'][:4]}"), TAGF)
    if k == 'pprov':
        P = p['pv'][lang]; c = P['main']
        if c:
            return ((f"ราคาข้าวเปลือก {P['name']}" if th else f"Paddy prices, {P['name']}"), f"{c['kg']:.2f}", ('บาท/กก.' if th else 'baht/kg'),
                    (f"{c['full']} · {P['date']} · กรมการค้าภายใน · ข้าวสด 25% ≤ {c['fresh']:.2f}" if th else
                     f"{c['full']} · {P['date']} · DIT · fresh 25% ≤ {c['fresh']:.2f}"), TAGR)
    if k == 'fprov':
        P = p['pf'][lang]; t = next((x for x in P['table'] if x['npk'] == '46-0-0'), None)
        if t:
            return ((f"ราคาปุ๋ย{P['name']}" if th else f"Fertilizer prices, {P['name']}"), f"{pp.num(t['low'])}–{pp.num(t['high'])}", ('บาท/กระสอบ' if th else 'baht a bag'),
                    (f"ยูเรีย 46-0-0 ราคาแนะนำ กรมการค้าภายใน · {pp.fdate(datetime.date.fromisoformat(LOCAL['dit']['date']), 'th', True)}" if th else
                     f"Urea 46-0-0, DIT recommended price · {datetime.date.fromisoformat(LOCAL['dit']['date']).strftime('%-d %b %Y')}"), TAGF)
    if k == 'fprovs':
        u = LOCAL['dit']['national']['46-0-0']
        return (('ราคาปุ๋ยรายจังหวัด' if th else 'Fertilizer prices by province'), f"{pp.num(u['low'])}–{pp.num(u['high'])}", ('บาท/กระสอบ' if th else 'baht a bag'),
                ('ยูเรีย 46-0-0 · 77 จังหวัด · ราคาแนะนำ กรมการค้าภายใน' if th else 'Urea 46-0-0 · 77 provinces · DIT recommended price'), TAGF)
    if k == 'frice' and RICE.get('examples'):
        c = [e['cost'] for e in RICE['examples']]
        return (('ค่าปุ๋ยนาข้าวต่อไร่' if th else 'Rice fertilizer cost per rai'), f"{pp.num(min(c))}–{pp.num(max(c))}", ('บาท/ไร่' if th else 'baht/rai'),
                ('ตามอัตราแนะนำของกรมการข้าว · ราคาปุ๋ยวันนี้' if th else "Rice Department rates · today's prices"), TAGF)
    if k == 'fblend' and BLENDT.get('best'):
        b = BLENDT['best']
        return ((f"ผสม {b['npk']} ใช้เอง ถูกกว่า" if th else f"Blend {b['npk']} yourself and save"), pp.num(b['saving']), ('บาท/กระสอบ' if th else 'baht a bag'),
                ('จากยูเรีย DAP และโพแทส ที่ราคาหน้าร้านวันนี้' if th else "from urea, DAP and potash at today's shop prices"), TAGF)
    return None

def url_for(path, lang):
    return PREFIX[lang] + path

def jsonld(p, lang, url):
    graph = [ORG, {"@type": "WebSite", "@id": BASE_URL + "/#site", "url": BASE_URL + "/", "name": "rice.ag",
                   "alternateName": ["rice.ag ราคาข้าวเปลือกวันนี้", "rice.ag rice prices"],
                   "description": "ราคาข้าวเปลือกวันนี้ ราคาข้าวสาร ราคาส่งออก และราคาปุ๋ย อัปเดตทุกวัน" if lang == 'th' else "Daily rice prices: Thai paddy, export prices and fertilizer",
                   "publisher": {"@id": ORG["@id"]}, "inLanguage": ["th", "en"]}]
    if p['key'] in ('prices', 'hub', 'pprov', 'pprovs'):
        # freshness: the date of the newest DIT paddy price, so Google can show it without it being in the title
        _st = pp.stats(PRICES, 'dit_paddy')
        if _st:
            graph.append({"@type": "WebPage", "url": BASE_URL + url, "name": p['title'][lang].split(' | ')[0],
                          "inLanguage": lang, "dateModified": _st['date'].isoformat(),
                          "isPartOf": {"@id": BASE_URL + "/#site"}})
    if p['key'] == 'scanner':
        graph.append({"@type": "SoftwareApplication", "name": "rice.ag Rice Grain Scanner", "url": BASE_URL + url,
                      "applicationCategory": "BusinessApplication", "operatingSystem": "Any (web browser)",
                      "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
                      "description": p['desc'][lang], "publisher": {"@id": ORG["@id"]}, "inLanguage": lang})
    elif p['key'] == 'moisture':
        graph.append({"@type": "WebApplication", "name": p['title'][lang].split(' | ')[0], "url": BASE_URL + url,
                      "applicationCategory": "BusinessApplication", "operatingSystem": "Any (web browser)",
                      "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}, "publisher": {"@id": ORG["@id"]}})
    elif p['key'] == 'hub':
        h = p['hub']
        graph.append(pp.dataset_ld(h, PRICES, lang, url, BASE_URL, ORG['@id']))
        if h['slug'] in PADDY_FAQ_HUBS:
            _fq = pp.paddy_faq(PRICES, lang)
            if _fq:
                graph.append({"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q,
                              "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in _fq]})
        graph.append({"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": 'ราคาข้าว' if lang == 'th' else 'Rice prices', "item": BASE_URL + url_for('/', lang)},
            {"@type": "ListItem", "position": 2, "name": h['name'][lang], "item": BASE_URL + url}]})
    elif p['key'] == 'fworld':
        _w = p['wf']
        graph.append({"@type": "Dataset", "name": p['title'][lang].split(' | ')[0], "url": BASE_URL + url, "description": p['desc'][lang],
                      "inLanguage": lang, "isAccessibleForFree": True, "creator": {"@id": ORG["@id"]},
                      "temporalCoverage": f"{_w['first'][:7]}/{_w['date'][:7]}", "variableMeasured": f"{_w['wp']['en']} price, USD per tonne",
                      "distribution": [{"@type": "DataDownload", "encodingFormat": "text/csv", "contentUrl": BASE_URL + "/static/data/fertilizer_world.csv"}]})
    elif p['key'] == 'fertilizer':
        _fq = fp.faq(FERT, lang, BLENDT, RICE, AFFORD)
        if _fq:
            graph.append({"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q,
                          "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in _fq]})
        graph.append({"@type": "Dataset", "name": p['title'][lang].split(':')[0], "url": BASE_URL + url, "description": p['desc'][lang],
                      "inLanguage": lang, "isAccessibleForFree": True, "creator": {"@id": ORG["@id"]},
                      "variableMeasured": "Fertilizer retail price, THB per 50 kg bag", "spatialCoverage": "Thailand",
                      "distribution": [{"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": BASE_URL + "/static/data/fertilizer.json"}]})
    elif p['key'] == 'prices':
        _fq = pp.paddy_faq(PRICES, lang)
        if _fq:
            graph.append({"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q,
                          "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in _fq]})
        graph.append({"@type": "Dataset", "name": "ราคาข้าวเปลือกและราคาข้าวรายวัน rice.ag" if lang == 'th' else "rice.ag rice price tracker", "url": BASE_URL + url, "description": p['desc'][lang],
                      "inLanguage": lang, "isAccessibleForFree": True, "temporalCoverage": "1960-01/..",
                      "variableMeasured": "Rice price, USD per tonne", "creator": {"@id": ORG["@id"]},
                      "distribution": [{"@type": "DataDownload", "encodingFormat": "text/csv", "contentUrl": BASE_URL + "/static/data/prices.csv"},
                                       {"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": BASE_URL + "/static/data/prices.json"}]})
    elif p.get('kind') == 'article':
        graph.append({"@type": "Article", "headline": p['title'][lang].split(' | ')[0], "description": p['desc'][lang],
                      "url": BASE_URL + url, "inLanguage": lang, "datePublished": "2026-09-26", "dateModified": TODAY,
                      "author": {"@id": ORG["@id"]}, "publisher": {"@id": ORG["@id"]},
                      "image": BASE_URL + "/static/img/og.png", "isPartOf": {"@id": BASE_URL + "/#site"}})
    if p['key'] in ('pprov', 'pprovs'):
        th = lang == 'th'
        items = [('ราคาข้าวเปลือก' if th else 'Paddy prices', url_for('/', lang)),
                 ('รายจังหวัด' if th else 'By province', url_for('/prices/province/', lang))]
        if p['key'] == 'pprov':
            items.append((p['pv'][lang]['name'], url))
            if p['pv'][lang]['faq']:
                graph.append({"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q,
                              "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in p['pv'][lang]['faq']]})
        graph.append({"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": n, "item": BASE_URL + u} for i, (n, u) in enumerate(items)]})
    if p['key'] in ('fertilizer', 'fformula', 'fblend', 'frice', 'fbrand', 'fworld', 'fprov', 'fprovs', 'freports'):
        th = lang == 'th'
        items = [('ราคาปุ๋ย' if th else 'Fertilizer prices', url_for('/fertilizer/', lang))]
        if p['key'] == 'fformula':
            items.append((p['ff'][lang]['f']['npk'], url))
        elif p['key'] == 'fbrand':
            items.append((('ตรา' + p['brand']['th']) if th else p['brand']['en'], url))
        elif p['key'] == 'fworld':
            items.append((p['wf']['wp']['th'] if th else p['wf']['wp']['en'], url))
        elif p['key'] == 'fblend':
            items.append(('ผสมปุ๋ยใช้เอง' if th else 'Blend your own', url))
        elif p['key'] == 'frice':
            items.append(('ปุ๋ยนาข้าว' if th else 'Rice fertilizer', url))
        elif p['key'] == 'fprovs':
            items.append(('รายจังหวัด' if th else 'By province', url))
        elif p['key'] == 'fprov':
            items.append(('รายจังหวัด' if th else 'By province', url_for('/fertilizer/province/', lang)))
            items.append((p['pf'][lang]['name'], url))
        elif p['key'] == 'freports':
            items.append(('ติดตามราคา' if th else 'Price tracker', url))
        graph.append({"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": n, "item": BASE_URL + u} for i, (n, u) in enumerate(items)]})
    return json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False)

def fert_brief():
    w = (FERT.get('world') or {}).get('urea')
    if not w or not FERT.get('urea'):
        return None
    return dict(usd=w['usd'], date=w['date'], y1=w.get('y1'), shop=FERT['urea']['median'],
                ratio=AFFORD['current'] if AFFORD else None, median=AFFORD['median'] if AFFORD else None)

def write_brief_feeds(brief):
    """/brief/feed.xml (Thai) and /en/brief/feed.xml. Written even when the brief is missing, so the URL never 404s."""
    from xml.sax.saxutils import escape
    import email.utils
    names = {'oni': ('El Niño (ONI)', 'เอลนีโญ (ONI)'), 'fob': ('Thai 5% export price', 'ราคาส่งออกข้าวขาว 5%'),
             'paddy': ('Thai paddy price', 'ราคาข้าวเปลือก'), 'fx': ('Baht (USD/THB)', 'ค่าเงินบาท'),
             'india': ("India's export policy", 'นโยบายส่งออกข้าวของอินเดีย')}
    sig = {'up': ('pointing up', 'ชี้ขึ้น'), 'down': ('pointing down', 'ชี้ลง'), 'steady': ('steady', 'ทรงตัว'),
           'unknown': ('no data', 'ไม่มีข้อมูล')}
    for lang in ('en', 'th'):
        th = lang == 'th'; k = 1 if th else 0
        link = BASE_URL + url_for('/brief/', lang)
        items = ''
        if brief.get('week_of') and brief.get('summary'):
            s = brief['summary']
            wk = fdate(brief['week_of'], lang)
            title = (f'สรุปตลาดข้าวสัปดาห์ของวันที่ {wk}: {s["up"]} จาก {s["known"]} สัญญาณชี้ว่าราคาข้าวไทยสูงขึ้น' if th else
                     f'Rice brief, week of {wk}: {s["up"]} of {s["known"]} signals point to higher Thai rice prices')
            lines = [f'{names.get(i["id"], (i["id"], i["id"]))[k]}: {sig.get(i.get("signal"), sig["unknown"])[k]}'
                     for i in brief.get('indicators', [])]
            fb = fert_brief()
            if fb:
                lines.append((f"ยูเรียตลาดโลก {fb['usd']:,.0f} ดอลลาร์/ตัน" if th else f"World urea ${fb['usd']:,.0f}/t")
                             + (f" ({fb['y1']:+.1f}% {'ในรอบปี' if th else 'on the year'})" if fb['y1'] is not None else '')
                             + (f" · {'ยูเรียหน้าร้าน' if th else 'urea in Thai shops'} {fb['shop']:,} {'บาท/กระสอบ' if th else 'baht a bag'}"))
            note = brief.get('note_th' if th else 'note_en')
            desc = '<p>' + '<br>'.join(escape(x) for x in lines) + '</p>' + (f'<p>{escape(note)}</p>' if note else '')
            desc += f'<p><a href="{link}">{"อ่านฉบับเต็ม" if th else "Read the full brief"}</a></p>'
            pub = datetime.datetime.fromisoformat(brief['week_of']).replace(tzinfo=datetime.timezone.utc)
            items = (f'<item><title>{escape(title)}</title><link>{link}</link>'
                     f'<guid isPermaLink="false">rice.ag-brief-{lang}-{brief["week_of"]}</guid>'
                     f'<pubDate>{email.utils.format_datetime(pub)}</pubDate>'
                     f'<description>{escape(desc)}</description></item>')
        ch_title = 'rice.ag – สรุปสัญญาณตลาดข้าวรายสัปดาห์' if th else 'rice.ag – weekly rice early-warning brief'
        ch_desc = ('ห้าสัญญาณที่ขับเคลื่อนราคาข้าวไทย ทุกสัปดาห์' if th else
                   'The five signals that move Thai rice prices, every week.')
        xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>'
               f'<title>{escape(ch_title)}</title><link>{link}</link><description>{escape(ch_desc)}</description>'
               f'<language>{lang}</language><atom:link href="{link}feed.xml" rel="self" type="application/rss+xml"/>'
               f'{items}</channel></rss>\n')
        out = DIST / url_for('/brief/', lang).lstrip('/') / 'feed.xml'
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(xml, encoding='utf-8')

def main():
    if DIST.exists(): shutil.rmtree(DIST)
    DIST.mkdir()
    # static
    shutil.copytree(SRC / 'static', DIST / 'static')
    data = DIST / 'static/data'; data.mkdir(exist_ok=True)
    if not (data / 'prices.json').exists():
        (data / 'prices.json').write_text('{"generated":"1970-01-01T00:00:00Z","groups":[],"series":{},"sources":{}}')
    for f in (SRC / 'root').glob('*'):
        shutil.copy(f, DIST / f.name)
    ver = hashlib.md5(b''.join(p.read_bytes() for p in sorted((SRC / 'static').rglob('*')) if p.is_file())).hexdigest()[:8]
    w = DIST / 'static/js/worker.js'; w.write_text(w.read_text().replace('__VER__', ver))

    sitemap = []
    for p in PAGES:
        for lang in ('th', 'en'):
            T = I18N[lang]; prefix = PREFIX[lang]
            url = url_for(p['path'], lang); alt_lang = 'en' if lang == 'th' else 'th'
            ctx = dict(lang=lang, T=T, prefix=prefix, url=url, base_url=BASE_URL, year=datetime.date.today().year, ver=ver)
            if p['key'] == 'brief':
                ctx['brief'] = load_brief()
                ctx['fert_brief'] = fert_brief()
            if p['key'] == 'prices':
                seen, groups = set(), []
                for gr in PRICES.get('groups', []):
                    rows = []
                    for sid in gr['series'] + gr.get('table_extra', []):
                        st = pp.stats(PRICES, sid)
                        if st and sid not in seen:
                            seen.add(sid); rows.append(st)
                    groups.append((gr[lang], rows))
                # Thai paddy first: it is what Thai visitors search for (Search Console, Dec 2026)
                dom = [i for i, gr in enumerate(PRICES.get('groups', [])) if gr.get('id') == 'domestic']
                if dom:
                    groups.insert(0, groups.pop(dom[0]))
                ctx['px'] = dict(groups=[g for g in groups if g[1]], verdict=pp.market_verdict(PRICES, load_brief(), lang),
                                 generated=PRICES.get('generated'))
                ctx['paddy'] = [st for st in (pp.stats(PRICES, k) for k in PADDY_HOME) if st and st['thb']]
                ctx['paddy_faq'] = pp.paddy_faq(PRICES, lang)
            if p['key'] in ('prices', 'pprov', 'pprovs'):
                ctx['provinces'] = PROVINCES
            if p['key'] == 'prices':
                ctx['pcards'] = pv.cards(PRICES, ['white', 'napi', 'glu', 'hm', 'pathum'], lang)
            if p['key'] == 'pprov':
                ctx['pv'] = p['pv'][lang]
            if p['key'] == 'pprovs':
                ctx['pi'] = p['pi'][lang]
            if p['key'] == 'moisture':
                _r = [x for x in (pp.stats(PRICES, k) for k in ('dit_paddy', 'dit_paddy_hm', 'dit_paddy_glu')) if x and x['thb']]
                ctx['paddy_now'] = dict(d=pp.fdate(_r[0]['date'], lang), rows=[dict(th=x['th'], en=x['en'], kg=pp.kg(x['thb'])) for x in _r]) if _r else None
            if p['key'] == 'hub':
                ctx.update(hub=p['hub'], fill=p['fill'][lang], india=pp.load_india(), generated=PRICES.get('generated'),
                           paddy_faq=pp.paddy_faq(PRICES, lang) if p['hub']['slug'] in PADDY_FAQ_HUBS else [])
            if p['key'] in ('hub', 'prices') and FERT.get('urea'):
                ctx.update(fert_mini=dict(urea=FERT['urea']['median'], kg=(FERT.get('paddy') or {}).get('kg_per_urea_bag'),
                                          rice=(fp.rice_defaults(FERT)['examples'] or [None])[0]))
            if p['key'] in ('fertilizer', 'fformula', 'fblend', 'frice', 'fbrand', 'fworld', 'fprov', 'fprovs', 'freports'):
                _paddy = (FERT.get('paddy') or {}).get('baht_per_kg')
                ctx.update(F=dict(FERT), fert=dict(FERT, lead=fert_lead(FERT, lang)), fpages=FPAGES,
                           fpage_keys=[x['npk'] for x in FPAGES], paddy_kg=_paddy, brands=BRANDS, afford=AFFORD,
                           faqs=fp.faq(FERT, lang, BLENDT, RICE, AFFORD), worlds=WORLDS, season=fp.seasonality(FERT, 'urea'))
            if p['key'] == 'fbrand':
                ctx.update(brand=p['brand'])
            if p['key'] == 'fprov':
                ctx.update(pf=p['pf'][lang])
            if p['key'] in ('fertilizer', 'fformula', 'freports') and LOCAL.get('tracker'):
                ctx.update(track={k: fp.tracker_svg(v, lang, (f'ราคาปุ๋ย {k} จากทุกแหล่ง' if lang == 'th' else f'{k} prices from every source'))
                                  for k, v in LOCAL['tracker'].items()})
            if p['key'] == 'fguide':
                ctx.update(fg=dict(med=FERT['calc']['formulas'], urea=(FERT.get('urea') or {}).get('median'),
                                   paddy=(FERT.get('paddy') or {}).get('baht_per_kg'), shops=FERT['survey'].get('shops'),
                                   month=FERT['survey'].get('month_th'), month_en=FERT['survey'].get('month_en'),
                                   n={r['npk']: r['baht_per_kg'] for r in FERT.get('nutrients', {}).get('N', [])}, pages=[x['npk'] for x in FPAGES]))
            if p['key'] == 'fworld':
                _k = [p['wf']['wp']['key']]
                ctx.update(wf=p['wf'], worlds=WORLDS, charts={'2y': pp.fert_chart(FERT, _k, lang, years=2),
                           '10y': pp.fert_chart(FERT, _k, lang, years=10), 'all': pp.fert_chart(FERT, _k, lang, years=70)})
            if p['key'] == 'fformula':
                ctx.update(ff=p['ff'][lang])
            if p['key'] == 'fblend':
                ctx.update(blendt=BLENDT, shopmed=FERT['calc']['formulas'])
            if p['key'] == 'frice':
                ctx.update(rice=RICE, ricejs=dict(opts=RICE['opts'], top=RICE['top'], plan=RICE['plan'], paddy=_paddy))
            if p['key'] == 'fertilizer':
                ctx.update(fert=dict(FERT, lead=fert_lead(FERT, lang)),
                           charts=dict(world={'2y': pp.fert_chart(FERT, ['urea', 'dap', 'kcl'], lang, years=2),
                                              '10y': pp.fert_chart(FERT, ['urea', 'dap', 'kcl'], lang, years=10),
                                              'all': pp.fert_chart(FERT, ['urea', 'dap', 'kcl'], lang, years=27)},
                                       paddy_bag=pp.paddy_bag_chart(FERT, lang),
                                       afford=afford_chart(AFFORD, lang),
                                       season=fp.season_svg(fp.seasonality(FERT, 'urea'), lang)))
            if p['src'].startswith('shared/'):
                body = ''
                if p.get('body'):
                    body = env.get_template(f"{lang}/{p['body']}.html").render(**ctx)
                content = env.get_template(p['src']).render(body=body, **ctx)
            else:
                content = env.get_template(f"{lang}/{p['src']}.html").render(**ctx)
            scripts = ''
            if p.get('app'):
                scripts = (f'<script>window.RICE_T={json.dumps(T, ensure_ascii=False)};'
                           f'window.RICE_WORKER="/static/js/worker.js?v={ver}";window.RICE_SAMPLE="/static/img/sample-rice.jpg";</script>\n'
                           f'<script src="/static/js/engine.js?v={ver}"></script>\n<script src="/static/js/app.js?v={ver}"></script>')
            for js in p.get('js', []):
                scripts += f'\n<script src="/static/js/{js}?v={ver}" defer></script>'
            if CF_ANALYTICS_TOKEN:
                scripts += ('\n<script defer src="https://static.cloudflareinsights.com/beacon.min.js" '
                            f'data-cf-beacon=\'{{"token": "{CF_ANALYTICS_TOKEN}"}}\'></script>')
            og_url = None
            spec = og_spec(p, lang) if OG_OK else None
            if spec:
                name = (url.strip('/').replace('/', '-') or 'home')
                try:
                    ogmod.card(DIST / 'og' / f'{name}.png', *spec)
                    og_url = f'{BASE_URL}/og/{name}.png?v={TODAY}'
                except Exception as e:  # a bad card must never stop the build
                    print('og card failed', url, e)
            html = env.get_template('base.html').render(
                page=dict(title=p['title'][lang], description=p['desc'][lang], kind=p.get('kind'), og=og_url),
                content=content, scripts=scripts, section=p['section'],
                url_en=url_for(p['path'], 'en'), url_th=url_for(p['path'], 'th'),
                alt_url=url_for(p['path'], alt_lang), alt_lang=alt_lang,
                jsonld=jsonld(p, lang, url).replace('</', '<\\/'), **ctx)
            out = DIST / url.lstrip('/') / 'index.html'
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(html, encoding='utf-8')
        sitemap.append(p['path'])

    # embeddable charts at /embed/<slug>/ (noindex; framing allowed in _headers)
    for p in PAGES:
        if p['key'] != 'hub':
            continue
        for lang in ('en', 'th'):
            prefix = PREFIX[lang]
            html = env.get_template('embed.html').render(
                lang=lang, hub=p['hub'], fill=p['fill'][lang], generated=PRICES.get('generated'),
                base_url=BASE_URL, page_url=url_for(p['path'], lang), ver=ver)
            out = DIST / f"{prefix.lstrip('/')}/embed/{p['hub']['slug']}/index.html".lstrip('/')
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(html, encoding='utf-8')

    # world fertilizer CSV and embeddable world charts
    if FERT.get('world'):
        keys = [k for k in ('urea', 'dap', 'kcl', 'tsp', 'rock') if k in FERT['world']]
        rows = {}
        for k in keys:
            for d, v in FERT['world'][k]['hist']:
                rows.setdefault(d, {})[k] = v
        lines = ['month,' + ','.join(f"{k}_usd_per_t" for k in keys)]
        lines += [d[:7] + ',' + ','.join(str(rows[d].get(k, '')) for k in keys) for d in sorted(rows)]
        lines.append('# Source: World Bank Commodity Price Data (Pink Sheet), monthly averages. Compiled by rice.ag/fertilizer/')
        (DIST / 'static/data/fertilizer_world.csv').write_text('\n'.join(lines) + '\n', encoding='utf-8')
        for wp in WORLDS:
            for lang in ('en', 'th'):
                prefix = PREFIX[lang]
                wf = fp.world_fill(wp, FERT)
                html = env.get_template('embed_simple.html').render(
                    lang=lang, base_url=BASE_URL, ver=ver, page_url=f"{prefix}/fertilizer/world/{wp['slug']}/",
                    title=(wp['title_th'] if lang == 'th' else wp['title_en']),
                    lead=(f"{wf['usd']:,.0f} ดอลลาร์/ตัน ({pp.fdate(datetime.date.fromisoformat(wf['date']), 'th', True)})" if lang == 'th'
                          else f"${wf['usd']:,.0f} per tonne ({datetime.date.fromisoformat(wf['date']).strftime('%B %Y')})"),
                    chart=pp.fert_chart(FERT, [wp['key']], lang, years=10),
                    unit=('ดอลลาร์สหรัฐต่อตัน' if lang == 'th' else 'US dollars per tonne'), source=('ธนาคารโลก' if lang == 'th' else 'World Bank'))
                out = DIST / f"{prefix.lstrip('/')}/embed/fertilizer-{wp['slug']}/index.html".lstrip('/')
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(html, encoding='utf-8')

    # RSS feed for the weekly brief: one item per week (guid = week), so readers get a new post each Monday
    write_brief_feeds(load_brief())

    # 404 (bilingual, root)
    ctx = dict(lang='th', T=I18N['th'], prefix='', url='/404', base_url=BASE_URL, year=datetime.date.today().year, ver=ver)
    html = env.get_template('base.html').render(
        page=dict(title='ไม่พบหน้านี้ | Page not found | rice.ag', description='Page not found', kind=None),
        content=env.get_template('en/404.html').render(**ctx), scripts='', section='',
        url_en='/en/', url_th='/', alt_url='/en/', alt_lang='en', jsonld='{}', **ctx)
    (DIST / '404.html').write_text(html.replace('<link rel="canonical" href="https://rice.ag/404">', '<meta name="robots" content="noindex">'), encoding='utf-8')

    # sitemap with hreflang
    xs = ['<?xml version="1.0" encoding="UTF-8"?>',
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    for path in sitemap:
        for lang in ('en', 'th'):
            xs.append(f'<url><loc>{BASE_URL}{url_for(path, lang)}</loc><lastmod>{TODAY}</lastmod>'
                      f'<xhtml:link rel="alternate" hreflang="en" href="{BASE_URL}{url_for(path, "en")}"/>'
                      f'<xhtml:link rel="alternate" hreflang="th" href="{BASE_URL}{url_for(path, "th")}"/>'
                      f'<xhtml:link rel="alternate" hreflang="x-default" href="{BASE_URL}{url_for(path, "th")}"/></url>')
    xs.append('</urlset>')
    (DIST / 'sitemap.xml').write_text('\n'.join(xs), encoding='utf-8')
    (DIST / 'robots.txt').write_text(f'User-agent: *\nAllow: /\n\nSitemap: {BASE_URL}/sitemap.xml\n')
    print('built', len(PAGES) * 2 + 1, 'pages, ver', ver)

if __name__ == '__main__':
    main()
