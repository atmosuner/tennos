#!/usr/bin/env python3
"""Guard against data loss before the daily refresh overwrites the release assets.

Compares the freshly built outputs/ with the copy that was downloaded at the start of the
run (the baseline) and exits non-zero if anything looks like loss or corruption, so the
workflow keeps the previous outputs.tar.gz instead of clobbering it.

    python3 work/check_outputs.py --baseline baseline.db [--db outputs/tennos.db]
                                  [--baseline-details N] [--summary]
    python3 work/check_outputs.py --counts outputs/tennos.db      # print counts as JSON

Checks: SQLite integrity_check; row counts of the core tables may not shrink by more than
MAX_DROP (data only grows — ikort rarely deletes); the tournament_details file count may not
shrink. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = PROJECT_ROOT / "outputs"
TABLES = ("tournaments", "matches", "players", "clubs", "player_ratings",
          "player_rating_history", "klasman_puan")
MAX_DROP = 0.01  # allowed relative shrink per table (ikort occasionally removes a match)


def counts(db: Path) -> dict[str, int]:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        have = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return {t: conn.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] if t in have else -1
                for t in TABLES}
    finally:
        conn.close()


def integrity(db: Path) -> str:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        return conn.execute("PRAGMA quick_check").fetchone()[0]
    finally:
        conn.close()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", type=Path, default=OUTPUTS / "tennos.db")
    ap.add_argument("--baseline", type=Path, help="tennos.db as downloaded before the refresh")
    ap.add_argument("--baseline-details", type=int, help="tournament_details/*.json count before")
    ap.add_argument("--counts", type=Path, help="only print the table counts of this db as JSON")
    ap.add_argument("--summary", action="store_true", help="also write to $GITHUB_STEP_SUMMARY")
    args = ap.parse_args()

    if args.counts:
        print(json.dumps(counts(args.counts)))
        return 0

    problems: list[str] = []
    lines: list[str] = []
    if not args.db.exists():
        problems.append(f"{args.db} missing")
    else:
        ok = integrity(args.db)
        if ok != "ok":
            problems.append(f"integrity check: {ok}")
        new = counts(args.db)
        old = counts(args.baseline) if args.baseline and args.baseline.exists() else {}
        if args.baseline and not old:
            problems.append(f"baseline {args.baseline} missing — cannot compare")
        for t in TABLES:
            n, o = new[t], old.get(t)
            lines.append(f"| {t} | {o if o is not None else '—'} | {n} |")
            if n < 0:
                problems.append(f"table {t} missing")
            elif o is not None and o > 0 and n < o * (1 - MAX_DROP):
                problems.append(f"{t}: {o} -> {n} rows (shrank more than {MAX_DROP:.0%})")
    n_details = len(list((OUTPUTS / "tournament_details").glob("*.json")))
    lines.append(f"| tournament_details files | {args.baseline_details if args.baseline_details is not None else '—'} | {n_details} |")
    if args.baseline_details is not None and n_details < args.baseline_details:
        problems.append(f"tournament_details: {args.baseline_details} -> {n_details} files")

    report = ["| table | before | after |", "|---|---|---|", *lines]
    print("\n".join(report))
    for p in problems:
        print(f"PROBLEM: {p}", file=sys.stderr)
    if args.summary and os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write("### Outputs check: " + ("FAILED — previous outputs kept\n" if problems else "ok\n"))
            fh.write("\n".join(report) + "\n")
            for p in problems:
                fh.write(f"- {p}\n")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
