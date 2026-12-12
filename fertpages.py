"""Fertilizer sub-pages for rice.ag: one page per formula, blend-your-own, rice cost per rai.

Everything is computed at build time from src/static/data/fertilizer.json (see pipeline/fertilizer.py),
so the numbers are in the HTML search engines read. The calculators on the pages redo the same maths in JS.
"""
BAG = 50

# Common Thai names and what each formula is used for. Rice uses follow the Rice Department's
# Rice Knowledge Bank (rkb.ricethailand.go.th); anything not listed there is described only by its make-up.
INFO = {
    '46-0-0': dict(en='Urea', th='ยูเรีย', world='urea',
                   use_en='The cheapest common source of nitrogen. In rice it is the standard top-dressing, applied at maximum tillering and at panicle initiation.',
                   use_th='แหล่งไนโตรเจนที่ถูกที่สุดในบรรดาปุ๋ยทั่วไป ในนาข้าวใช้เป็นปุ๋ยแต่งหน้า ใส่ช่วงข้าวแตกกอสูงสุดและช่วงกำเนิดช่อดอก'),
    '21-0-0': dict(en='Ammonium sulfate', th='แอมโมเนียมซัลเฟต',
                   use_en='Nitrogen plus about 24% sulfur. The Rice Department lists it as an alternative rice top-dressing at roughly twice the urea rate.',
                   use_th='ไนโตรเจนพร้อมกำมะถันราว 24% กรมการข้าวระบุให้ใช้แต่งหน้าแทนยูเรียได้ ในอัตราราวสองเท่าของยูเรีย'),
    '0-0-60': dict(en='Potash (potassium chloride, MOP)', th='โพแทสเซียมคลอไรด์', world='kcl',
                   use_en='The cheapest source of potassium, and a base for blending NPK.', use_th='แหล่งโพแทสเซียมที่ถูกที่สุด และเป็นแม่ปุ๋ยสำหรับผสมสูตร'),
    '18-46-0': dict(en='DAP (diammonium phosphate)', th='ไดแอมโมเนียมฟอสเฟต', world='dap',
                    use_en='The main source of phosphate, and the usual base for blending 16-20-0 and other rice formulas.',
                    use_th='แหล่งฟอสเฟตหลัก และเป็นแม่ปุ๋ยสำหรับผสมสูตร 16-20-0 และสูตรนาข้าวอื่น ๆ'),
    '16-20-0': dict(en='Ammonium phosphate (rice starter)', th='แอมโมเนียมฟอสเฟต (สูตรรองพื้นนาข้าว)',
                    use_en='The Rice Department\'s recommended basal fertilizer for rice on clay soils, 25-35 kg per rai.',
                    use_th='ปุ๋ยรองพื้นนาข้าวในดินเหนียวตามคำแนะนำของกรมการข้าว อัตรา 25-35 กก./ไร่'),
    '16-16-8': dict(en='Rice basal NPK', th='สูตรรองพื้นนาดินทราย',
                    use_en='The Rice Department\'s recommended basal fertilizer for rice on loam and sandy soils.',
                    use_th='ปุ๋ยรองพื้นนาข้าวในดินร่วนและดินทรายตามคำแนะนำของกรมการข้าว'),
    '15-15-15': dict(en='Balanced NPK', th='สูตรเสมอ',
                     use_en='A balanced compound. The Rice Department lists it as a basal option for rice on loam and sandy soils; also widely used on vegetables and fruit.',
                     use_th='ปุ๋ยสูตรเสมอ กรมการข้าวระบุเป็นทางเลือกปุ๋ยรองพื้นนาข้าวในดินร่วนและดินทราย ใช้มากกับผักและไม้ผลด้วย'),
    '16-16-16': dict(en='Balanced NPK', th='สูตรเสมอ', use_en='A balanced compound used on vegetables, fruit and field crops.',
                     use_th='ปุ๋ยสูตรเสมอ ใช้กับผัก ไม้ผล และพืชไร่'),
    '13-13-21': dict(en='High-potash NPK', th='สูตรโพแทสสูง',
                     use_en='A compound with extra potassium. The Rice Department lists it for rice on loam and sandy soils at 30-45 kg per rai; also used for fruit fill.',
                     use_th='ปุ๋ยที่มีโพแทสเซียมสูง กรมการข้าวระบุให้ใช้กับนาข้าวในดินร่วนและดินทราย อัตรา 30-45 กก./ไร่ ใช้กับไม้ผลช่วงบำรุงผลด้วย'),
    '16-8-8': dict(en='Nitrogen-rich NPK', th='สูตรไนโตรเจนสูง', use_en='A nitrogen-heavy compound, often sold as a rice or urea substitute.',
                   use_th='ปุ๋ยที่มีไนโตรเจนสูง มักขายเป็นปุ๋ยนาข้าวหรือปุ๋ยใช้แทนยูเรีย'),
    '8-24-24': dict(en='Phosphate and potash NPK', th='สูตรฟอสเฟตและโพแทสสูง', use_en='Low nitrogen, high phosphate and potash; used for flowering and fruiting.',
                    use_th='ไนโตรเจนต่ำ ฟอสเฟตและโพแทสสูง ใช้ช่วงออกดอกและติดผล'),
    '15-0-0': dict(en='Calcium nitrate', th='แคลเซียมไนเตรต', use_en='Nitrogen with calcium, mostly for vegetables and fruit.',
                   use_th='ไนโตรเจนพร้อมแคลเซียม ใช้กับผักและไม้ผลเป็นหลัก'),
}

