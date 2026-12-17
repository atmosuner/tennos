"""Phase 5 controlled comparisons + multicollinearity.
Excess-dispersion ratio rho = sum(S^2 - V - c*Krd) / sum(a^2 * s^2 * J^2) under the current eci-1
shadow RD (a, c fitted on the fit split). rho = 1: the current model already predicts the group's
rating error; rho > 1: the group's ratings are less reliable than eci-1 says.
Groups are compared inside strata (prior shadow RD x age group x career length) and directly
standardized; player-clustered bootstrap for the B-A difference."""
import os as _os, sys as _sys
HERE = _os.path.dirname(_os.path.abspath(__file__))
WORK = _os.environ.get('ECI_WORK') or _sys.exit('set ECI_WORK to a scratch folder (see README.md)')
WORK = WORK.rstrip('/') + '/'; _os.makedirs(WORK + 'act/out', exist_ok=True)
_sys.path.insert(0, HERE); _sys.path.insert(0, _os.path.join(HERE, '..', '..'))
import sys, math, random, json
from collections import defaultdict
B = WORK
sys.argv = ['x']
import cm
from cm import R, O, OBSF, ROWF, RET, L
r0 = cm.evaluate(cm.cal(6.0), ret_ks=(1, 3, 10), keep=True)
s2, a2, c = r0['_snap']; after = r0['_after']
out = {}
def bucket(v, cuts):
    for i, t in enumerate(cuts):
        if v <= t: return i
    return len(cuts)
def strat_snap(j):
    o = O[j]; x = R[o['gi']]
    return (bucket(after[o['gi']], (65, 90, 130)), bucket(x['ag'] or 12, (10, 12)), bucket(o['ncar'], (15, 50)))
def items_snap(sel):
    for j, (o, f) in enumerate(zip(O, OBSF)):
        if sel(o, f): yield j, o['pid'], o['S'] ** 2 - o['V'] - c * o['Krd'], a2 * s2[j] * o['J'] ** 2, strat_snap(j)
def ratio(items):
    num = sum(t[2] for t in items); den = sum(t[3] for t in items)
    return num / den if den else float('nan')
def standardized(ga, gb):
    """direct standardization over strata present in both groups."""
    sa, sb = defaultdict(list), defaultdict(list)
    for t in ga: sa[t[4]].append(t)
    for t in gb: sb[t[4]].append(t)
    ks = [k for k in sa if k in sb]
    W = {k: sum(t[3] for t in sa[k]) + sum(t[3] for t in sb[k]) for k in ks}; tw = sum(W.values())
    ra = sum(W[k] * ratio(sa[k]) for k in ks) / tw; rb = sum(W[k] * ratio(sb[k]) for k in ks) / tw
    return ra, rb
def compare(name, ga, gb, nb=200):
    ga, gb = list(ga), list(gb)
    ra, rb = standardized(ga, gb)
    pids = sorted({t[1] for t in ga} | {t[1] for t in gb}); random.seed(11)
    bya, byb = defaultdict(list), defaultdict(list)
    for t in ga: bya[t[1]].append(t)
    for t in gb: byb[t[1]].append(t)
    d = []
    for _ in range(nb):
        smp = [random.choice(pids) for _ in pids]
        xa = [t for p in smp for t in bya.get(p, ())]; xb = [t for p in smp for t in byb.get(p, ())]
        try:
            u, v = standardized(xa, xb); d.append(v - u)
        except ZeroDivisionError: pass
    d.sort(); lo, hi = d[int(0.025 * len(d))], d[int(0.975 * len(d)) - 1]
    print(f'{name:58s} nA {len(ga):6d} nB {len(gb):6d}  rho_A {ra:.3f}  rho_B {rb:.3f}  B-A {rb - ra:+.3f} [95% {lo:+.3f}, {hi:+.3f}]')
    out[name] = dict(nA=len(ga), nB=len(gb), rhoA=ra, rhoB=rb, diff=rb - ra, lo=lo, hi=hi)
