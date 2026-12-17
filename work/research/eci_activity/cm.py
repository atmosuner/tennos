"""Phases 4-6. Confidence-model research: shadow-RD growth variants that use calendar days,
tournament opportunities and Expected Match Activity. Shadow recursion, floor/cap/start and
the confidence transform are those of eci-1; only the between-match growth term changes.
Targets: (1) snapshot target of backtest_confidence (next <=10 matches in 183 d, frozen rating);
(2) return-to-competition target (first k matches after a >=28-day gap, frozen pre-break rating).
Growth parameters are fitted on the fit split; models are selected on validation; holdout is
reported once. Output: act/cm.json, act/cm.log."""
import os as _os, sys as _sys
HERE = _os.path.dirname(_os.path.abspath(__file__))
WORK = _os.environ.get('ECI_WORK') or _sys.exit('set ECI_WORK to a scratch folder (see README.md)')
WORK = WORK.rstrip('/') + '/'; _os.makedirs(WORK + 'act/out', exist_ok=True)
_sys.path.insert(0, HERE); _sys.path.insert(0, _os.path.join(HERE, '..', '..'))
import pickle, math, sys, json, random
from collections import defaultdict
from datetime import date
B = WORK
from lib import R, O, L, Q, br, golden
F = pickle.load(open(B + 'act/feat.pkl', 'rb')); ROWF, OBSF = F['ROWF'], F['OBSF']
EMA = json.load(open(B + 'act/ema.json'))
b3 = EMA['b3']; P0, A = EMA['p0'], EMA['a']; MPT = {tuple(map(int, k.split('|'))): v for k, v in EMA['MPT'].items()}
lg = lambda p: math.log(p / (1 - p))
def pcell(k, n, loc, tc):
    pe = min(0.98, max(0.02, (k + A * P0) / (n + A)))
    x = [1.0, lg(pe), float(loc), float(tc == 1), float(tc == 2), math.log1p(n)]
    return 1 / (1 + math.exp(-sum(b * v for b, v in zip(b3, x))))
def ema(f):
    e = v = t = 0.0
    for idx, cnt in enumerate(f['cells']):
        if cnt:
            loc, tc = divmod(idx, 3); p = pcell(f['k'], f['n'], loc, tc)
            m = MPT.get((tc, f['nat'] or 12), MPT.get((tc, 12), 3.0))
            e += cnt * p * m; t += cnt * p; v += cnt * (p * (1 - p) * m * m + p * m)
    return e, v, t
def age_of(by, day): return (day - date(by, 7, 1).toordinal()) / 365.25 if by else 11.0
for i, f in enumerate(ROWF):
    if f: f['ema'], f['emav'], f['emat'] = ema(f); f['age'] = age_of(R[i]['by'], R[i]['day'])
for o, f in zip(O, OBSF):
    f['ema'], f['emav'], f['emat'] = ema(f); f['age'] = age_of(R[o['gi']]['by'], o['D'])
# fit-period average opportunity densities (fallback when calendar data is unavailable)
fg = [f for i, f in enumerate(ROWF) if f and f['avail'] and f['dt'] >= 7 and R[i]['day'] <= L - 732]
DENS = {k: sum(f[k] for f in fg) / sum(f['dt'] for f in fg) for k in ('el', 'ema', 'any', 'ag', 'known', 'emat')}
print('fit-period densities per day', {k: round(v, 4) for k, v in DENS.items()})
def val(f, k):
    return f[k] if f['avail'] else DENS.get(k, 0.0) * f['dt']
SH_START, SH_FLOOR, SH_CAP = 200.0, 60.0, 250.0
def replay(gfun):
    """shadow replay with growth gfun(f) (variance added over a gap). Returns (after, pre) per row."""
    after = [0.0] * len(R); pre = [0.0] * len(R); rd = {}
    add = [gfun(f) if f else 0.0 for f in ROWF]
    i = 0
    while i < len(R):
        a, b = R[i], R[i + 1]
        for x, j in ((a, i), (b, i + 1)):
            p = x['pid']; pre[j] = SH_START if p not in rd else min(SH_CAP, math.sqrt(rd[p] ** 2 + add[j]))
        for x, y, j, jo in ((a, b, i, i + 1), (b, a, i + 1, i)):
            r0 = pre[j]; ro = pre[jo]
            g = 1.0 / math.sqrt(1.0 + 3.0 * Q * Q * ro * ro / math.pi ** 2)
            e = 1.0 / (1.0 + 10 ** (-g * (x['rb'] - x['ro']) / br.SCALE))
            after[j] = max(SH_FLOOR, math.sqrt(1.0 / (1.0 / (r0 * r0) + Q * Q * g * g * e * (1 - e))))
        rd[a['pid']] = after[i]; rd[b['pid']] = after[i + 1]
        i += 2
    return after, pre
