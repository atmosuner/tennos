#!/usr/bin/env python3
"""Backtest the Elo confidence index (docs/ELO_CONFIDENCE.md) without touching the real DB.

Builds the ratings on a throw-away copy of tennos.db, replays the production RD and the
confidence shadow RD from player_rating_history, and scores how well each predicts the
*error of the rating*:

  Snapshot at day D (every --step days, start of day): only matches before D are known.
  Target: the player's rated matches in [D, D+--horizon) (first 10), scored with the rating
  FROZEN at D (snapshot rating + the production age drift, no match updates) against the
  opponent's pre-match rating. Per snapshot S = sum(won - E), V = sum E(1-E),
  J = sum Q E(1-E), K = sum (Q E(1-E) RD_opp)^2.
  If the rating error is N(0, sigma^2), S ~ N(0, V + sigma^2 J^2 + c K) (c: opponent term).

  A model predicts sigma; it is scored by the Gaussian quasi-log-likelihood of S (lower is
  better), with the scale a (sigma = a * RD) and c fitted on the fit window only.

Splits (embargo = horizon, so target windows never overlap the next split):
  holdout = D in the last 183 days; validation = D in (L-549, L-366]; fit = D <= L-732.
Walk-forward: six 6-month test windows, each fitted on snapshots >= horizon before it.
Bootstrap: resampling players (clustered), 200 draws.

  python3 work/backtest_confidence.py                      # report for the shipped model
  python3 work/backtest_confidence.py --grid               # re-search the shadow constants
  python3 work/backtest_confidence.py --ablation           # extra features on top of shadow
  python3 work/backtest_confidence.py --db X.db --birth-dates Y.json

Standard library only; ~3-6 minutes (longer with --grid / --ablation). Retirements are in
the targets (all rated results count in this diagnostic); they are ~1% of rated matches.
"""
from __future__ import annotations

import argparse
import bisect
import contextlib
import io
import math
import random
import shutil
import sqlite3
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_ratings as br  # noqa: E402
import elo_confidence as ec  # noqa: E402

SHADOW = (ec.SH_FLOOR, ec.SH_CAP, ec.SH_GROWTH, ec.SH_START)
NMAX = 10


def build(src: Path, birth: Path | None, work: Path, model=br.COMBINED) -> Path:
    db = work / "tennos.db"
    shutil.copyfile(src, db)
    orig = br.load_birth_dates
    br.load_birth_dates = (lambda: orig(birth)) if birth else (lambda: {})
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            br.rebuild(db, model)
    finally:
        br.load_birth_dates = orig
    return db


def load_rows(db: Path) -> list[dict]:
    """History rows in rating order; rows come in (winner, loser) pairs."""
    conn = sqlite3.connect(db)
    raw = conn.execute("SELECT player_id, match_date, rating_before, rating_after, opponent_id, won, "
                       "expected FROM player_rating_history ORDER BY rowid").fetchall()
    conn.close()
    rows = []
    for i in range(0, len(raw) - 1, 2):
        a, b = raw[i], raw[i + 1]
        day = br.day_ordinal(a[1])
        if day is None:
            continue
        for x, y in ((a, b), (b, a)):
            rows.append(dict(pid=x[0], day=day, rb=x[2], ra=x[3], opp=x[4], won=x[5], e=x[6], ro=y[2]))
    return rows


def replay(rows: list[dict], floor: float, cap: float, growth: float, start: float):
    """RD before / after every row with the given constants (production RD when they are
    build_ratings'; the shadow RD when they are elo_confidence's)."""
    pre, post = [0.0] * len(rows), [0.0] * len(rows)
    cur, last = {}, {}
    for i in range(0, len(rows), 2):
        for j in (i, i + 1):
            p = rows[j]["pid"]
            pre[j] = start if p not in cur else min(cap, math.sqrt(cur[p] ** 2 + growth ** 2 * (rows[j]["day"] - last[p])))
        for j, k in ((i, i + 1), (i + 1, i)):
            q = math.log(10) / br.SCALE
            g = 1.0 / math.sqrt(1.0 + 3.0 * q * q * pre[k] ** 2 / math.pi ** 2)
            e = 1.0 / (1.0 + 10 ** (-g * (rows[j]["rb"] - rows[j]["ro"]) / br.SCALE))
            post[j] = max(floor, math.sqrt(1.0 / (1.0 / pre[j] ** 2 + q * q * g * g * e * (1 - e))))
        for j in (i, i + 1):
            cur[rows[j]["pid"]] = post[j]; last[rows[j]["pid"]] = rows[j]["day"]
    return pre, post