STRAIGHTS = {'N': ('46-0-0', 46), 'P': ('18-46-0', 46), 'K': ('0-0-60', 60)}
BLEND_TARGETS = ['16-20-0', '16-16-8', '15-15-15', '16-8-8', '13-13-21', '16-16-16', '20-8-20', '8-24-24']


def npk(key):
    return tuple(int(x) for x in key.split('-'))


def blend(target, prices, amount=100):
    """kg of urea, DAP, potash and filler to make `amount` kg of a target N-P-K, and the cost.
    DAP supplies all the phosphate (and some nitrogen), urea the rest of the nitrogen, potash the potassium.
    prices: baht per 50 kg bag for '46-0-0', '18-46-0', '0-0-60'. Returns None if the target is too concentrated."""
    n, p, k = target
    dap = amount * p / 46
    urea = (amount * n / 100 - dap * 0.18) / 0.46
    mop = amount * k / 60
    if urea < 0:  # more nitrogen from DAP than the target wants: not possible with these three
        return None
    filler = amount - dap - urea - mop
    if filler < -0.01:
        return None
    parts = [('46-0-0', urea), ('18-46-0', dap), ('0-0-60', mop)]
    if any(prices.get(f) is None for f, kg in parts if kg > 0):
        return None
    cost = sum(kg * prices[f] / BAG for f, kg in parts if kg > 0)
    return dict(urea=round(urea, 1), dap=round(dap, 1), mop=round(mop, 1), filler=round(max(filler, 0), 1),
                cost=round(cost), per_bag=round(cost * BAG / amount))


def blend_table(F):
    by = {f['npk']: f for f in F.get('formulas', [])}
    prices = {k: by[k]['median'] for k in ('46-0-0', '18-46-0', '0-0-60') if k in by}
    rows = []
    for t in BLEND_TARGETS:
        b = blend(npk(t), prices, BAG)
        if not b:
            continue
        shop = by.get(t)
        if shop and shop.get('src') != by['46-0-0'].get('src'):
            shop = None     # compare like with like: a wholesale blend against a wholesale ready-made price only
        rows.append(dict(npk=t, **b, shop=shop['median'] if shop else None,
                         saving=shop['median'] - b['per_bag'] if shop else None))
    saved = [r for r in rows if r['saving'] is not None]
    return dict(prices=prices, rows=rows, best=max(saved, key=lambda r: r['saving']) if saved else None)


def formula_pages(F):
    """Which formulas get their own page: every formula seen at 3 or more brands, plus the straights and rice formulas."""
    keep = {'46-0-0', '16-20-0', '15-15-15', '0-0-60', '21-0-0', '18-46-0', '16-8-8', '13-13-21', '16-16-16', '8-24-24'}
    return [f for f in F.get('formulas', []) if f.get('src') == 'oae' or f['count'] >= 3 or f['npk'] in keep]


def src_label(f, lang):
    """Where a formula's headline price comes from, as a short label."""
    th = lang == 'th'
    if f.get('src') == 'oae':
        return 'ราคาขายส่งกรุงเทพฯ' if th else 'the Bangkok wholesale price'
    return 'ราคาขายปลีกของสหกรณ์' if th else "the co-op's retail price"


