"""Phase 6. Finalists vs C00: player-clustered bootstrap of the NLL change (validation, holdout,
return-to-competition k=1/3/5/10), walk-forward (six 183-day windows; scale a and opponent
term c refit on data ending one horizon before each window), segments (holdout+validation)."""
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
from cm import R, O, OBSF, ROWF, RET, RSP, SP, L, nll_rows, fitac
RES = json.load(open(B + 'act/cm.json'))
import os
EXTRA = json.load(open(B + 'act/cm_extra.json'))
EXTRA['C22 calendar + category-change jump'] = json.load(open(B + 'act/cm_season.json'))['C22 calendar + category-change jump']
from datetime import date
def _mark(f, by, t0, t1):
    n0 = cm.br.natural_category(by, date.fromordinal(t0).year) if by else None
    n1 = cm.br.natural_category(by, date.fromordinal(t1).year) if by else None
    f['catchg'] = int(bool(n0 and n1 and n0 != n1))
_last = {}
for _i, _x in enumerate(R):
    if ROWF[_i]: _mark(ROWF[_i], _x['by'], _last[_x['pid']], _x['day'])
    _last[_x['pid']] = _x['day']
for _o, _f in zip(O, OBSF): _x = R[_o['gi']]; _mark(_f, _x['by'], _x['day'], _o['D'])
CTOR = {'C00': lambda p: cm.cal(6.0), 'C01': lambda p: cm.cal(p['G']), 'C02': lambda p: cm.nonlin(p['G'], p['k']),
        'C03': lambda p: cm.grace(p['G'], p['N']), 'C04': lambda p: cm.opp_only(p['T']),
        'C05': lambda p: cm.cal_opp(p['G'], p['T'], 'any'), 'C06': lambda p: cm.cal_opp(p['G'], p['T'], 'ag'),
        'C07': lambda p: cm.cal_opp(p['G'], p['T'], 'el'), 'C08': lambda p: cm.cal_geo(p['G'], p['T'], p['lam']),
        'C09': lambda p: cm.cal_opp(p['G'], p['T'], 'emat'), 'C10': lambda p: cm.ema_only(p['T']),
        'C11': lambda p: cm.cal_opp(p['G'], p['T'], 'ema'), 'C12': lambda p: cm.cal_z(p['G'], p['T']),
        'C13': lambda p: cm.cal_opp_ema(p['G'], p['T1'], p['T2']), 'C14': lambda p: cm.mult(p['G'], p['rho'], 'el'),
        'C15': lambda p: cm.mult(p['G'], p['rho'], 'ema'), 'C16': lambda p: cm.seasonal(p['G'], p['Gs']),
        'C17': lambda p: cm.agedep(p['G'], p['eta']), 'C20': lambda p: cm.mult(p['G'], p['rho'], 'el'),
        'C21': lambda p: cm.mult(p['G'], p['rho'], 'ema'),
        'C22': lambda p: (lambda f: 36.0 * f['dt'] + p['J'] ** 2 * f['catchg'])}
def per_obs(rows, idx, s2, a2, c):
    out = {}
    for j in idx:
        o = rows[j]; v = o['V'] + a2 * s2[j] * o['J'] ** 2 + c * o['Krd']
        out[j] = 0.5 * (math.log(v) + o['S'] ** 2 / v)
    return out
def boot(rows, idx, la, lb, nb=300):
    by = defaultdict(list)
    for j in idx: by[rows[j]['pid']].append(lb[j] - la[j])
    if not by: return (float('nan'), float('nan'))
    keys = list(by); tot = [sum(v) for v in (by[k] for k in keys)]; cnt = [len(by[k]) for k in keys]
    d = sum(tot) / sum(cnt); random.seed(3); bs = []
    for _ in range(nb):
        s = n = 0
        for _ in keys:
            r = random.randrange(len(keys)); s += tot[r]; n += cnt[r]
        bs.append(s / n)
    m = sum(bs) / nb; se = math.sqrt(sum((x - m) ** 2 for x in bs) / (nb - 1))
    return d, se