def snapshots(rows, prod_pre, step, horizon, ablation=False):
    q = math.log(10) / br.SCALE
    E = lambda a, b: 1.0 / (1.0 + 10 ** ((b - a) / br.SCALE))
    L = max(r["day"] for r in rows)
    by = defaultdict(list)
    for i, r in enumerate(rows):
        by[r["pid"]].append(i)
    first = min(r["day"] for r in rows)
    start = max(first + 365, 736695)  # 2018-01-01 or a year into the data
    obs = []
    for pid, idx in by.items():
        days = [rows[i]["day"] for i in idx]
        for D in range(start, L + 1, step):
            k0 = bisect.bisect_left(days, D)
            if k0 == 0:
                continue
            k1 = bisect.bisect_left(days, D + horizon)
            if k1 == k0:
                continue
            gi = idx[k0 - 1]
            S = V = J = K = 0.0; n = 0; cum = 0.0
            for i in idx[k0:k1]:
                x = rows[i]
                if n < NMAX:
                    e = E(x["rb"] - cum, x["ro"]); v = e * (1 - e)
                    S += x["won"] - e; V += v; J += q * v
                    K += (q * v * prod_pre[i ^ 1]) ** 2; n += 1
                cum += x["ra"] - x["rb"]
            o = dict(pid=pid, D=D, gi=gi, idle=D - rows[gi]["day"], S=S, V=V, J=J, K=K, n=n,
                     ncar=k0, rating=rows[gi]["ra"])
            if ablation:
                past = [rows[i] for i in idx[:k0]]; ages = [D - x["day"] for x in past]
                ws = [2 ** (-a / 180) for a in ages]
                o["ev180"] = sum(ws)
                rec = [x for x, a in zip(past, ages) if a <= 365]
                oc = Counter(x["opp"] for x in rec)
                o["effopp365"] = 1 / sum((c / len(rec)) ** 2 for c in oc.values()) if rec else 0.0
                last10 = past[-10:]
                z = [(x["won"] - x["e"]) / math.sqrt(max(x["e"] * (1 - x["e"]), 0.01)) for x in last10]
                o["zmean10"] = sum(z) / len(z); o["zvar10"] = min(10.0, sum(t * t for t in z) / len(z))
                o["updsd10"] = math.sqrt(sum((x["ra"] - x["rb"]) ** 2 for x in last10) / len(last10))
                o["m90"] = sum(1 for a in ages if a <= 90)
            obs.append(o)
    return obs, L


def grown(post, o, cap, growth):
    return min(cap, math.sqrt(post[o["gi"]] ** 2 + growth ** 2 * o["idle"]))


def nll_terms(obs, s2, c):
    out = []
    for o, s in zip(obs, s2):
        v = o["V"] + s * o["J"] ** 2 + c * o["K"]
        out.append(0.5 * (math.log(v) + o["S"] ** 2 / v))
    return out


def mean(xs):
    return sum(xs) / len(xs) if xs else float("nan")


def golden(f, lo, hi, it=24):
    g = (math.sqrt(5) - 1) / 2; a, b = lo, hi
    c, d = b - g * (b - a), a + g * (b - a); fc, fd = f(c), f(d)
    for _ in range(it):
        if fc < fd:
            b, d, fd = d, c, fc; c = b - g * (b - a); fc = f(c)
        else:
            a, c, fc = c, d, fd; d = a + g * (b - a); fd = f(d)
    return (a + b) / 2


def fit_scale(obs, base2):
    """sigma^2 = a2 * base2 and opponent coefficient c, by coordinate golden search."""
    a2, c = 1.0, 1.0
    for _ in range(2):
        a2 = golden(lambda x: mean(nll_terms(obs, [x * b for b in base2], c)), 0.05, 4.0)
        c = golden(lambda x: mean(nll_terms(obs, [a2 * b for b in base2], x)), 0.0, 3.0)
    return a2, c