def formula_fill(f, F, lang):
    """Facts for one formula page."""
    th = lang == 'th'
    info = INFO.get(f['npk'], {})
    n, p, k = f['n'], f['p'], f['k']
    kg = dict(n=BAG * n / 100, p=BAG * p / 100, k=BAG * k / 100)
    by = {x['npk']: x for x in F.get('formulas', [])}
    prices = {x: by[x]['median'] for x in ('46-0-0', '18-46-0', '0-0-60') if x in by}
    b = blend((n, p, k), prices, BAG) if f['npk'] not in ('46-0-0', '18-46-0', '0-0-60') else None
    w = (F.get('world') or {}).get(info.get('world', ''))
    gap = f['median'] - w['thb_bag'] if w and w.get('thb_bag') else None
    imp = next((x for x in (F.get('imports') or {}).values() if x['npk'] == f['npk']), None)
    name = (info.get('th') if th else info.get('en')) or ''
    r = f.get('retail')
    if f.get('src') == 'oae':
        mon = month_name(f['month'], lang)
        if th:
            lead = (f"ปุ๋ยสูตร {f['npk']}{(' (' + name + ')') if name else ''} ราคาขายส่งกรุงเทพฯ {mon} กระสอบ 50 กก. ราว {f['median']:,} บาท"
                    f" (สำนักงานเศรษฐกิจการเกษตร)")
            lead += f" เทียบปีก่อน {f['y1']:+.1f}%" if f.get('y1') is not None else ''
            lead += f" ราคาขายปลีกในรายการของสหกรณ์ท่าบ่อ {r['median']:,} บาท" if r else ''
        else:
            lead = (f"A 50 kg bag of {f['npk']}{(' (' + name + ')') if name else ''} sold for about {f['median']:,} baht wholesale in Bangkok"
                    f" in {mon}, according to the Office of Agricultural Economics")
            lead += f", {f['y1']:+.1f}% on a year earlier" if f.get('y1') is not None else ''
            lead += f". On the Tha Bo co-op's retail list it is {r['median']:,} baht." if r else '.'
    elif th:
        lead = f"ปุ๋ยสูตร {f['npk']}{(' (' + name + ')') if name else ''} กระสอบ 50 กก. ราว {f['median']:,} บาท ตามรายการราคาขายปลีกของสหกรณ์การเกษตรท่าบ่อ"
        lead += f" ช่วง {f['low']:,}–{f['high']:,} บาท จาก {f['count']} ยี่ห้อ" if f['count'] > 1 else ''
        lead += f" คิดเป็นธาตุอาหาร 1 กก. ราว {f['per_nutrient']:.1f} บาท" if f.get('per_nutrient') else ''
    else:
        lead = f"A 50 kg bag of {f['npk']}{(' (' + name + ')') if name else ''} costs about {f['median']:,} baht on the Tha Bo farmers' co-op retail price list"
        lead += f", {f['low']:,}–{f['high']:,} baht across {f['count']} brands" if f['count'] > 1 else ''
        lead += f"; that is about {f['per_nutrient']:.1f} baht per kg of nutrient." if f.get('per_nutrient') else '.'
    return dict(f=f, info=info, name=name, kg=kg, blend=b, world=w, gap=gap, lead=lead, imp=imp, basis=src_label(f, lang),
                use=(info.get('use_th') if th else info.get('use_en')))


def month_name(d, lang):
    import datetime
    m = datetime.date.fromisoformat(d)
    th_m = ['ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.', 'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.']
    return f'{th_m[m.month - 1]} {m.year + 543}' if lang == 'th' else m.strftime('%B %Y')


# ---------------------------------------------------------------- rice: fertilizer cost per rai
# Rice Department, Rice Knowledge Bank: basal 16-20-0 (clay) or 16-16-8 (loam/sand); top-dress urea.
# Photoperiod-sensitive rice (e.g. Hom Mali): basal 25, urea 5 kg/rai. Non-sensitive: basal 30, urea 10 kg/rai.
RICE_PLAN = {
    'sensitive': {'basal': 25, 'top': 5},
    'nonsensitive': {'basal': 30, 'top': 10},
}
RICE_SOIL = {'clay': ['16-20-0', '18-20-0', '20-20-0', '16-8-8'], 'sand': ['16-16-8', '15-15-15', '13-13-21', '16-20-0']}


