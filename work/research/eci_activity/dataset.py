"""Snapshot dataset for confidence research. Snapshot at day D (start of day): features use
matches with day < D only; targets use the player's completed matches in [D, D+H) with the
rating FROZEN at D (snapshot rating + the production age drift, no match updates).
Per observation target stats (binary result y, frozen expectation E):
  S = sum(y-E), V = sum E(1-E), J = sum Q*E(1-E), K = sum (Q*E(1-E))^2, n, LL (frozen), LLroll."""
import os as _os, sys as _sys
HERE = _os.path.dirname(_os.path.abspath(__file__))
WORK = _os.environ.get('ECI_WORK') or _sys.exit('set ECI_WORK to a scratch folder (see README.md)')
WORK = WORK.rstrip('/') + '/'; _os.makedirs(WORK + 'act/out', exist_ok=True)
_sys.path.insert(0, HERE); _sys.path.insert(0, _os.path.join(HERE, '..', '..'))
import pickle, math, sys, bisect
from collections import defaultdict, Counter
import build_ratings as br
from datetime import date
STEP = int(sys.argv[1]) if len(sys.argv) > 1 else 30
H = 183
NMAX = 10
R = pickle.load(open(WORK + 'replay.pkl', 'rb'))
R = [r for r in R if r['day']]
gidx = defaultdict(list)
for i, r in enumerate(R): gidx[r['pid']].append(i)
L = max(r['day'] for r in R)
P = defaultdict(list)
for r in R: P[r['pid']].append(r)
Q = math.log(10) / br.SCALE
def E(a, b): return 1 / (1 + 10 ** ((b - a) / br.SCALE))
start = date(2018, 1, 1).toordinal()
snaps = list(range(start, L + 1, STEP))
obs = []
for pid, rs in P.items():
    days = [x['day'] for x in rs]
    for D in snaps:
        k0 = bisect.bisect_left(days, D)      # past = rs[:k0]
        if k0 == 0: continue
        k1 = bisect.bisect_left(days, D + H)
        fut = rs[k0:k1]
        if not any(not x['ret'] for x in fut): continue
        past = rs[:k0]; last = past[-1]
        idle = D - last['day']
        rd_now = min(100.0, math.sqrt(last['rda'] ** 2 + br.RD_GROWTH ** 2 * idle))
        # targets
        S = V = J = K = LL = LLr = 0.0; n = 0; cum = 0.0; Sr = 0.0; Krd = 0.0
        for x in fut:
            if not x['ret'] and n < NMAX:
                rf = x['rb'] - cum
                e = E(rf, x['ro']); y = x['won']
                S += y - e; v = e * (1 - e); V += v; J += Q * v; K += (Q * v) ** 2; Krd += (Q * v * x['rdo']) ** 2; n += 1
                LL -= math.log(e if y else 1 - e)
                LLr -= math.log(x['e'] if y else 1 - x['e']); Sr += y - x['e']
            cum += x['ra'] - x['rb']
        # features (past only)
        ages = [D - x['day'] for x in past]
        f = {}
        f['rd'] = rd_now; f['idle'] = idle; f['ncar'] = len(past)
        f['n_c'] = sum(1 for x in past if not x['ret'])
        for w in (30, 90, 180, 365): f[f'm{w}'] = sum(1 for a in ages if a <= w)
        for h in (60, 90, 120, 180, 270, 365):
            ws = [2 ** (-a / h) for a in ages]
            sw = sum(ws); f[f'ev{h}'] = sw; f[f'ess{h}'] = sw * sw / sum(w * w for w in ws)
        oc = Counter(x['opp'] for x in past)
        f['uopp'] = len(oc); hhi = sum((c / len(past)) ** 2 for c in oc.values()); f['effopp'] = 1 / hhi
        rec = [x for x, a in zip(past, ages) if a <= 365]
        if rec:
            oc = Counter(x['opp'] for x in rec); f['uopp365'] = len(oc)
            f['effopp365'] = 1 / sum((c / len(rec)) ** 2 for c in oc.values())
        else: f['uopp365'] = 0; f['effopp365'] = 0
        last10 = past[-10:]
        f['opprd10'] = sum(x['rdo'] for x in last10) / len(last10)
        f['info10'] = sum(br.g_rd(x['rdo']) ** 2 * x['e'] * (1 - x['e']) for x in last10)
        res = [(x['won'] - x['e']) / math.sqrt(max(x['e'] * (1 - x['e']), 0.01)) for x in last10 if not x['ret']]
        f['zmean10'] = sum(res) / len(res) if res else 0.0
        f['zvar10'] = (sum(z * z for z in res) / len(res)) if res else 1.0
        upd = [x['ra'] - x['rb'] for x in last10]
        f['updsd10'] = math.sqrt(sum(u * u for u in upd) / len(upd))
        f['ret_share'] = sum(x['ret'] for x in past) / len(past)
        f['tenure'] = D - past[0]['day']
        by = last['by']; f['age'] = (D - date(by, 7, 1).toordinal()) / 365.25 if by else None
        f['ag'] = last['ag']; f['g'] = last['g']
        f['rating'] = last['ra']
        obs.append(dict(pid=pid, D=D, gi=gidx[pid][k0 - 1], Krd=Krd, S=S, V=V, J=J, K=K, n=n, LL=LL, LLr=LLr, Sr=Sr, **f))
print('snapshots', len(snaps), 'obs', len(obs), 'last day', L)
pickle.dump(dict(obs=obs, L=L, H=H, STEP=STEP), open(WORK + f'ds{STEP}.pkl', 'wb'))
