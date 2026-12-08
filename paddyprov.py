"""Paddy price cards for the homepage: DIT dry-paddy price per kilo and tonne, the fresh-paddy
(25% moisture) dry-weight ceiling, and 7-day / 1-month changes in baht.

Province paddy pages were removed in Dec 2026: there is no provincial paddy price data, only national
DIT prices. Add province pages back only when a real local price source exists.
"""
import pricepages as pp

FRESH, STD = 25.0, 15.0                    # typical harvest moisture, standard moisture of the reference price
FRESH_K = (100 - FRESH) / (100 - STD)      # dry-weight share of a kilo of fresh paddy

TYPES = {'white': 'dit_paddy', 'napi': 'dit_paddy_supan', 'hm': 'dit_paddy_hm', 'glu': 'dit_paddy_glu', 'pathum': 'dit_paddy_pathum'}


def card(data, key, lang):
    st = pp.stats(data, TYPES[key])
    if not st or not st['thb']:
        return None
    s = st['s']
    return dict(key=key, id=st['id'], full=st['th'] if lang == 'th' else st['en'],
                kg=st['thb'] / 1000, fresh=st['thb'] / 1000 * FRESH_K, t=st['thb'], date=st['date'],
                w1=pp.change(s, 7, s.get('thb')), m1=st['m1_thb'],
                hub='glutinous-paddy' if key == 'glu' else ('hom-mali-paddy' if key == 'hm' else 'thailand-paddy'))


def cards(data, order, lang):
    return [c for c in (card(data, k, lang) for k in order) if c]