def rice_defaults(F):
    by = {f['npk']: f['median'] for f in F.get('formulas', [])}
    opts = {soil: [(x, by[x]) for x in lst if x in by] for soil, lst in RICE_SOIL.items()}
    top = [(x, by[x]) for x in ('46-0-0', '21-0-0') if x in by]
    examples = []
    for variety in ('sensitive', 'nonsensitive'):
        for soil in ('clay', 'sand'):
            if not opts[soil] or not top:
                continue
            bf, bp = opts[soil][0]
            tf, tp = top[0]
            plan = RICE_PLAN[variety]
            cost = plan['basal'] * bp / BAG + plan['top'] * tp / BAG
            examples.append(dict(variety=variety, soil=soil, basal_f=bf, basal_kg=plan['basal'], top_f=tf, top_kg=plan['top'],
                                 cost=round(cost)))
    return dict(opts=opts, top=top, plan=RICE_PLAN, examples=examples)


# ---------------------------------------------------------------- rice vs urea, since 1960
def affordability(F, prices):
    """Tonnes of urea one tonne of Thai 5% white rice buys, month by month (both World Bank / TREA USD prices)."""
    import datetime, statistics
    th5 = (prices.get('series') or {}).get('th_5') or {}
    urea = dict(((F.get('world') or {}).get('urea') or {}).get('hist') or [])
    if not th5.get('d') or not urea:
        return None
    epoch = datetime.date(1970, 1, 1)
    rice = {}
    for t, v in zip(th5['d'], th5['v']):
        if v:
            m = (epoch + datetime.timedelta(days=int(t))).strftime('%Y-%m-01')
            rice.setdefault(m, []).append(v)
    pts = [[m, round(statistics.mean(rice[m]) / u, 3)] for m, u in sorted(urea.items()) if m in rice and u]
    if len(pts) < 24:
        return None
    vals = sorted(v for _, v in pts)
    cur = pts[-1][1]
    rank = sum(1 for v in vals if v <= cur) / len(vals)  # share of months since 1960 with a ratio at or below today's
    return dict(hist=pts, current=cur, date=pts[-1][0], median=round(statistics.median(vals), 2),
                low=min(pts, key=lambda p: p[1]), high=max(pts, key=lambda p: p[1]), pct=round(rank * 100))


# ---------------------------------------------------------------- brands
def brand_pages(F):
    """One entry per brand on the co-op list (3+ lines): every formula it is listed at, and how far its price sits
    from that formula's median."""
    # brands are compared with the co-op's own retail median for the formula, never with a wholesale price
    med = {f['npk']: (f.get('retail') or {}).get('median') for f in F.get('formulas', [])}
    by = {}
    for f in F.get('formulas', []):
        r = f.get('retail') or {}
        for i in f['items']:
            slug = i.get('brand_slug')
            if not slug or slug == 'other':
                continue
            d = (i['price'] / r['median'] - 1) * 100 if i['size_kg'] == BAG and r.get('count', 0) > 1 else None
            b = by.setdefault(slug, dict(en=i['brand'], th=i.get('brand_th') or i['brand'], rows=[], prem=[]))
            if d is not None and not i['flag']:
                b['prem'].append(d)
            b['rows'].append(dict(npk=f['npk'], price=i['price'], size_kg=i['size_kg'], median=med.get(f['npk']), shop=i['shop'],
                                  diff=round(d, 1) if d is not None else None, flag=i['flag'], count=r.get('count', 0)))
    out = []
    for slug, b in sorted(by.items()):
        rows = b['rows']
        if len(rows) < 3:
            continue
        full = [r['price'] for r in rows if r['size_kg'] == BAG]
        th = b['th'][3:] if b['th'].startswith('ตรา') else b['th']   # templates add "ตรา" themselves
        out.append(dict(slug=slug, en=b['en'], th=th, rows=sorted(rows, key=lambda r: r['npk']),
                        n=len(rows), nf=len({r['npk'] for r in rows}), low=min(full) if full else None, high=max(full) if full else None,
                        premium=round(sum(b['prem']) / len(b['prem']), 1) if len(b['prem']) >= 2 else None))
    return out


