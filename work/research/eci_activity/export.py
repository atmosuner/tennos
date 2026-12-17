"""Write research CSV/JSON outputs from the run results, plus anonymized example players."""
import os as _os, sys as _sys
HERE = _os.path.dirname(_os.path.abspath(__file__))
WORK = _os.environ.get('ECI_WORK') or _sys.exit('set ECI_WORK to a scratch folder (see README.md)')
WORK = WORK.rstrip('/') + '/'; _os.makedirs(WORK + 'act/out', exist_ok=True)
_sys.path.insert(0, HERE); _sys.path.insert(0, _os.path.join(HERE, '..', '..'))
import json, csv, sys, math, random, os
B = WORK
sys.argv = ['x']
O_ = B + 'act/out/'; os.makedirs(O_, exist_ok=True)
CM = json.load(open(B + 'act/cm.json')); CM.update(json.load(open(B + 'act/cm_extra.json'))); CM.update(json.load(open(B + 'act/cm_season.json')))
FI = json.load(open(B + 'act/final.json')); EM = json.load(open(B + 'act/ema.json')); CO = json.load(open(B + 'act/cohort.json'))
with open(O_ + 'activity_model_comparison.csv', 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['model', 'params', 'scale_a', 'fit', 'val', 'holdout', 'ret3_val', 'ret3_holdout'])
    for k, r in CM.items(): w.writerow([k, json.dumps(r['params']), round(r['a'], 4)] + [round(r[x], 5) for x in ('fit', 'val', 'holdout', 'ret3_val', 'ret3_holdout')])
with open(O_ + 'confidence_activity_ablation.csv', 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['model', 'target', 'split', 'delta_nll_vs_C00', 'se'])
    for k, r in FI.items():
        for t in [x for x in r if x.startswith('d_') and x not in ('d_wf', 'd_seg')]: w.writerow([k, t[2:].rsplit('_', 1)[0] if 'ret' in t else 'snapshot', t.rsplit('_', 1)[1], round(r[t][0], 6), round(r[t][1], 6)])
        for n, (d, s) in enumerate(r.get('d_wf', [])): w.writerow([k, 'snapshot', f'walkforward{n + 1}', round(d, 6), round(s, 6)])
with open(O_ + 'confidence_activity_segments.csv', 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['model', 'segment', 'n', 'delta_nll_vs_C00', 'se'])
    for k, r in FI.items():
        for sn, t in r.get('d_seg', {}).items(): w.writerow([k, sn, t[0], t[1], t[2]])
with open(O_ + 'expected_match_activity_metrics.csv', 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['kind', 'model', 'split', 'metric', 'value'])
    for m, r in EM['metrics']['participation'].items():
        for s, (lo, br_) in r.items(): w.writerow(['participation', m, s, 'logloss', lo]); w.writerow(['participation', m, s, 'brier', br_])
    for m, r in EM['metrics']['counts'].items():
        for s, ws in r.items():
            for win, ms in ws.items():
                for mk, v in ms.items(): w.writerow([f'count_{win}d', m, s, mk, v])
with open(O_ + 'return_from_inactivity_analysis.csv', 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['comparison', 'nA', 'nB', 'rhoA', 'rhoB', 'diff', 'ci_lo', 'ci_hi'])
    for k, r in CO.items():
        if isinstance(r, dict) and 'nA' in r: w.writerow([k, r['nA'], r['nB']] + [round(r[x], 4) for x in ('rhoA', 'rhoB', 'diff', 'lo', 'hi')])
json.dump(dict(selected='C00 eci-1 unchanged', eci1=dict(SH_START=200, SH_FLOOR=60, SH_CAP=250, SH_GROWTH=6.0),
               ema_participation=dict(p0=EM['p0'], a=EM['a'], coef=EM['b3']), matches_per_entry=EM['MPT'],
               best_params_by_family={k: r['params'] for k, r in CM.items()}), open(O_ + 'confidence_activity_parameters.json', 'w'), indent=1)
# anonymized examples at the last snapshot: eci-1 vs C14 / C16 (diagnostic), with gap features
import cm
from cm import O, OBSF, R
D = max(o['D'] for o in O)
cands = [(j, o, f) for j, (o, f) in enumerate(zip(O, OBSF)) if o['D'] == D]
def conf(after, gf, j, a):
    s = min(250.0, math.sqrt(after[O[j]['gi']] ** 2 + gf(OBSF[j])))
    a0 = CM['C00 eci-1 (calendar, G=6)']['a']; return 100 * math.log(200 / min(250, s * a / a0)) / math.log(200 / 60)
mods = [('eci-1', cm.cal(6.0), CM['C00 eci-1 (calendar, G=6)']['a']),
        ('C14', cm.mult(6.0, 0.25, 'el'), CM['C14 opportunity-density multiplier']['a']),
        ('C16', cm.seasonal(6.0, 8.0), CM['C16 seasonal (Dec-Jan own rate)']['a'])]
aft = {n: cm.replay(g)[0] for n, g, _ in mods}
random.seed(5); pick = []
for lo, hi in ((0, 14), (15, 45), (46, 90), (91, 180), (181, 365)):
    pool = [c for c in cands if lo <= c[2]['dt'] <= hi and c[1]['ncar'] >= 10]
    pick += random.sample(pool, 2)
with open(O_ + 'example_players_anonymized.csv', 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['player', 'days_since_last', 'eligible_weeks_in_gap', 'expected_matches_in_gap', 'actual', 'eci1', 'C14', 'C16', 'career_matches'])
    for n, (j, o, fe) in enumerate(pick):
        row = [f'P{n + 1:02d}', fe['dt'], fe['el'], round(fe['ema'], 1), 0] + [round(min(100, max(0, conf(aft[m], g, j, a))), 1) for m, g, a in mods] + [o['ncar']]
        w.writerow(row); print(row)
print('snapshot', D)
