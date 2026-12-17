"""Separate the Dec-Jan effect: seasonal rate vs a one-off variance jump when the player's natural
age category changes inside the gap (1 January of an even/odd birth-year boundary)."""
import os as _os, sys as _sys
HERE = _os.path.dirname(_os.path.abspath(__file__))
WORK = _os.environ.get('ECI_WORK') or _sys.exit('set ECI_WORK to a scratch folder (see README.md)')
WORK = WORK.rstrip('/') + '/'; _os.makedirs(WORK + 'act/out', exist_ok=True)
_sys.path.insert(0, HERE); _sys.path.insert(0, _os.path.join(HERE, '..', '..'))
import sys, json
from datetime import date
B = WORK
sys.argv = ['x']
import cm
from cm import R, O, ROWF, OBSF
import build_ratings as br
def mark(f, by, t0, t1):
    n0 = br.natural_category(by, date.fromordinal(t0).year) if by else None
    n1 = br.natural_category(by, date.fromordinal(t1).year) if by else None
    f['catchg'] = int(bool(n0 and n1 and n0 != n1))
last = {}
for i, x in enumerate(R):
    if ROWF[i]: mark(ROWF[i], x['by'], last[x['pid']], x['day'])
    last[x['pid']] = x['day']
for o, f in zip(O, OBSF): x = R[o['gi']]; mark(f, x['by'], x['day'], o['D'])
print('gaps with category change', sum(1 for f in ROWF if f and f['catchg']), 'obs', sum(f['catchg'] for f in OBSF))
def jump(G, Jv): return lambda f: G * G * f['dt'] + Jv * Jv * f['catchg']
def both(G, Gs, Jv): return lambda f: G * G * (f['dt'] - f['seas']) + Gs * Gs * f['seas'] + Jv * Jv * f['catchg']
FAM = {'C16b seasonal, wider grid': [({'G': G, 'Gs': Gs}, cm.seasonal(G, Gs)) for G in (5.5, 6.0) for Gs in (8.0, 10.0, 12.0)],
       'C22 calendar + category-change jump': [({'G': 6.0, 'J': J}, jump(6.0, J)) for J in (40.0, 60.0, 80.0, 100.0)],
       'C23 seasonal + category-change jump': [({'G': 6.0, 'Gs': Gs, 'J': J}, both(6.0, Gs, J)) for Gs in (6.0, 8.0) for J in (40.0, 70.0)]}
RES = {}
for fam, cands in FAM.items():
    best = None
    for params, gf in cands:
        r = cm.evaluate(gf); r['params'] = params
        print(f'  {fam:38s} {json.dumps(params):34s} fit {r["fit"]:.5f} val {r["val"]:.5f} hold {r["holdout"]:.5f} | ret3 val {r["ret3_val"]:.5f}', flush=True)
        if best is None or r['fit'] < best['fit']: best = r
    RES[fam] = best
    print(f'* {fam:38s} {json.dumps(best["params"])} val {best["val"]:.5f} holdout {best["holdout"]:.5f} ret3 val {best["ret3_val"]:.5f} holdout {best["ret3_holdout"]:.5f}', flush=True)
json.dump(RES, open(B + 'act/cm_season.json', 'w'), indent=1)
