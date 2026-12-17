"""Phase 17. Confidence trajectories for the spec scenarios under C00 and fitted candidates.
Scores are put on one scale: a candidate's shadow s is converted to the C00-equivalent
s' = s * a_model / a_C00 (same predicted rating error -> same score), then eci-1's transform.
Opportunities and expected matches accrue linearly over the scenario period and continue at
the same rate afterwards. Writes act/out/confidence_decay_comparison.csv and an SVG chart."""
import os as _os, sys as _sys
HERE = _os.path.dirname(_os.path.abspath(__file__))
WORK = _os.environ.get('ECI_WORK') or _sys.exit('set ECI_WORK to a scratch folder (see README.md)')
WORK = WORK.rstrip('/') + '/'; _os.makedirs(WORK + 'act/out', exist_ok=True)
_sys.path.insert(0, HERE); _sys.path.insert(0, _os.path.join(HERE, '..', '..'))
import sys, json, math, os
B = WORK
sys.argv = ['x']
import elo_confidence as ec
os.makedirs(B + 'act/out', exist_ok=True)
RES = json.load(open(B + 'act/cm.json')); RES.update(json.load(open(B + 'act/cm_extra.json')))
DENS = {'el': 0.063, 'ema': 0.0263, 'emat': 0.0086}
def s_from(score): return 200.0 * (200.0 / 60.0) ** (-score / 100.0)
SC = {'A tournament-free 60 d': (95, 60, 0, 0), 'B limited opps 60 d': (95, 60, 4, 3), 'C many missed 60 d': (95, 60, 12, 15),
      'D infrequent player 120 d': (75, 120, 15, 2), 'E active player 120 d': (95, 120, 15, 30), 'F calendar unknown 60 d': (95, 60, None, None)}
DAYS = (0, 7, 14, 30, 60, 90, 120, 180, 365)
def growth(fam, p, dt, el, em):
    avail = el is not None
    if not avail: el, em = DENS['el'] * dt, DENS['ema'] * dt
    G = p.get('G', 6.0)
    if fam == 'C00': return 36.0 * dt
    if fam == 'C01': return G * G * dt
    if fam == 'C02': return G * G * 30 * (dt / 30) ** p['k'] if dt else 0
    if fam == 'C03': return G * G * max(0, dt - p['N'])
    if fam in ('C07', 'C05', 'C06'): return G * G * dt + p['T'] ** 2 * el
    if fam == 'C11': return G * G * dt + p['T'] ** 2 * em
    if fam == 'C13': return G * G * dt + p['T1'] ** 2 * el + p['T2'] ** 2 * em
    if fam in ('C14', 'C20', 'C15', 'C21'):
        key = 'el' if fam in ('C14', 'C20') else 'ema'; d = DENS[key]; x = el if key == 'el' else em
        dens = x / dt if dt else d
        return G * G * dt * ((dens + 0.2 * d) / (1.2 * d)) ** p['rho'] if dt else 0
    if fam == 'C16': return G * G * dt     # scenario not tied to calendar months
    raise KeyError(fam)
a0 = RES['C00 eci-1 (calendar, G=6)']['a']
fams = [k for k in RES if k[:3] in ('C00', 'C03', 'C07', 'C11', 'C13', 'C14', 'C20', 'C21')]
rows = [('scenario', 'model', 'params') + tuple(f'd{d}' for d in DAYS)]
traj = {}
for sn, (c0, per, el_t, em_t) in SC.items():
    s0 = s_from(c0)
    for fam in fams:
        p = RES[fam]['params']; a = RES[fam]['a']
        vals = []
        for d in DAYS:
            el = None if el_t is None else el_t * d / per; em = None if em_t is None else em_t * d / per
            s = min(250.0, math.sqrt(s0 ** 2 + growth(fam[:3], p, d, el, em)))
            vals.append(round(ec.score(min(250.0, s * a / a0)), 1))
        rows.append((sn, fam, json.dumps(p)) + tuple(vals)); traj[(sn, fam)] = vals
with open(B + 'act/out/confidence_decay_comparison.csv', 'w') as f:
    for r in rows: f.write(','.join(f'"{x}"' if isinstance(x, str) else str(x) for x in r) + '\n')
for r in rows: print(' | '.join(str(x) for x in r))
# SVG small multiples: one panel per scenario, confidence vs days, one line per model
W, H, PW, PH = 1080, 620, 330, 250
col = ['#1f2937', '#9ca3af', '#2563eb', '#d97706', '#059669', '#7c3aed', '#dc2626', '#0891b2']
svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" font-family="system-ui" font-size="11">',
       '<rect width="100%" height="100%" fill="#fff"/>']
for k, sn in enumerate(SC):
    ox, oy = 50 + (k % 3) * (PW + 20), 30 + (k // 3) * (PH + 50)
    svg.append(f'<text x="{ox}" y="{oy - 10}" font-size="12" font-weight="600">{sn}</text>')
    for v in (0, 25, 50, 75, 100):
        y = oy + PH - v / 100 * PH
        svg.append(f'<line x1="{ox}" x2="{ox + PW - 30}" y1="{y}" y2="{y}" stroke="#eee"/><text x="{ox - 6}" y="{y + 4}" text-anchor="end" fill="#888">{v}</text>')
    for d in (0, 90, 180, 365):
        x = ox + d / 365 * (PW - 30); svg.append(f'<text x="{x}" y="{oy + PH + 14}" text-anchor="middle" fill="#888">{d}</text>')
    for m, fam in enumerate(fams):
        pts = ' '.join(f'{ox + d / 365 * (PW - 30):.1f},{oy + PH - v / 100 * PH:.1f}' for d, v in zip(DAYS, traj[(sn, fam)]))
        svg.append(f'<polyline points="{pts}" fill="none" stroke="{col[m % len(col)]}" stroke-width="{2.2 if m == 0 else 1.4}"/>')
for m, fam in enumerate(fams):
    svg.append(f'<rect x="{50 + m * 130}" y="{H - 22}" width="10" height="10" fill="{col[m % len(col)]}"/><text x="{64 + m * 130}" y="{H - 13}">{fam[:3]}</text>')
svg.append('</svg>')
open(B + 'act/out/confidence_decay.svg', 'w').write('\n'.join(svg))
