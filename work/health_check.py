#!/usr/bin/env python3
"""Health checks: exit 1 (so the GitHub workflow fails and the owner gets an e-mail) when
something is down or stale even though no job errored.

  live  (run by .github/workflows/health.yml, daily after the refresh)
    - the Pages site answers and still loads dbcore.js
    - the worker answers /db/* from D1
    - D1's data version (set by each refresh's sync) is at most --max-version-hours old
  data  (run by daily-refresh.yml after the upload, on outputs/tennos.db)
    - the newest match is at most --max-match-days old (İ-KORT publishes almost every week;
      a long gap means the scrapers silently stopped finding matches)

Stdlib only. Prints one line per check; a GitHub step summary table when available.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SITE = "https://atmosuner.github.io/tennos/"
WORKER = "https://kortex-groq.bahadiruner82.workers.dev"
ORIGIN = "https://atmosuner.github.io"


def fetch(url: str, timeout: int = 30) -> tuple[int, dict, str]:
    req = urllib.request.Request(url, headers={"Origin": ORIGIN, "User-Agent": "kortex-health"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read(2_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), ""
    except Exception as e:  # network error: report as status 0
        return 0, {}, str(e)


def version_age_hours(version: str, now: datetime) -> float | None:
    """DATA_VERSION is UTC YYYYMMDDHHMMSS (build_web_db.py)."""
    try:
        t = datetime.strptime(version, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None
    return (now - t).total_seconds() / 3600


def newest_match_age_days(db: Path, today: datetime) -> int | None:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        best = None
        for (md,) in conn.execute("SELECT DISTINCT match_date FROM matches WHERE match_date IS NOT NULL"):
            try:
                d = datetime.strptime(md[:10], "%d.%m.%Y")
            except ValueError:
                continue
            if d.date() <= today.date() and (best is None or d > best):
                best = d
        return None if best is None else (today.date() - best.date()).days
    finally:
        conn.close()


def check_live(max_hours: float) -> list[tuple[str, bool, str]]:
    out = []
    st, _, body = fetch(SITE)
    out.append(("Pages site", st == 200 and "dbcore.js" in body, f"HTTP {st}"))
    # player 0 doesn't exist: the route still runs a D1 query and returns the data version.
    st, hdr, _ = fetch(WORKER + "/db/player/0")
    ver = {k.lower(): v for k, v in hdr.items()}.get("x-db-version", "")
    out.append(("Worker /db (D1)", st == 200 and bool(ver), f"HTTP {st}, version {ver or '—'}"))
    age = version_age_hours(ver, datetime.now(timezone.utc))
    out.append(("D1 data age", age is not None and age <= max_hours,
                "unknown" if age is None else f"{age:.1f} h (limit {max_hours:g})"))
    return out


def check_data(db: Path, max_days: int) -> list[tuple[str, bool, str]]:
    age = newest_match_age_days(db, datetime.now(timezone.utc))
    return [("Newest match", age is not None and age <= max_days,
             "none" if age is None else f"{age} days ago (limit {max_days})")]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    lv = sub.add_parser("live")
    lv.add_argument("--max-version-hours", type=float, default=36)
    dt = sub.add_parser("data")
    dt.add_argument("--db", type=Path, default=Path("outputs/tennos.db"))
    dt.add_argument("--max-match-days", type=int, default=21)
    a = ap.parse_args()

    res = check_live(a.max_version_hours) if a.cmd == "live" else check_data(a.db, a.max_match_days)
    for name, ok, info in res:
        print(f"{'OK  ' if ok else 'FAIL'} {name}: {info}")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(f"### Health ({a.cmd})\n\n| check | result | detail |\n|---|---|---|\n")
            f.writelines(f"| {n} | {'✅' if ok else '❌'} | {i} |\n" for n, ok, i in res)
    bad = [n for n, ok, _ in res if not ok]
    if bad:
        print("::error::health check failed: " + ", ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
