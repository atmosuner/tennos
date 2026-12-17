"""Phase 3. Expected Match Activity: participation probability per eligible week, and expected
rated matches in the next 30/90 days. Fit on D <= L-732, select on validation, report holdout."""
import os as _os, sys as _sys
HERE = _os.path.dirname(_os.path.abspath(__file__))
WORK = _os.environ.get('ECI_WORK') or _sys.exit('set ECI_WORK to a scratch folder (see README.md)')
WORK = WORK.rstrip('/') + '/'; _os.makedirs(WORK + 'act/out', exist_ok=True)
_sys.path.insert(0, HERE); _sys.path.insert(0, _os.path.join(HERE, '..', '..'))
import pickle, math, random, json, sys
from collections import defaultdict
from datetime import date
B = WORK
F = pickle.load(open(B + 'act/feat.pkl', 'rb')); C = pickle.load(open(B + 'act/cal.pkl', 'rb'))
L = max(x[0] for x in F['CNT']) + 30
def sp(D): return 'holdout' if D > L - 183 else 'val' if L - 549 < D <= L - 366 else 'fit' if D <= L - 732 else None
PART = defaultdict(list)
for t in F['PART']:
    s = sp(t[0])
    if s: PART[s].append(t)
print({k: len(v) for k, v in PART.items()})
lg = lambda p: math.log(p / (1 - p))
def ll(rows, pf):
    t = b = 0.0
    for r in rows:
        p = min(1 - 1e-6, max(1e-6, pf(r))); y = r[6]
        t -= math.log(p if y else 1 - p); b += (p - y) ** 2
    return t / len(rows), b / len(rows)
fit = PART['fit']
p0 = sum(r[6] for r in fit) / len(fit)
def eb(a): return lambda r: (r[2] + a * p0) / (r[3] + a) if r[3] + a > 0 else p0
# fit a on the fit split
best = min((ll(fit[::5], eb(a))[0], a) for a in (0.5, 1, 2, 3, 5, 8, 12))
A = best[1]
def solve(M, v):
    n = len(v); M = [row[:] + [v[i]] for i, row in enumerate(M)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(M[r][c])); M[c], M[piv] = M[piv], M[c]
        for r in range(n):
            if r != c:
                f = M[r][c] / M[c][c]
                for k in range(c, n + 1): M[r][k] -= f * M[c][k]
    return [M[i][n] / M[i][i] for i in range(n)]
def X(r, winter):
    pe = min(0.98, max(0.02, eb(A)(r)))
    x = [1.0, lg(pe), float(r[4]), float(r[5] == 1), float(r[5] == 2), math.log1p(r[3])]
    if winter: x.append(float(date.fromordinal(r[0]).month in (12, 1)))
    return x
def logit_fit(rows, winter, ridge=1.0):
    random.seed(7); S = random.sample(rows, min(300000, len(rows)))
    Xs = [X(r, winter) for r in S]; ys = [r[6] for r in S]; k = len(Xs[0]); b = [0.0] * k
    for _ in range(12):
        Hm = [[ridge * (i == j) for j in range(k)] for i in range(k)]; g = [-ridge * bi for bi in b]
        for x, y in zip(Xs, ys):
            z = sum(bi * xi for bi, xi in zip(b, x)); p = 1 / (1 + math.exp(-z)); w = p * (1 - p)
            for i in range(k):
                g[i] += (y - p) * x[i]; xi = w * x[i]
                for j in range(i, k): Hm[i][j] += xi * x[j]
        for i in range(k):
            for j in range(i): Hm[i][j] = Hm[j][i]
        step = solve(Hm, g); b = [bi + si for bi, si in zip(b, step)]
        if max(abs(s) for s in step) < 1e-6: break
    return b
b3 = logit_fit(fit, False); b4 = logit_fit(fit, True)
def lr(b, winter): return lambda r: 1 / (1 + math.exp(-sum(bi * xi for bi, xi in zip(b, X(r, winter)))))
MODELS = [('P0 population rate', lambda r: p0), ('P1 raw player rate', lambda r: r[2] / r[3] if r[3] else p0),
          (f'P2 empirical-Bayes rate (a={A})', eb(A)), ('P3 logistic (rate, local, tier, n)', lr(b3, False)),
          ('P4 P3 + winter', lr(b4, True))]
out = {'participation': {}}
print('\nParticipation per eligible week: log-loss / Brier')
for name, f in MODELS:
    res = {s: ll(PART[s], f) for s in ('fit', 'val', 'holdout')}
    out['participation'][name] = res
    print(f'{name:40s}', '  '.join(f'{s} {res[s][0]:.4f}/{res[s][1]:.4f}' for s in res))
