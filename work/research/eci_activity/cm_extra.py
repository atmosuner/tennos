"""Data-suggested variants (cohort analysis pointed the opposite way): growth rate that is
HIGHER when opportunity density / expected activity in the gap is LOW (rho < 0)."""
import os as _os, sys as _sys
HERE = _os.path.dirname(_os.path.abspath(__file__))
WORK = _os.environ.get('ECI_WORK') or _sys.exit('set ECI_WORK to a scratch folder (see README.md)')
WORK = WORK.rstrip('/') + '/'; _os.makedirs(WORK + 'act/out', exist_ok=True)
_sys.path.insert(0, HERE); _sys.path.insert(0, _os.path.join(HERE, '..', '..'))
import sys, json
B = WORK
sys.argv = ['x']
import cm
FAM = {'C20 opportunity-scarcity multiplier (rho<0)': [({'G': G, 'rho': r}, cm.mult(G, r, 'el')) for r in (-0.15, -0.3) for G in (5.5, 6.0, 6.5)],
       'C21 low-activity multiplier (rho<0)': [({'G': G, 'rho': r}, cm.mult(G, r, 'ema')) for r in (-0.1, -0.2) for G in (5.5, 6.0, 6.5)]}
RES = {}
for fam, cands in FAM.items():
    best = None
    for params, gf in cands:
        r = cm.evaluate(gf); r['params'] = params
        print(f'  {fam:42s} {json.dumps(params):30s} fit {r["fit"]:.5f} val {r["val"]:.5f} | ret3 fit {r["ret3_fit"]:.5f} val {r["ret3_val"]:.5f}', flush=True)
        if best is None or r['fit'] < best['fit']: best = r
    RES[fam] = best
    print(f'* {fam:42s} {json.dumps(best["params"])} val {best["val"]:.5f} holdout {best["holdout"]:.5f} ret3 val {best["ret3_val"]:.5f} holdout {best["ret3_holdout"]:.5f}', flush=True)
json.dump(RES, open(B + 'act/cm_extra.json', 'w'), indent=1)
