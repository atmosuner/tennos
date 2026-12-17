"""Phase 3 features. For every replay row (gap from the player's previous match to this match)
and every snapshot observation (gap from the last match to snapshot day D), compute as-of
features using only information dated <= the gap start t0 (player history) and the realized
calendar inside the gap (known by the gap end). Also builds the participation dataset.
Weeks counted strictly between week(t0) and week(t1) (the weeks of the bracketing matches are
excluded, so the tournament the player is playing is never a 'missed' opportunity)."""
import os as _os, sys as _sys
HERE = _os.path.dirname(_os.path.abspath(__file__))
WORK = _os.environ.get('ECI_WORK') or _sys.exit('set ECI_WORK to a scratch folder (see README.md)')
WORK = WORK.rstrip('/') + '/'; _os.makedirs(WORK + 'act/out', exist_ok=True)
_sys.path.insert(0, HERE); _sys.path.insert(0, _os.path.join(HERE, '..', '..'))
import pickle, sys, bisect, math
from collections import defaultdict
from datetime import date
import build_ratings as br
B = WORK
sys.path.insert(0, B); from lib import R, O, L
C = pickle.load(open(B + 'act/cal.pkl', 'rb')); EV = C['ev']
wk = lambda d: (d - 1) // 7
TCL = {'hs': 0, 'k1': 1, 'k2': 1, 'super': 2}
WEV = defaultdict(lambda: defaultdict(list))        # g -> week -> [(ag, city, tiercls)]
ANYW = set()
for k, e in EV.items():
    WEV[e['g']][e['wk']].append((e['ag'], e['city'], TCL[e['tier']])); ANYW.add(e['wk'])
# player entry history: sorted (day, wk, ag, city)
PH = defaultdict(list)
for k, ents in C['ent'].items():
    e = EV[k]
    for p in ents: PH[p].append((e['s'], e['wk'], e['ag'], e['city'], e['rated'].get(p, 0)))
for p in PH: PH[p].sort()
PHD = {p: [x[0] for x in v] for p, v in PH.items()}
GEN = {}; BY = {}
for r in R:
    if r['g'] in ('Erkek', 'Kadın'): GEN[r['pid']] = r['g']
    if r['by']: BY[r['pid']] = r['by']
cache = {}
def asof(p, t0):
    """history in (t0-365, t0]: eligible-ag set, visited cities, entered weeks k, eligible weeks n."""
    key = (p, wk(t0))
    if key in cache: return cache[key]
    g = GEN.get(p); h = PH.get(p, []); d = PHD.get(p, [])
    i0 = bisect.bisect_right(d, t0 - 365); i1 = bisect.bisect_right(d, t0)
    rec = h[i0:i1]
    by = BY.get(p); nat = br.natural_category(by, date.fromordinal(t0).year) if by else None
    elig = {x[2] for x in rec}
    if nat: elig.add(nat)
    cities = {x[3] for x in rec}
    kw = {x[1] for x in rec}; w1 = wk(t0)
    n = 0
    if g:
        W = WEV[g]
        for w in range(w1 - 51, w1 + 1):
            if any(ag in elig for ag, _, _ in W.get(w, ())): n += 1
    nat_old = br.natural_category(by, date.fromordinal(t0 - 120).year) if by else None
    res = dict(g=g, nat=nat, elig=elig, cities=cities, ncity=len(cities), up=len(elig - {nat}) if nat else 0,
               trans=int(bool(nat and nat_old and nat != nat_old)), k=len(kw), n=n, m365=sum(x[4] for x in rec), avail=bool(g and elig))
    cache[key] = res; return res
def gapf(p, t0, t1, A):
    """opportunity features for weeks strictly between week(t0) and week(t1)."""
    w0, w1 = wk(t0), wk(t1)
    f = dict(dt=t1 - t0, any=0, ag=0, el=0, known=0, other=0, cells=[0] * 6, seas=0)
    # seasonal days: gap days falling 1 Dec .. 31 Jan
    for y in range(date.fromordinal(t0).year - 1, date.fromordinal(t1).year + 1):
        a = max(t0, date(y, 12, 1).toordinal()); b = min(t1, date(y + 1, 2, 1).toordinal())
        if b > a: f['seas'] += b - a
    if not A['avail']: return f
    W = WEV[A['g']]
    for w in range(w0 + 1, min(w1, w0 + 105)):
        f['any'] += w in ANYW
        evs = [x for x in W.get(w, ()) if x[0] in A['elig']]
        if not evs: continue
        f['el'] += 1
        if A['nat'] and any(x[0] == A['nat'] for x in evs): f['ag'] += 1
        loc = any(x[1] in A['cities'] for x in evs)
        if loc: f['known'] += 1
        else: f['other'] += 1
        tc = max(x[2] for x in evs)
        f['cells'][loc * 3 + tc] += 1
    return f
# ---- per replay row ----
last = {}; ROWF = [None] * len(R)
for i, x in enumerate(R):
    p = x['pid']
    if p in last:
        t0 = last[p]; A = asof(p, t0)
        f = gapf(p, t0, x['day'], A); f.update(k=A['k'], n=A['n'], m365=A['m365'], avail=A['avail'], nat=A['nat'], ncity=A['ncity'], up=A['up'], trans=A['trans'])
        ROWF[i] = f
    last[p] = x['day']
print('rows done', flush=True)
OBSF = []
for o in O:
    x = R[o['gi']]; A = asof(x['pid'], x['day'])
    f = gapf(x['pid'], x['day'], o['D'], A); f.update(k=A['k'], n=A['n'], m365=A['m365'], avail=A['avail'], nat=A['nat'], ncity=A['ncity'], up=A['up'], trans=A['trans'])
    OBSF.append(f)
print('obs done', flush=True)
# ---- participation dataset: snapshot D (every 30 d), players who entered >=1 event in past 365 d,
#      eligible weeks in [wk(D), wk(D)+4) -> entered? ; plus rated matches in next 30/90 days
PART = []; CNT = []
snaps = sorted({o['D'] for o in O})
ents = {p: set(x[1] for x in v) for p, v in PH.items()}
RM = defaultdict(list)
for x in R:
    RM[x['pid']].append(x['day'])
for D in snaps:
    for p, d in PHD.items():
        i0 = bisect.bisect_right(d, D - 366); i1 = bisect.bisect_left(d, D)
        if i1 <= i0: continue
        A = asof(p, D - 1)
        if not A['avail']: continue
        W = WEV[A['g']]; w0 = wk(D)
        c30 = [0] * 6; c90 = [0] * 6
        for w in range(w0, w0 + 13):
            evs = [x for x in W.get(w, ()) if x[0] in A['elig']]
            if not evs: continue
            loc = any(x[1] in A['cities'] for x in evs); tc = max(x[2] for x in evs)
            if w < w0 + 4: PART.append((D, p, A['k'], A['n'], int(loc), tc, int(w in ents[p])))
            c90[loc * 3 + tc] += 1
            if w < w0 + 4: c30[loc * 3 + tc] += 1
        md = RM.get(p, [])
        a30 = bisect.bisect_left(md, D + 30) - bisect.bisect_left(md, D)
        a90 = bisect.bisect_left(md, D + 91) - bisect.bisect_left(md, D)
        CNT.append((D, p, A['k'], A['n'], A['m365'], A['nat'] or 12, a30, a90, c30, c90))
print('participation rows', len(PART), 'count rows', len(CNT))
pickle.dump(dict(ROWF=ROWF, OBSF=OBSF, PART=PART, CNT=CNT), open(B + 'act/feat.pkl', 'wb'))