print('P3 coef [1, logit(EB rate), local, k-tier, super, log1p(n)]', [round(x, 3) for x in b3])
print('P4 coef (+winter)', [round(x, 3) for x in b4])
# calibration of P3 on holdout
print('\nP3 calibration (holdout, deciles): predicted vs observed')
z = sorted((lr(b3, False)(r), r[6]) for r in PART['holdout'])
print(' '.join(f'{sum(p for p,_ in z[i*len(z)//10:(i+1)*len(z)//10])/(len(z)//10):.2f}:{sum(y for _,y in z[i*len(z)//10:(i+1)*len(z)//10])/(len(z)//10):.2f}' for i in range(10)))
# matches per entrant, population, from fit-period events only
mp = defaultdict(lambda: [0, 0])
TCL = {'hs': 0, 'k1': 1, 'k2': 1, 'super': 2}
for k, e in C['ev'].items():
    if e['s'] > L - 732: continue
    for p in C['ent'][k]: c = mp[(TCL[e['tier']], e['ag'])]; c[0] += e['rated'].get(p, 0); c[1] += 1
MPT = {k: v[0] / v[1] for k, v in mp.items() if v[1] >= 30}
def mpt(tc, ag): return MPT.get((tc, ag), MPT.get((tc, 12), 3.0))
def pcell(b, k, n, loc, tc):
    return lr(b, False)((0, 0, k, n, loc, tc, 0))
def ema(b, k, n, nat, cells):
    e = v = 0.0
    for idx, cnt in enumerate(cells):
        if cnt:
            loc, tc = divmod(idx, 3); p = pcell(b, k, n, loc, tc); m = mpt(tc, nat)
            e += cnt * p * m; v += cnt * p * (1 - p) * m * m + cnt * p * m      # entry Bernoulli + Poisson-ish match count
    return e, v
CNT = defaultdict(list)
for t in F['CNT']:
    s = sp(t[0])
    if s: CNT[s].append(t)
fitc = CNT['fit']
mu30 = sum(t[6] for t in fitc) / len(fitc); mu90 = sum(t[7] for t in fitc) / len(fitc)
r30 = sum(t[6] for t in fitc) / max(1, sum(t[4] for t in fitc)) ; r90 = sum(t[7] for t in fitc) / max(1, sum(t[4] for t in fitc))
def pdev(y, m): m = max(m, 1e-3); return 2 * ((y * math.log(y / m) if y else 0) - (y - m))
def cmetrics(rows, pred):
    a = [(pred(t), t[6], t[7]) for t in rows]
    o = {}
    for w, j in (('30', 1), ('90', 2)):
        e = [(x[0][j - 1], x[j]) for x in a]
        o[w] = dict(MAE=sum(abs(p - y) for p, y in e) / len(e), RMSE=math.sqrt(sum((p - y) ** 2 for p, y in e) / len(e)),
                    PDEV=sum(pdev(y, p) for p, y in e) / len(e), bias=sum(p - y for p, y in e) / len(e))
    return o
CM = [('M0 population mean', lambda t: (mu30, mu90)),
      ('M1 last-365 rated matches, scaled', lambda t: (t[4] * r30, t[4] * r90)),
      ('M2 EMA (P3 x eligible weeks x matches/entry)', lambda t: (ema(b3, t[2], t[3], t[5], t[8])[0], ema(b3, t[2], t[3], t[5], t[9])[0]))]
out['counts'] = {}
print('\nExpected rated matches next 30 / 90 days (MAE, RMSE, Poisson deviance, bias)')
for name, f in CM:
    res = {s: cmetrics(CNT[s], f) for s in ('val', 'holdout')}
    out['counts'][name] = res
    for s in res:
        print(f'{name:46s} {s:8s}', '  '.join(f"{w}d MAE {res[s][w]['MAE']:.3f} RMSE {res[s][w]['RMSE']:.3f} dev {res[s][w]['PDEV']:.3f} bias {res[s][w]['bias']:+.3f}" for w in ('30', '90')))
# interval coverage: share of holdout 90-day actuals inside mean +- 1.645 sd (EMA variance)
cov = sum(1 for t in CNT['holdout'] for e, v in [ema(b3, t[2], t[3], t[5], t[9])] if abs(t[7] - e) <= 1.645 * math.sqrt(v + 1e-9)) / len(CNT['holdout'])
print('M2 90-day nominal-90% interval coverage (holdout):', round(cov, 3))
# cold start: holdout players with n365 eligible weeks < 8 vs >= 8
for lab, cond in (('k<=2 (little history)', lambda t: t[2] <= 2), ('k>=10 (established)', lambda t: t[2] >= 10)):
    rows = [t for t in CNT['holdout'] if cond(t)]
    m = cmetrics(rows, CM[2][1]); m1 = cmetrics(rows, CM[1][1])
    print(f'cold-start {lab:24s} n {len(rows)}  EMA 90d MAE {m["90"]["MAE"]:.3f} bias {m["90"]["bias"]:+.3f} | M1 MAE {m1["90"]["MAE"]:.3f} bias {m1["90"]["bias"]:+.3f}')
json.dump(dict(p0=p0, a=A, b3=b3, b4=b4, MPT={f'{k[0]}|{k[1]}': v for k, v in MPT.items()}, metrics=out), open(B + 'act/ema.json', 'w'), indent=1)
