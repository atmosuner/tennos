"""Phase 2. Realized tournament-opportunity calendar (proxy) from the local DB.
Event = (tournament, age_group, gender) that actually had >=1 match row (any result type).
Week index = Monday-aligned ordinal // 7. Output act/cal.pkl + availability tables."""
import os as _os, sys as _sys
HERE = _os.path.dirname(_os.path.abspath(__file__))
WORK = _os.environ.get('ECI_WORK') or _sys.exit('set ECI_WORK to a scratch folder (see README.md)')
WORK = WORK.rstrip('/') + '/'; _os.makedirs(WORK + 'act/out', exist_ok=True)
_sys.path.insert(0, HERE); _sys.path.insert(0, _os.path.join(HERE, '..', '..'))
import sqlite3, sys, pickle, math
from collections import defaultdict, Counter
from datetime import date
import build_ratings as br
B = WORK
c = sqlite3.connect(_sys.argv[1] if len(_sys.argv) > 1 and _sys.argv[1].endswith('.db') else _sys.exit('usage: cal.py DB'))
KL = ('Haftasonu-A', 'Haftasonu-B', 'Haftasonu-2X4', 'Kategori 1', 'Kategori 2', 'Türkiye Şampiyonası',
      'MTB', 'Super kategori', 'Milli Takım Belirleme')
wk = lambda d: (d - 1) // 7        # ordinal 1 = Monday 0001-01-01 -> Monday-aligned weeks
ev = {}
part = defaultdict(set)            # pid -> set of (week) entered (any match row incl. walkover)
partev = defaultdict(set)          # pid -> set of event keys entered
for tid, md, ag, g, cat, city, w, l, rt in c.execute("""SELECT m.tournament_id, m.match_date, m.age_group, m.gender,
        t.category, t.city, m.winner_id, m.loser_id, m.result_type FROM matches m JOIN tournaments t USING(tournament_id)
        WHERE m.is_double = 0 OR m.is_double IS NULL"""):
    if cat not in KL or not ag or g not in ('Erkek', 'Kadın'): continue
    d = br.day_ordinal(md)
    if d is None: continue
    k = (tid, ag, g)
    e = ev.setdefault(k, dict(tid=tid, ag=ag, g=g, cat=cat, tier=br.tier_of(cat), city=city or None, s=d, e=d, rated=Counter(), ent=set()))
    e['s'] = min(e['s'], d); e['e'] = max(e['e'], d)
    for p in (w, l):
        if p:
            e['ent'].add(p)
            if rt in ('completed', 'retirement'): e['rated'][p] += 1
for k, e in ev.items():
    e['wk'] = wk(e['s']); e['n_ent'] = len(e['ent'])
    for p in e['ent']: part[p].add(e['wk']); partev[p].add(k)
# per (gender, ag): sorted weeks with >=1 event
byk = defaultdict(lambda: defaultdict(list))
for k, e in ev.items(): byk[(e['g'], e['ag'])][e['wk']].append(k)
pickle.dump(dict(ev={k: {x: v for x, v in e.items() if x != 'ent'} for k, e in ev.items()},
                 ent={k: e['ent'] for k, e in ev.items()}, part=dict(part), partev=dict(partev),
                 byk={a: dict(b) for a, b in byk.items()}), open(B + 'act/cal.pkl', 'wb'))
# ---- availability analysis ----
print('events', len(ev), 'tournaments', len({e['tid'] for e in ev.values()}))
yrs = sorted({date.fromordinal(e['s']).year for e in ev.values()})
print('\nA. event-weeks per year (12 yaş Erkek / 12 Kadın / 10 E / 14 E) and total distinct weeks with any klasman event')
for y in yrs:
    row = []
    for key in (('Erkek', 12), ('Kadın', 12), ('Erkek', 10), ('Erkek', 14), ('Erkek', 9), ('Erkek', 8)):
        row.append(sum(1 for w in byk[key] if date.fromordinal(w * 7 + 1).year == y))
    allw = {e['wk'] for e in ev.values() if date.fromordinal(e['s']).year == y}
    print(y, row, 'any', len(allw))
print('\nB. share of weeks with >=1 12-yaş Erkek klasman event, by month (2019-2026)')
mon = Counter(); tot = Counter()
for y in range(2019, 2027):
    for w in range(wk(date(y, 1, 1).toordinal()), wk(date(y, 12, 31).toordinal()) + 1):
        m = date.fromordinal(w * 7 + 4).month; tot[m] += 1; mon[m] += w in byk[('Erkek', 12)]
print(' '.join(f'{m}:{mon[m]/tot[m]:.0%}' for m in range(1, 13)))
print('\nC. longest gaps (days) between consecutive 12-yaş Erkek event starts, per season')
ws = sorted(byk[('Erkek', 12)])
gaps = sorted(((b - a) * 7, date.fromordinal(a * 7 + 1)) for a, b in zip(ws, ws[1:]))[::-1][:10]
for gd, d0 in gaps: print(f'  {gd} d from {d0}')
print('\nD. events by city (top 10) and share with city missing')
cc = Counter(e['city'] for e in ev.values()); print(cc.most_common(10), 'missing', cc[None])
print('\nE. tier mix', Counter(e['tier'] for e in ev.values()))
print('\nF. rated matches per entrant by tier x ag (population means, all years)')
mpt = defaultdict(lambda: [0, 0])
for e in ev.values():
    for p in e['ent']: mpt[(e['tier'], e['ag'])][0] += e['rated'][p]; mpt[(e['tier'], e['ag'])][1] += 1
for k in sorted(mpt): print(' ', k, round(mpt[k][0] / mpt[k][1], 2), mpt[k][1])
print('\nG. overlapping events: weeks with >1 eligible event for 12 Erkek:', sum(len(v) > 1 for v in byk[('Erkek', 12)].values()), 'of', len(byk[('Erkek', 12)]))