print('== Snapshot target (next <=10 matches), idle 45-75 days at snapshot ==')
w = lambda o, f: 45 <= f['dt'] <= 75
compare('A: 0 eligible weeks  vs  B: >=4 eligible weeks', items_snap(lambda o, f: w(o, f) and f['el'] == 0), items_snap(lambda o, f: w(o, f) and f['el'] >= 4))
compare('A: <=2 eligible weeks vs B: >=6 eligible weeks', items_snap(lambda o, f: w(o, f) and f['el'] <= 2), items_snap(lambda o, f: w(o, f) and f['el'] >= 6))
compare('C: expected matches <2 vs D: expected >=6', items_snap(lambda o, f: w(o, f) and f['ema'] < 2), items_snap(lambda o, f: w(o, f) and f['ema'] >= 6))
compare('C: expected entries <0.5 vs D: >=1.5', items_snap(lambda o, f: w(o, f) and f['emat'] < 0.5), items_snap(lambda o, f: w(o, f) and f['emat'] >= 1.5))
compare('season: gap mostly outside Dec-Jan vs mostly inside', items_snap(lambda o, f: w(o, f) and f['seas'] < 15), items_snap(lambda o, f: w(o, f) and f['seas'] >= 30))
print('\n== Return-to-competition target, gap 45-75 days ==')
for k in (1, 3, 10):
    rs2, ra2, rc = r0[f'_ret{k}']
    def items_ret(sel, k=k, rs2=rs2, ra2=ra2, rc=rc):
        for j, o in enumerate(RET[k]):
            f = ROWF[o['i']]
            if sel(f):
                st = (bucket(math.sqrt(max(rs2[j] - 36.0 * f['dt'], 3600.0)), (65, 90, 130)),   # prior shadow RD before the gap
                      bucket(R[o['i']]['ag'] or 12, (10, 12)), bucket(f['m365'], (10, 30)))
                yield j, o['pid'], o['S'] ** 2 - o['V'] - rc * o['Krd'], ra2 * rs2[j] * o['J'] ** 2, st
    ww = lambda f: 45 <= f['dt'] <= 75
    compare(f'k={k:2d}  A: 0 eligible weeks vs B: >=4', items_ret(lambda f: ww(f) and f['el'] == 0), items_ret(lambda f: ww(f) and f['el'] >= 4))
    compare(f'k={k:2d}  C: expected matches <2 vs D: >=6', items_ret(lambda f: ww(f) and f['ema'] < 2), items_ret(lambda f: ww(f) and f['ema'] >= 6))
print('\n== Excess-dispersion ratio by gap length x opportunity tertile (snapshot target, all splits) ==')
tab = {}
for lo_, hi_ in ((14, 44), (45, 89), (90, 179), (180, 365)):
    g = [(o, f, j) for j, (o, f) in enumerate(zip(O, OBSF)) if lo_ <= f['dt'] <= hi_ and f['avail']]
    dens = sorted(f['el'] / f['dt'] for _, f, _ in g); t1, t2 = dens[len(dens) // 3], dens[2 * len(dens) // 3]
    row = []
    for lo2, hi2 in ((-1, t1), (t1, t2), (t2, 9)):
        it = [(j, o['pid'], o['S'] ** 2 - o['V'] - c * o['Krd'], a2 * s2[j] * o['J'] ** 2, 0) for o, f, j in g if lo2 < f['el'] / f['dt'] <= hi2]
        row.append((round(ratio(it), 3), len(it)))
    tab[f'{lo_}-{hi_}'] = row
    print(f'  gap {lo_:3d}-{hi_:3d} d  low/mid/high opportunity density: {row}')
out['gap_x_density'] = tab
# multicollinearity on gaps >= 28 days
keys = ['dt', 'any', 'ag', 'el', 'known', 'emat', 'ema', 'z', 'seas']
X = []
for f in ROWF:
    if f and f['dt'] >= 28 and f['avail']:
        X.append([f['dt'], f['any'], f['ag'], f['el'], f['known'], f['emat'], f['ema'], f['ema'] / math.sqrt(f['emav'] + 1), f['seas']])
n = len(X); mu = [sum(r[i] for r in X) / n for i in range(len(keys))]
sd = [math.sqrt(sum((r[i] - mu[i]) ** 2 for r in X) / n) for i in range(len(keys))]
Z = [[(r[i] - mu[i]) / sd[i] for i in range(len(keys))] for r in X]
corr = [[sum(z[i] * z[j] for z in Z) / n for j in range(len(keys))] for i in range(len(keys))]
print('\n== Pearson correlation, gaps >= 28 d (n=%d) ==' % n)
print('        ' + ' '.join(f'{k:>6s}' for k in keys))
for i, k in enumerate(keys): print(f'{k:>7s} ' + ' '.join(f'{corr[i][j]:6.2f}' for j in range(len(keys))))
def r2_on_others(i, cols):
    idx = [j for j in cols if j != i]; k = len(idx)
    M = [[corr[a][b] for b in idx] for a in idx]; v = [corr[a][i] for a in idx]
    beta = cm_solve(M, v); return sum(b * corr[a][i] for b, a in zip(beta, idx))
def cm_solve(M, v):
    n_ = len(v); M = [row[:] + [v[i]] for i, row in enumerate(M)]
    for col in range(n_):
        piv = max(range(col, n_), key=lambda r: abs(M[r][col])); M[col], M[piv] = M[piv], M[col]
        for r in range(n_):
            if r != col:
                fct = M[r][col] / M[col][col]
                for kk in range(col, n_ + 1): M[r][kk] -= fct * M[col][kk]
    return [M[i][n_] / M[i][i] for i in range(n_)]
print('\nR^2 of each feature on dt alone, and VIF within {dt, el, ema, seas}:')
for i, k in enumerate(keys): print(f'  {k:6s} R2|dt {corr[i][0] ** 2:.2f}')
sub = [keys.index(k) for k in ('dt', 'el', 'ema', 'seas')]
for i in sub:
    r2 = r2_on_others(i, sub); print(f'  VIF {keys[i]:5s} {1 / (1 - r2):.1f}')
out['corr'] = {k: dict(zip(keys, corr[i])) for i, k in enumerate(keys)}
json.dump(out, open(B + 'act/cohort.json', 'w'), indent=1)