def faq(F, lang, blendt=None, rice=None, afford=None):
    """Questions people search, answered from today's numbers. Used for the page and FAQPage JSON-LD."""
    th = lang == 'th'
    by = {f['npk']: f for f in F.get('formulas', [])}
    b0 = F.get('basis') or {}
    src_th, src_en = b0.get('name_th', 'สหกรณ์'), (b0.get('name_en') or 'co-op').replace(' Agricultural Cooperative', ' farmers\' co-op')
    out = []
    u = by.get('46-0-0')
    if u and u.get('src') == 'oae':
        r = u.get('retail')
        out.append(('ปุ๋ยยูเรีย 46-0-0 ราคากระสอบละเท่าไร' if th else 'How much is a bag of urea (46-0-0) in Thailand?',
                    (f"ราคาขายส่งกรุงเทพฯ {month_name(u['month'], lang)} ราว {u['median']:,} บาทต่อกระสอบ 50 กก. (สำนักงานเศรษฐกิจการเกษตร)"
                     + (f" ราคาขายปลีกในรายการของสหกรณ์ท่าบ่อ {r['median']:,} บาท" if r else '') if th else
                     f"About {u['median']:,} baht for a 50 kg bag wholesale in Bangkok in {month_name(u['month'], lang)} (Office of Agricultural Economics)."
                     + (f" On the Tha Bo co-op's retail list it is {r['median']:,} baht." if r else ''))))
    elif u:
        out.append(('ปุ๋ยยูเรีย 46-0-0 ราคากระสอบละเท่าไร' if th else 'How much is a bag of urea (46-0-0) in Thailand?',
                    (f"ราว {u['median']:,} บาทต่อกระสอบ 50 กก. ตามรายการราคาของ{src_th}" if th else
                     f"About {u['median']:,} baht for a 50 kg bag on the {src_en}'s price list.")))
    a = by.get('16-20-0')
    if a:
        out.append(('ปุ๋ย 16-20-0 ใช้กับอะไร ราคาเท่าไร' if th else 'What is 16-20-0 used for, and what does it cost?',
                    (f"เป็นปุ๋ยรองพื้นนาข้าวในดินเหนียวตามคำแนะนำของกรมการข้าว อัตรา 25-35 กก./ไร่ ราคา{src_label(a, lang)}ราว {a['median']:,} บาทต่อกระสอบ" if th else
                     f"It is the Rice Department's recommended basal fertilizer for rice on clay soils, at 25-35 kg per rai. It costs about {a['median']:,} baht a bag at {src_label(a, lang)}.")))
    n = (F.get('nutrients') or {}).get('N') or []
    if n:
        out.append(('ปุ๋ยสูตรไหนให้ไนโตรเจนถูกที่สุด' if th else 'Which fertilizer gives the cheapest nitrogen?',
                    (f"ตอนนี้ {n[0]['npk']} ให้ไนโตรเจนราว {n[0]['baht_per_kg']:.1f} บาทต่อกก. รองลงมาคือ " + ', '.join(f"{x['npk']} {x['baht_per_kg']:.1f}" for x in n[1:3]) + " บาท" if th else
                     f"Right now {n[0]['npk']}, at about {n[0]['baht_per_kg']:.1f} baht per kg of nitrogen, then " + ', '.join(f"{x['npk']} at {x['baht_per_kg']:.1f}" for x in n[1:3]) + '.')))
    if blendt and blendt.get('best'):
        b = blendt['best']
        out.append(('ผสมปุ๋ยใช้เองถูกกว่าซื้อสำเร็จไหม' if th else 'Is it cheaper to blend your own fertilizer?',
                    (f"มักถูกกว่า ที่ราคาวันนี้ สูตร {b['npk']} ผสมจากยูเรีย DAP และโพแทส ถูกกว่าซื้อสำเร็จราว {b['saving']:,} บาทต่อกระสอบ ยังไม่รวมค่าแรงผสม" if th else
                     f"Usually. At today's prices, mixing {b['npk']} from urea, DAP and potash costs about {b['saving']:,} baht a bag less than buying it ready-made, before mixing labour.")))
    if rice and rice.get('examples'):
        c = [e['cost'] for e in rice['examples']]
        out.append(('ใส่ปุ๋ยนาข้าว ต้นทุนไร่ละเท่าไร' if th else 'How much does fertilizer for rice cost per rai?',
                    (f"ตามอัตราที่กรมการข้าวแนะนำ ค่าปุ๋ยเคมีราว {min(c):,}–{max(c):,} บาทต่อไร่ต่อฤดู ขึ้นกับพันธุ์ข้าวและชนิดดิน" if th else
                     f"At the Rice Department's recommended rates, about {min(c):,}–{max(c):,} baht per rai per season, depending on variety and soil.")))
    if afford:
        out.append(('ตอนนี้ปุ๋ยแพงเมื่อเทียบกับราคาข้าวไหม' if th else 'Is fertilizer expensive compared with rice right now?',
                    (f"ใช่ ข้าวขาว 5% 1 ตันซื้อยูเรียได้ {afford['current']:.2f} ตัน ต่ำกว่าค่ากลางตั้งแต่ปี 2503 ที่ {afford['median']:.2f} ตัน มีเพียงราว {afford['pct']}% ของเดือนตั้งแต่ปี 2503 ที่ต่ำกว่าหรือเท่านี้" if th else
                     f"Yes. A tonne of Thai 5% rice buys {afford['current']:.2f} tonnes of urea, against a median of {afford['median']:.2f} since 1960; only about {afford['pct']}% of months since 1960 were as low or lower.")))
    out.append(('ร้านขายปุ๋ยแพงเกินไป แจ้งได้ที่ไหน' if th else 'Where can I report a shop overcharging for fertilizer?',
                ('แจ้งสำนักงานพาณิชย์จังหวัด หรือสายด่วนกรมการค้าภายใน 1569' if th else
                 "Contact your provincial commerce office, or the Department of Internal Trade's 1569 hotline.")))
    return out


