import os as _os, sys as _sys
HERE = _os.path.dirname(_os.path.abspath(__file__))
WORK = _os.environ.get('ECI_WORK') or _sys.exit('set ECI_WORK to a scratch folder (see README.md)')
WORK = WORK.rstrip('/') + '/'; _os.makedirs(WORK + 'act/out', exist_ok=True)
_sys.path.insert(0, HERE); _sys.path.insert(0, _os.path.join(HERE, '..', '..'))
import pickle, math, sys
import build_ratings as br
BASE = WORK
R = [r for r in pickle.load(open(BASE + 'replay.pkl', 'rb')) if r['day']]
DS = pickle.load(open(BASE + 'ds30.pkl', 'rb')); O = DS['obs']; L = DS['L']; H = DS['H']
Q = br.Q

def shadow(F=60.0, C=100.0, G=4.8, S0=100.0):
    """Shadow RD replay: same Glicko-1 shrink as production, own floor F / cap C / growth G /
    start S0; g() uses the opponent's shadow RD. Returns rda per row (after the match)."""
    rd, last = {}, {}
    out = [0.0] * len(R)
    i = 0; n = len(R)
    while i < n:
        a, b = R[i], R[i + 1]
        pre = {}
        for x in (a, b):
            p = x['pid']
            if p not in rd: v = S0
            else: v = min(C, math.sqrt(rd[p] ** 2 + G * G * (x['day'] - last[p])))
            pre[p] = v
        for x, y in ((a, b), (b, a)):
            r0 = pre[x['pid']]; ro = pre[y['pid']]
            g = 1.0 / math.sqrt(1.0 + 3.0 * Q * Q * ro * ro / math.pi ** 2)
            e = 1.0 / (1.0 + 10 ** (-g * (x['rb'] - x['ro']) / br.SCALE))
            den = 1.0 / (r0 * r0) + Q * Q * g * g * e * (1 - e)
            out[i if x is a else i + 1] = max(F, math.sqrt(1.0 / den))
        for x, j in ((a, i), (b, i + 1)):
            rd[x['pid']] = out[j]; last[x['pid']] = x['day']
        i += 2
    return out

def rd_at(rda, o, C, G):
    return min(C, math.sqrt(rda[o['gi']] ** 2 + G * G * o['idle']))

def nll(obs, sig2, co):
    """Gaussian quasi-NLL of aggregate residual S; var = V + sig2*J^2 + co*Krd."""
    t = 0.0
    for o, s2 in zip(obs, sig2):
        v = o['V'] + s2 * o['J'] ** 2 + co * o['Krd']
        t += 0.5 * (math.log(v) + o['S'] ** 2 / v)
    return t / len(obs)

def golden(f, lo, hi, it=40):
    g = (math.sqrt(5) - 1) / 2; a, b = lo, hi
    c, d = b - g * (b - a), a + g * (b - a); fc, fd = f(c), f(d)
    for _ in range(it):
        if fc < fd: b, d, fd = d, c, fc; c = b - g * (b - a); fc = f(c)
        else: a, c, fc = c, d, fd; d = a + g * (b - a); fd = f(d)
    return (a + b) / 2

def split(o):
    D = o['D']
    if D > L - 183: return 'test'
    if L - 549 < D <= L - 366: return 'val'
    if D <= L - 732: return 'train'
    return None  # embargo gap

def calib(obs, sig2, co, nb=10):
    """decile table: predicted sigma vs moment-estimated sigma (opp term removed)."""
    z = sorted(zip(sig2, obs), key=lambda t: t[0])
    rows = []
    for k in range(nb):
        part = z[k * len(z) // nb:(k + 1) * len(z) // nb]
        num = sum(o['S'] ** 2 - o['V'] - co * o['Krd'] for _, o in part); den = sum(o['J'] ** 2 for _, o in part)
        pred = sum(s * o['J'] ** 2 for s, o in part) / den
        rows.append((math.sqrt(pred), math.copysign(math.sqrt(abs(num / den)), num), len(part)))
    return rows