def split(D):
    return 'holdout' if D > L - 183 else 'val' if L - 549 < D <= L - 366 else 'fit' if D <= L - 732 else None
SP = defaultdict(list)
for j, o in enumerate(O):
    s = split(o['D'])
    if s: SP[s].append(j)
# return-to-competition dataset: rows with a gap >= 28 days, next k rated matches, rating frozen at rb
gidx = defaultdict(list)
for i, x in enumerate(R): gidx[x['pid']].append(i)
pos = {}
for p, v in gidx.items():
    for n, i in enumerate(v): pos[i] = n
RET = {k: [] for k in (1, 3, 5, 10)}
E = lambda a, b: 1 / (1 + 10 ** ((b - a) / br.SCALE))
for i, f in enumerate(ROWF):
    if not f or f['dt'] < 28 or R[i]['ret']: continue
    seq = gidx[R[i]['pid']][pos[i]:]; d0 = R[i]['day']
    cum = 0.0; S = V = J = K = Kr = 0.0; n = 0
    for j in seq:
        x = R[j]
        if x['day'] >= d0 + 183: break
        if not x['ret']:
            e = E(x['rb'] - cum, x['ro']); v = e * (1 - e)
            S += x['won'] - e; V += v; J += Q * v; K += (Q * v) ** 2; Kr += (Q * v * x['rdo']) ** 2; n += 1
            if n in RET: RET[n].append(dict(i=i, D=d0, S=S, V=V, J=J, K=K, Krd=Kr, pid=x['pid']))
            if n == 10: break
        cum += x['ra'] - x['rb']
RSP = {k: defaultdict(list) for k in RET}
for k, rows in RET.items():
    for j, o in enumerate(rows):
        s = split(o['D'])
        if s: RSP[k][s].append(j)
print('return obs', {k: {s: len(v) for s, v in RSP[k].items()} for k in RSP})
def nll_rows(rows, idx, s2, a2, c):
    t = 0.0
    for j in idx:
        o = rows[j]; v = o['V'] + a2 * s2[j] * o['J'] ** 2 + c * o['Krd']
        t += 0.5 * (math.log(v) + o['S'] ** 2 / v)
    return t / len(idx)
def fitac(rows, idx, s2, it=18):
    a2, c = 0.76, 0.5
    for _ in range(2):
        a2 = golden(lambda v: nll_rows(rows, idx, s2, v, c), 0.05, 3.0, it)
        c = golden(lambda v: nll_rows(rows, idx, s2, a2, v), 0.0, 3.0, it)
    return a2, c
def snapshot_s2(after, gfun):
    return [min(SH_CAP, math.sqrt(after[o['gi']] ** 2 + gfun(f))) ** 2 for o, f in zip(O, OBSF)]
def evaluate(gfun, ret_ks=(3,), keep=False):
    after, pre = replay(gfun)
    s2 = snapshot_s2(after, gfun)
    a2, c = fitac(O, SP['fit'], s2)
    r = {'a': math.sqrt(a2), 'c': c}
    for s in ('fit', 'val', 'holdout'): r[s] = nll_rows(O, SP[s], s2, a2, c)
    for k in ret_ks:
        rs2 = [pre[o['i']] ** 2 for o in RET[k]]
        ra2, rc = fitac(RET[k], RSP[k]['fit'], rs2)
        for s in ('fit', 'val', 'holdout'): r[f'ret{k}_{s}'] = nll_rows(RET[k], RSP[k][s], rs2, ra2, rc)
        if keep: r[f'_ret{k}'] = (rs2, ra2, rc)
    if keep: r['_snap'] = (s2, a2, c); r['_after'] = after; r['_pre'] = pre
    return r
# ---------------------------------------------------------------- candidate families
def cal(G): return lambda f: G * G * f['dt']
def nonlin(G, k, d0=30.0): return lambda f: G * G * d0 * (f['dt'] / d0) ** k if f['dt'] > 0 else 0.0
def grace(G, N): return lambda f: G * G * max(0, f['dt'] - N)
def opp_only(T): return lambda f: T * T * val(f, 'el')
def cal_opp(G, T, key): return lambda f: G * G * f['dt'] + T * T * val(f, key)
def cal_geo(G, T, lam): return lambda f: G * G * f['dt'] + T * T * ((f['known'] + lam * f['other']) if f['avail'] else DENS['el'] * f['dt'])
def ema_only(T): return lambda f: T * T * val(f, 'ema')
def cal_z(G, T): return lambda f: G * G * f['dt'] + T * T * ((f['ema'] / math.sqrt(f['emav'] + 1.0)) if f['avail'] else 0.0)
def cal_opp_ema(G, T1, T2): return lambda f: G * G * f['dt'] + T1 * T1 * val(f, 'el') + T2 * T2 * val(f, 'ema')
def mult(G, rho, key):
    d = DENS[key]
    def g(f):
        if f['dt'] <= 0: return 0.0
        dens = (f[key] / f['dt']) if f['avail'] else d
        return G * G * f['dt'] * ((dens + 0.2 * d) / (1.2 * d)) ** rho
    return g