def run(models):
    base = None; report = {}
    W = [(L - 183 * (k + 1), L - 183 * k) for k in range(5, -1, -1)]
    segs = {
      'ag<=9': lambda o, f: (R[o['gi']]['ag'] or 12) <= 9, 'ag10': lambda o, f: R[o['gi']]['ag'] == 10,
      'ag12': lambda o, f: R[o['gi']]['ag'] == 12, 'ag14': lambda o, f: R[o['gi']]['ag'] == 14,
      'Erkek': lambda o, f: o['g'] == 'Erkek', 'Kadın': lambda o, f: o['g'] == 'Kadın',
      'new (<15 matches)': lambda o, f: o['ncar'] < 15, 'established (>=50)': lambda o, f: o['ncar'] >= 50,
      'low Elo (<1500)': lambda o, f: o['rating'] < 1500, 'high Elo (>=1900)': lambda o, f: o['rating'] >= 1900,
      'active (m365>=30)': lambda o, f: o['m365'] >= 30, 'infrequent (m365<10)': lambda o, f: o['m365'] < 10,
      'long idle (>180 d)': lambda o, f: f['dt'] > 180, 'local (1 city/yr)': lambda o, f: f['ncity'] <= 1,
      'broad (>=4 cities/yr)': lambda o, f: f['ncity'] >= 4, 'plays up': lambda o, f: f['up'] >= 1,
      'age-category transition': lambda o, f: f['trans'] == 1, 'calendar unavailable': lambda o, f: not f['avail']}
    for name, gf in models:
        r = cm.evaluate(gf, ret_ks=(1, 3, 5, 10), keep=True)
        s2, a2, c = r['_snap']
        L_ = {s: per_obs(O, SP[s], s2, a2, c) for s in ('val', 'holdout')}
        LR = {k: {s: per_obs(RET[k], RSP[k][s], r[f'_ret{k}'][0], r[f'_ret{k}'][1], r[f'_ret{k}'][2]) for s in ('val', 'holdout')} for k in (1, 3, 5, 10)}
        wf = []
        for lo, hi in W:
            tr = [j for j, o in enumerate(O) if o['D'] <= lo - 183]; te = [j for j, o in enumerate(O) if lo < o['D'] <= hi]
            ta2, tc = fitac(O, tr[::2], s2, 14)
            wf.append(per_obs(O, te, s2, ta2, tc))
        sg = {}
        for sn, fn in segs.items():
            idx = [j for s in ('val', 'holdout') for j in SP[s] if fn(O[j], OBSF[j])]
            sg[sn] = per_obs(O, idx, s2, a2, c)
        cur = dict(L=L_, LR=LR, wf=wf, sg=sg)
        rep = {k: r[k] for k in r if not k.startswith('_')}
        if base is None:
            base = cur; rep['note'] = 'reference'
        else:
            for s in ('val', 'holdout'): rep[f'd_{s}'] = boot(O, SP[s], base['L'][s], L_[s])
            for k in (1, 3, 5, 10):
                for s in ('val', 'holdout'): rep[f'd_ret{k}_{s}'] = boot(RET[k], RSP[k][s], base['LR'][k][s], LR[k][s])
            rep['d_wf'] = [boot(O, list(wb), wb, wc) for wb, wc in zip(base['wf'], wf)]
            rep['d_seg'] = {sn: (len(sg[sn]),) + boot(O, list(base['sg'][sn]), base['sg'][sn], sg[sn]) for sn in segs}
        report[name] = rep
        print(f'\n### {name}  a {r["a"]:.3f}  val {r["val"]:.5f}  holdout {r["holdout"]:.5f}', flush=True)
        if base is not cur:
            f = lambda t: f'{t[0]:+.5f}±{t[1]:.5f}'
            print('  snapshot  val', f(rep['d_val']), ' holdout', f(rep['d_holdout']))
            for k in (1, 3, 5, 10): print(f'  return k={k:2d} val', f(rep[f'd_ret{k}_val']), ' holdout', f(rep[f'd_ret{k}_holdout']))
            print('  walk-forward', ' '.join(f'{d:+.4f}' for d, _ in rep['d_wf']), f'  better in {sum(d < 0 for d, _ in rep["d_wf"])}/6')
            print('  segments (val+holdout):', '; '.join(f'{sn} n{t[0]} {t[1]:+.4f}±{t[2]:.4f}' for sn, t in rep['d_seg'].items()))
    return report
if __name__ == '__main__':
    pick = ['C00', 'C01', 'C02', 'C03', 'C07', 'C11', 'C14', 'C16', 'C17', 'C21', 'C22']
    models = []
    for fam, r in list(RES.items()) + list(EXTRA.items()):
        if fam[:3] in pick: models.append((fam + ' ' + json.dumps(r['params']), CTOR[fam[:3]](r['params'])))
    rep = run(models)
    json.dump(rep, open(B + 'act/final.json', 'w'), indent=1)
