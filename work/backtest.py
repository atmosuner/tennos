#!/usr/bin/env python3
"""Backtest Elo constants without touching the real database.

Runs the legacy baseline on a throw-away *copy* of tennos.db, once per variant, with module
constants overridden, then scores the stored pre-match probabilities (`expected`, the plain
Elo probability the ratings would have predicted before each match):

  train = matches before the test window, test = the last --test-days days (default 183,
  "the last 6 months"); score = mean log-loss of the winner's expected (lower is better).

A change is kept only if the test log-loss improves clearly (docs/ELO_MODEL.md). Record the
numbers there.

Examples:
  python3 work/backtest.py                                    # baseline only
  python3 work/backtest.py --set UP_GROWTH=0.2                # one variant vs baseline
  python3 work/backtest.py --grid KAPPA=1.2,1.4,1.6           # sweep one constant
  python3 work/backtest.py --db /path/tennos.db --birth-dates /path/birth_dates.json

The source DB is opened read-only and copied; nothing is written next to it. Without birth
dates the run uses birth years only (numbers then differ from production; it says so).
"""
from __future__ import annotations

import argparse
import contextlib
import io
import math
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_ratings as br  # noqa: E402

# Constants whose derived values build_ratings computes at import time.
_DERIVED = {
    "TIER_BASE": "tier", "TIER_GAMMA": "tier", "TIER_WEIGHT": "tier",
    "SCALE": "scale",
}


def parse_value(text: str):
    try:
        return int(text)
    except ValueError:
        return float(text)


def apply(overrides: dict) -> dict:
    """Set module constants; return the previous values (to restore)."""
    old = {}
    for name, value in overrides.items():
        if not hasattr(br, name) or not name.isupper():
            raise SystemExit(f"unknown constant: {name}")
        old[name] = getattr(br, name)
        setattr(br, name, value)
    kinds = {_DERIVED.get(n) for n in overrides}
    if "tier" in kinds or "scale" in kinds:
        br.TIER_MULT = {t: br.TIER_BASE * (w / br.TIER_WEIGHT["hs"]) ** br.TIER_GAMMA
                        for t, w in br.TIER_WEIGHT.items()}
        br.Q = math.log(10) / br.SCALE
    return old


def score(db: Path, test_days: int) -> tuple[float, int, float, int]:
    """(train log-loss, n, test log-loss, n) over one row per match (the winner's)."""
    conn = sqlite3.connect(db)
    rows = conn.execute(
        "SELECT match_date, expected FROM player_rating_history WHERE won = 1"
    ).fetchall()
    conn.close()
    days = [(br.day_ordinal(d), e) for d, e in rows]
    last = max(d for d, _ in days if d is not None)
    cut = last - test_days
    tr, te = [], []
    for d, e in days:
        if d is None:
            continue
        (te if d > cut else tr).append(-math.log(max(min(e, 1 - 1e-12), 1e-12)))
    mean = lambda xs: sum(xs) / len(xs) if xs else float("nan")
    return mean(tr), len(tr), mean(te), len(te)


def run(src: Path, work: Path, birth: Path | None, overrides: dict, test_days: int):
    db = work / "tennos.db"
    shutil.copyfile(src, db)
    old = apply(overrides)
    orig_load = br.load_birth_dates
    br.load_birth_dates = (lambda: orig_load(birth)) if birth else (lambda: {})
    argv = sys.argv
    try:
        sys.argv = ["build_ratings", "--db", str(db), "--top", "0"]
        with contextlib.redirect_stdout(io.StringIO()):
            br.rebuild(db, br.legacy())
        return score(db, test_days)
    finally:
        sys.argv = argv
        br.load_birth_dates = orig_load
        apply(old)
        db.unlink(missing_ok=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", type=Path, default=br.DB_PATH)
    ap.add_argument("--birth-dates", type=Path, default=br.BIRTH_DATES_PATH)
    ap.add_argument("--test-days", type=int, default=183)
    ap.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                    help="override for one variant (repeatable; all --set form one variant)")
    ap.add_argument("--grid", metavar="NAME=V1,V2,...", help="one variant per value")
    args = ap.parse_args()

    src = args.db.resolve()
    if not src.exists():
        raise SystemExit(f"no database: {src}")
    birth = args.birth_dates if args.birth_dates and args.birth_dates.exists() else None
    if birth is None:
        print("note: no birth_dates.json - birth years only; numbers differ from production")

    variants: list[tuple[str, dict]] = [("baseline", {})]
    if args.set:
        ov = {k: parse_value(v) for k, v in (s.split("=", 1) for s in args.set)}
        variants.append((" ".join(args.set), ov))
    if args.grid:
        name, values = args.grid.split("=", 1)
        variants += [(f"{name}={v}", {name: parse_value(v)}) for v in values.split(",")]

    print(f"{'variant':32} {'train LL':>9} {'test LL':>9} {'Δ test':>8}   (n train / test)")
    base = None
    with tempfile.TemporaryDirectory(prefix="backtest-") as tmp:
        sqlite3.connect(f"file:{src}?mode=ro", uri=True).execute("PRAGMA quick_check").fetchone()
        for label, ov in variants:
            tr, ntr, te, nte = run(src, Path(tmp), birth, ov, args.test_days)
            base = te if base is None else base
            print(f"{label[:32]:32} {tr:9.5f} {te:9.5f} {te - base:+8.5f}   ({ntr} / {nte})", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