def seasonal(G, Gs): return lambda f: G * G * (f['dt'] - f['seas']) + Gs * Gs * f['seas']
def agedep(G, eta): return lambda f: G * G * f['dt'] * max(0.2, 1 + eta * (11.0 - f['age']) / 3.0)
FAM = {
 'C00 eci-1 (calendar, G=6)': [({}, cal(6.0))],
 'C01 calendar, refit G': [({'G': G}, cal(G)) for G in (5.0, 5.5, 6.5, 7.0)],
 'C02 nonlinear calendar': [({'G': G, 'k': k}, nonlin(G, k)) for k in (0.8, 1.2) for G in (5.0, 6.0, 7.0)],
 'C03 calendar + grace': [({'G': G, 'N': N}, grace(G, N)) for G, N in ((7.0, 14), (8.0, 28), (8.0, 42))],
 'C04 opportunity only': [({'T': T}, opp_only(T)) for T in (15.0, 20.0, 25.0)],
 'C05 calendar + national opps': [({'G': G, 'T': T}, cal_opp(G, T, 'any')) for G in (4.0, 5.0) for T in (5.0, 10.0, 15.0)],
 'C06 calendar + natural-age opps': [({'G': G, 'T': T}, cal_opp(G, T, 'ag')) for G in (4.0, 5.0) for T in (5.0, 10.0, 15.0)],
 'C07 calendar + age/gender/play-up opps': [({'G': G, 'T': T}, cal_opp(G, T, 'el')) for G in (4.0, 5.0) for T in (5.0, 10.0, 15.0)],
 'C08 calendar + geo-weighted opps': [({'G': 5.0, 'T': T, 'lam': lam}, cal_geo(5.0, T, lam)) for T in (5.0, 10.0) for lam in (0.0, 0.5)],
 'C09 calendar + expected entries': [({'G': G, 'T': T}, cal_opp(G, T, 'emat')) for G in (4.0, 5.0) for T in (10.0, 20.0, 30.0)],
 'C10 EMA only (diagnostic)': [({'T': T}, ema_only(T)) for T in (8.0, 12.0, 16.0)],
 'C11 calendar + expected-activity deficit': [({'G': G, 'T': T}, cal_opp(G, T, 'ema')) for G in (4.0, 5.0, 5.5) for T in (4.0, 7.0, 10.0)],
 'C12 calendar + standardized deficit': [({'G': G, 'T': T}, cal_z(G, T)) for G in (4.0, 5.0, 5.5) for T in (8.0, 15.0, 22.0)],
 'C13 calendar + opps + EMA': [({'G': 5.0, 'T1': a, 'T2': b}, cal_opp_ema(5.0, a, b)) for a in (5.0, 10.0) for b in (4.0, 7.0)],
 'C14 opportunity-density multiplier': [({'G': G, 'rho': r}, mult(G, r, 'el')) for r in (0.25, 0.5) for G in (5.5, 6.0, 6.5)],
 'C15 EMA-density multiplier': [({'G': G, 'rho': r}, mult(G, r, 'ema')) for r in (0.25, 0.5) for G in (5.5, 6.0, 6.5)],
 'C16 seasonal (Dec-Jan own rate)': [({'G': G, 'Gs': Gs}, seasonal(G, Gs)) for G in (6.0, 6.5) for Gs in (3.0, 4.5, 8.0)],
 'C17 age-dependent rate': [({'G': G, 'eta': e}, agedep(G, e)) for e in (-0.3, 0.3, 0.6) for G in (5.5, 6.5)],
}
if __name__ == '__main__':
    RES = {}
    for fam, cands in FAM.items():
        best = None
        for params, gf in cands:
            r = evaluate(gf); r['params'] = params
            print(f'  {fam:42s} {json.dumps(params):34s} a {r["a"]:.3f} fit {r["fit"]:.5f} val {r["val"]:.5f} | ret3 fit {r["ret3_fit"]:.5f} val {r["ret3_val"]:.5f}', flush=True)
            if best is None or r['fit'] < best['fit']: best = r
        RES[fam] = best
        print(f'* {fam:42s} {json.dumps(best["params"]):34s} val {best["val"]:.5f} holdout {best["holdout"]:.5f} ret3 val {best["ret3_val"]:.5f} holdout {best["ret3_holdout"]:.5f}', flush=True)
    json.dump(RES, open(B + 'act/cm.json', 'w'), indent=1)