# ---------------------------------------------------------------- world benchmark pages
WORLD_PAGES = [  # slug, World Bank series id, the World Bank's own name for the series
    dict(slug='urea', key='urea', wb='Urea, E. Europe', thai='46-0-0',
         en='Urea', th='ยูเรีย', title_en='Urea price', title_th='ราคายูเรียตลาดโลก'),
    dict(slug='dap', key='dap', wb='DAP', thai='18-46-0', en='DAP (diammonium phosphate)', th='DAP (ไดแอมโมเนียมฟอสเฟต)',
         title_en='DAP price', title_th='ราคา DAP ตลาดโลก'),
    dict(slug='potash', key='kcl', wb='Potassium chloride', thai='0-0-60', en='Potash (potassium chloride)', th='โพแทสเซียมคลอไรด์',
         title_en='Potash price', title_th='ราคาโพแทสตลาดโลก'),
    dict(slug='tsp', key='tsp', wb='TSP', thai=None, en='TSP (triple superphosphate)', th='TSP (ทริปเปิลซูเปอร์ฟอสเฟต)',
         title_en='Triple superphosphate (TSP) price', title_th='ราคา TSP ตลาดโลก'),
    dict(slug='phosphate-rock', key='rock', wb='Phosphate rock', thai=None, en='Phosphate rock', th='หินฟอสเฟต',
         title_en='Phosphate rock price', title_th='ราคาหินฟอสเฟตตลาดโลก'),
]


def world_fill(wp, F, lang='en'):
    """Facts for one world benchmark page, from fertilizer.json. Thai pages get every number in baht per tonne,
    converted month by month at that month's exchange rate (World Bank publishes US dollars)."""
    import statistics
    import pricepages as pp
    w = (F.get('world') or {}).get(wp['key'])
    if not w or len(w.get('hist') or []) < 24:
        return None
    h = w['hist']
    if lang == 'th':
        h = [(a, round(v * r)) for a, v in h if (r := pp.fx_at(a))]
    d = dict(h)
    last_d, last_v = h[-1]
    y, m = int(last_d[:4]), int(last_d[5:7])
    m1 = d.get(f"{y if m > 1 else y - 1}-{(m - 1 or 12):02d}-01")
    years = {}
    for a, v in h:
        years.setdefault(int(a[:4]), []).append(v)
    yrows = [dict(year=yy, avg=round(statistics.mean(v)), lo=round(min(v)), hi=round(max(v)), months=len(v)) for yy, v in sorted(years.items(), reverse=True)]
    for i, r in enumerate(yrows[:-1]):
        r['chg'] = round((r['avg'] / yrows[i + 1]['avg'] - 1) * 100, 1)
    hi = max(h, key=lambda p: p[1]); lo = min(h, key=lambda p: p[1])
    th_f = next((f for f in F.get('formulas', []) if f['npk'] == wp['thai']), None) if wp['thai'] else None
    return dict(wp=wp, w=w, date=last_d, usd=last_v, unit='บาท/ตัน' if lang == 'th' else 'USD/t', usd_raw=w['hist'][-1][1], m1=round((last_v / m1 - 1) * 100, 1) if m1 else None, y1=w.get('y1'),
                ath=hi, atl=lo, first=h[0][0], months=list(reversed(h[-24:])), years=yrows, thai=th_f,
                avg10=round(statistics.mean(v for a, v in h if int(a[:4]) > y - 10)))