def boot_diff(obs, la, lb, draws=200, seed=7):
    """mean(la - lb) and its player-clustered bootstrap SE."""
    d = [x - y for x, y in zip(la, lb)]
    by = defaultdict(list)
    for i, o in enumerate(obs):
        by[o["pid"]].append(i)
    pids = sorted(by); rnd = random.Random(seed); bs = []
    for _ in range(draws):
        idx = [i for p in rnd.choices(pids, k=len(pids)) for i in by[p]]
        bs.append(sum(d[i] for i in idx) / len(idx))
    m = mean(bs)
    return mean(d), math.sqrt(mean([(x - m) ** 2 for x in bs]))


def emp_sigma(obs, c):
    num = sum(o["S"] ** 2 - o["V"] - c * o["K"] for o in obs); den = sum(o["J"] ** 2 for o in obs)
    v = num / den
    return math.copysign(math.sqrt(abs(v)), v)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", type=Path, default=br.DB_PATH)
    ap.add_argument("--birth-dates", type=Path, default=br.BIRTH_DATES_PATH)
    ap.add_argument("--step", type=int, default=30)
    ap.add_argument("--horizon", type=int, default=183)
    variants = ap.add_mutually_exclusive_group()
    variants.add_argument("--legacy", action="store_true", help="original confidence study baseline")
    variants.add_argument("--adaptive", action="store_true", help="frozen candidate on scratch copy")
    ap.add_argument("--grid", action="store_true", help="coordinate search of the shadow constants")
    ap.add_argument("--ablation", action="store_true", help="extra features on top of the shadow RD")
    args = ap.parse_args()
    model = br.ADAPTIVE if args.adaptive else br.LEGACY if args.legacy else br.COMBINED
    baseline = (model.min_rd, model.start_rd, br.RD_GROWTH, model.start_rd)
    print(model.version)
    src = args.db.resolve()
    if not src.exists():
        raise SystemExit(f"no database: {src}")
    birth = args.birth_dates if args.birth_dates and args.birth_dates.exists() else None
    if birth is None:
        print("note: no birth_dates.json - birth years only; numbers differ from production")
    sqlite3.connect(f"file:{src}?mode=ro", uri=True).execute("PRAGMA quick_check").fetchone()
    with tempfile.TemporaryDirectory(prefix="backtest-conf-") as tmp:
        rows = load_rows(build(src, birth, Path(tmp), model))
    prod_pre, prod_post = replay(rows, *baseline)
    obs, L = snapshots(rows, prod_pre, args.step, args.horizon, args.ablation)
    H = args.horizon
    split = lambda o: ("holdout" if o["D"] > L - 183 else "val" if L - 549 < o["D"] <= L - 366
                       else "fit" if o["D"] <= L - 549 - H else None)
    SP = {k: [o for o in obs if split(o) == k] for k in ("fit", "val", "holdout")}
    print(f"rated rows {len(rows)}  snapshots {len(obs)}  fit/val/holdout "
          f"{len(SP['fit'])}/{len(SP['val'])}/{len(SP['holdout'])}")

    sh_pre, sh_post = replay(rows, *SHADOW)
    models = {
        "C_const": lambda o: 80.0 ** 2,
        "C00 production RD": lambda o: grown(prod_post, o, baseline[1], baseline[2]) ** 2,
        "C04 shadow RD (eci-1)": lambda o: grown(sh_post, o, SHADOW[1], SHADOW[2]) ** 2,
    }

    if args.grid:
        best = None
        cfg = list(SHADOW)
        grid = {1: [100, 150, 250, 1000], 3: [100, 150, 200, 250, 300], 2: [4.8, 6.0, 7.5], 0: [30, 45, 60]}
        cache = {}
        def sc(c):
            if tuple(c) in cache:
                return cache[tuple(c)]
            _, post = replay(rows, *c)
            b = [grown(post, o, c[1], c[2]) ** 2 for o in SP["fit"]]
            a2, cc = fit_scale(SP["fit"], b)
            v = mean(nll_terms(SP["fit"], [a2 * x for x in b], cc))
            bv = [grown(post, o, c[1], c[2]) ** 2 for o in SP["val"]]
            vv = mean(nll_terms(SP["val"], [a2 * x for x in bv], cc))
            print(f"  floor {c[0]:5.1f} cap {c[1]:6.1f} growth {c[2]:4.1f} start {c[3]:5.1f}  a {math.sqrt(a2):.3f}  fit {v:.5f}  val {vv:.5f}", flush=True)
            cache[tuple(c)] = v
            return v
        best = sc(cfg)
        for k in (1, 3, 2, 0):
            for val in grid[k]:
                c = list(cfg); c[k] = float(val)
                v = sc(c)
                if v < best - 1e-6:
                    best, cfg = v, c
        print("grid best (fit window):", cfg)

    print("\n== model comparison (Gaussian quasi-NLL of future aggregate residual; lower is better)")
    print(f"{'model':24} {'a':>6} {'c':>5} {'fit':>8} {'val':>8} {'holdout':>8}")
    loss, fitted = {}, {}
    for name, fn in models.items():
        a2, c = fit_scale(SP["fit"], [fn(o) for o in SP["fit"]])
        fitted[name] = (a2, c)
        loss[name] = {k: nll_terms(SP[k], [a2 * fn(o) for o in SP[k]], c) for k in SP}
        print(f"{name:24} {math.sqrt(a2):6.3f} {c:5.2f} {mean(loss[name]['fit']):8.5f} "
              f"{mean(loss[name]['val']):8.5f} {mean(loss[name]['holdout']):8.5f}", flush=True)
    names = list(models)
    for k in ("val", "holdout"):
        d1 = boot_diff(SP[k], loss[names[2]][k], loss[names[1]][k])
        d2 = boot_diff(SP[k], loss[names[1]][k], loss[names[0]][k])
        print(f"  {k}: shadow - production {d1[0]:+.5f} ± {d1[1]:.5f}   production - const {d2[0]:+.5f} ± {d2[1]:.5f}")

    print("\n== walk-forward (6-month test windows; scale refitted on snapshots >= horizon earlier)")
    for k in range(1, 7):
        lo, hi = L - 183 * k, L - 183 * (k - 1)
        te = [o for o in obs if lo < o["D"] <= hi]
        tr = [o for o in obs if o["D"] <= lo - H][::3]
        if not te or not tr:
            continue
        ls = {}
        for name in names:
            fn = models[name]; a2, c = fit_scale(tr, [fn(o) for o in tr])
            ls[name] = nll_terms(te, [a2 * fn(o) for o in te], c)
        d1 = boot_diff(te, ls[names[2]], ls[names[1]]); d2 = boot_diff(te, ls[names[1]], ls[names[0]])
        print(f"  window {k} (n={len(te)}): const {mean(ls[names[0]]):.5f} prod {mean(ls[names[1]]):.5f} "
              f"shadow {mean(ls[names[2]]):.5f}  shadow-prod {d1[0]:+.5f}±{d1[1]:.5f}  prod-const {d2[0]:+.5f}±{d2[1]:.5f}", flush=True)

    a2, c = fitted[names[2]]
    print(f"\n== shadow deciles, predicted vs empirical rating-error SD (Elo); confidence = eci-1 score")
    for k in ("val", "holdout"):
        z = sorted(SP[k], key=lambda o: grown(sh_post, o, SHADOW[1], SHADOW[2]))
        print(f"  {k}:")
        for d in range(10):
            part = z[d * len(z) // 10:(d + 1) * len(z) // 10]
            s = [grown(sh_post, o, SHADOW[1], SHADOW[2]) for o in part]
            pred = math.sqrt(sum(a2 * x * x * o["J"] ** 2 for x, o in zip(s, part)) / sum(o["J"] ** 2 for o in part))
            print(f"    conf {ec.score(s[-1]):5.1f}-{ec.score(s[0]):5.1f}  pred {pred:6.1f}  emp {emp_sigma(part, c):6.1f}  n={len(part)}")

    print("\n== by eci-1 level (val + holdout): empirical rating-error SD")
    vh = SP["val"] + SP["holdout"]
    lv = defaultdict(list)
    for o in vh:
        lv[ec.level(ec.score(grown(sh_post, o, SHADOW[1], SHADOW[2])))].append(o)
    for _, key, label in ec.LEVELS:
        if lv[key]:
            print(f"  {label:11s} n={len(lv[key]):6d}  emp SD {emp_sigma(lv[key], c):6.1f}")
    print("\n== provisional: empirical SD and mean bias (Elo, + = rating too low) by rated matches, all snapshots")
    pv = defaultdict(list)
    for o in obs:
        pv[min(o["ncar"] // 5 * 5, 40)].append(o)
    for k in sorted(pv):
        xs = pv[k]; bias = sum(o["S"] for o in xs) / sum(o["J"] for o in xs)
        print(f"  {k:2d}{'+' if k == 40 else '-' + str(k + 4):3s} n={len(xs):6d}  SD {emp_sigma(xs, c):6.1f}  bias {bias:+6.1f}")

    # Target D: rolling production forecast, favourite's pre-match confidence level
    print("\n== target D: favourite's pre-match eci-1 level x probability band, holdout matches"
          " (actual - expected wins, pts; n)")
    bands = ((0.5, 0.65), (0.65, 0.8), (0.8, 0.9), (0.9, 1.01))
    T = defaultdict(lambda: [0, 0.0])
    for i, r in enumerate(rows):
        if r["day"] <= L - 183 or r["e"] < 0.5:
            continue
        b = next(j for j, (lo, hi) in enumerate(bands) if lo <= r["e"] < hi)
        t = T[(ec.level(ec.score(sh_pre[i])), b)]; t[0] += 1; t[1] += r["won"] - r["e"]
    for b, (lo, hi) in enumerate(bands):
        cells = [f"{label}: {100 * T[(key, b)][1] / T[(key, b)][0]:+5.1f} ({T[(key, b)][0]})"
                 for _, key, label in ec.LEVELS if T[(key, b)][0]]
        print(f"  p[{lo:.2f},{min(hi, 1):.2f})  " + " | ".join(cells))

    print("\n== segments (val + holdout): predicted vs empirical SD")
    conn = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    gender = dict(conn.execute("SELECT player_id, gender FROM players"))
    conn.close()
    segs = {
        "gender": lambda o: gender.get(o["pid"]) or "?",
        "rating": lambda o: "<1400" if o["rating"] < 1400 else "1400-1700" if o["rating"] < 1700 else "1700+",
        "idle": lambda o: "<60d" if o["idle"] < 60 else "60-180d" if o["idle"] < 180 else "180d+",
    }
    for name, key in segs.items():
        b = defaultdict(list)
        for o in vh:
            b[key(o)].append(o)
        cells = []
        for k in sorted(b):
            xs = b[k]
            pred = math.sqrt(sum(a2 * grown(sh_post, o, SHADOW[1], SHADOW[2]) ** 2 * o["J"] ** 2 for o in xs)
                             / sum(o["J"] ** 2 for o in xs))
            cells.append(f"{k} {pred:.0f}/{emp_sigma(xs, c):.0f} (n={len(xs)})")
        print(f"  {name:7s} " + " | ".join(cells))

    if args.ablation:
        print("\n== ablation: shadow RD x exp(beta * standardized feature), beta fitted on fit window")
        feats = {"ncar": lambda o: math.log1p(o["ncar"]), "ev180": lambda o: math.log1p(o["ev180"]),
                 "effopp365": lambda o: math.log1p(o["effopp365"]), "zmean10": lambda o: o["zmean10"],
                 "zvar10": lambda o: o["zvar10"], "updsd10": lambda o: o["updsd10"] / 100,
                 "idle": lambda o: math.log1p(o["idle"]), "m90": lambda o: math.log1p(o["m90"])}
        base = {k: [a2 * grown(sh_post, o, SHADOW[1], SHADOW[2]) ** 2 for o in SP[k]] for k in SP}
        for f, fn in feats.items():
            x = {k: [fn(o) for o in SP[k]] for k in SP}
            mu = mean(x["fit"]); sd = math.sqrt(mean([(v - mu) ** 2 for v in x["fit"]])) or 1.0
            z = {k: [(v - mu) / sd for v in x[k]] for k in SP}
            beta = golden(lambda bt: mean(nll_terms(SP["fit"], [b * math.exp(bt * zz) for b, zz in zip(base["fit"], z["fit"])], c)), -1.0, 1.0)
            r = {k: mean(nll_terms(SP[k], [b * math.exp(beta * zz) for b, zz in zip(base[k], z[k])], c)) for k in SP}
            r0 = {k: mean(nll_terms(SP[k], base[k], c)) for k in SP}
            print(f"  +{f:10s} beta {beta:+.3f}  d fit {r['fit'] - r0['fit']:+.5f}  d val {r['val'] - r0['val']:+.5f}  "
                  f"d holdout {r['holdout'] - r0['holdout']:+.5f}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