def seasonality(F, key, start=2006, end=None):
    """Average % gap between each calendar month and its year's average, over complete years [start, end].
    Small, noisy numbers: shown with the spread so nobody reads more into them than is there."""
    import statistics
    h = ((F.get('world') or {}).get(key) or {}).get('hist') or []
    years = {}
    for d, v in h:
        years.setdefault(int(d[:4]), {})[int(d[5:7])] = v
    full = sorted(y for y, ms in years.items() if len(ms) == 12 and y >= start and (end is None or y <= end))
    if len(full) < 8:
        return None
    dev = {m: [] for m in range(1, 13)}
    for y in full:
        avg = statistics.mean(years[y].values())
        for m, v in years[y].items():
            dev[m].append((v / avg - 1) * 100)
    rows = [dict(m=m, avg=round(statistics.mean(dev[m]), 1), below=sum(1 for x in dev[m] if x < 0)) for m in range(1, 13)]
    lo = min(rows, key=lambda r: r['avg']); hi = max(rows, key=lambda r: r['avg'])
    return dict(rows=rows, years=len(full), first=full[0], last=full[-1], low=lo, high=hi)


def season_svg(s, lang):
    """A 12-bar chart of the monthly pattern (bars below zero = cheaper than the year's average)."""
    if not s:
        return ''
    TH = ['ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.', 'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.']
    EN = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
    W, H, L, T, B = 760, 260, 70, 16, 34
    m = max(abs(r['avg']) for r in s['rows']) or 1
    m = (int(m) // 2 + 1) * 2
    bw = (W - L - 10) / 12
    Y = lambda v: T + (1 - (v + m) / (2 * m)) * (H - T - B)
    o = [f'<svg class="px-svg px-static" viewBox="0 0 {W} {H}" role="img" aria-label="{"รูปแบบราคาตามเดือน" if lang == "th" else "Price pattern by month"}">']
    for v in (-m, 0, m):
        o.append(f'<line class="px-grid" x1="{L}" x2="{W - 10}" y1="{Y(v):.1f}" y2="{Y(v):.1f}"/>'
                 f'<text class="px-tick" x="{L - 6}" y="{Y(v) + 4:.1f}" text-anchor="end">{(format(v, "+d") if v else "0")}%</text>')
    for i, r in enumerate(s['rows']):
        x = L + i * bw + bw * 0.15
        y0, y1 = Y(0), Y(r['avg'])
        cls = 'fs-lo' if r['avg'] < 0 else 'fs-hi'
        o.append(f'<rect class="{cls}" x="{x:.1f}" y="{min(y0, y1):.1f}" width="{bw * 0.7:.1f}" height="{abs(y1 - y0):.1f}"><title>{(TH if lang == "th" else EN)[i]} {r["avg"]:+.1f}%</title></rect>')
        o.append(f'<text class="px-tick fs-m" x="{x + bw * 0.35:.1f}" y="{H - 10}" text-anchor="middle">{(TH if lang == "th" else EN)[i]}</text>')
    o.append('</svg>')
    return ''.join(o)


# ---------------------------------------------------------------- brand names (data/fert_brands.json overrides)

BRAND_NAMES = {'rabbit': ('Rabbit', 'กระต่าย'), 'cow-plough': ('Cow Head & Plough', 'หัววัวคันไถ'), 'top-one': ('Top One', 'ท็อปวัน'),
               'rung-arun': ('Rung Arun', 'รุ่งอรุณ'), 'crown': ('Crown', 'มงกุฎ'), 'yara': ('Yara', 'ยาร่า'), 'entec': ('Entec', 'เอ็นเทค'),
               'other': ('Other brand', 'ยี่ห้ออื่น')}


def bname(slug, lang, extra=None):
    n = (extra or {}).get(slug) or BRAND_NAMES.get(slug)
    if not n:
        return slug
    return n[1] if lang == 'th' else n[0]
