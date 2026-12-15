#!/usr/bin/env python3
"""Identity report: counts player/match anomalies in tennos.db. Report only, changes nothing.

Each check prints a count and up to --show examples. Exit 1 if a check is over its
threshold (THRESHOLDS: today's counts plus a margin, so only *new* problems fail; raise a
limit only after looking at the examples). The daily workflow runs it with `|| true` and
shows the table in the step summary; tighten that once the numbers are understood.

Checks (singles only; doubles are not rated):
  self_match         winner = loser
  missing_side       a completed/retired singles match with only one side known
  p1_not_a_side      p1_id is neither winner nor loser (score orientation would be wrong)
  unknown_player     a match side not in players
  too_old            played an age group younger than (match year - birth year)
  two_genders        one player in both Erkek and Kız/Kadın events
  same_name_birth    two player ids with the same normalized name and birth year, both with
                     matches, that never played the same tournament (possible duplicate
                     identity: rating split in two; ids that met in one tournament are two kids)
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

# First run, 15 Dec 2026: too_old 1 (one directory birth year looks wrong), two_genders 6
# (girls with a few boys'-event matches), same_name_birth 45 candidate pairs (some look like
# one child re-registered, e.g. same club and consecutive periods; others are namesakes).
# Limits = those counts (+ a little room for new namesakes); docs/PIPELINE.md.
THRESHOLDS = {
    "self_match": 0, "missing_side": 0, "p1_not_a_side": 0, "unknown_player": 0,
    "too_old": 1, "two_genders": 6, "same_name_birth": 50,
}


def norm(name: str | None) -> str:
    s = unicodedata.normalize("NFKD", (name or "").replace("İ", "I").replace("ı", "i"))
    return " ".join("".join(c for c in s if not unicodedata.combining(c)).upper().split())


def checks(conn: sqlite3.Connection) -> dict[str, list]:
    q = lambda sql: conn.execute(sql).fetchall()
    single = "COALESCE(is_double,0)=0"
    decided = f"{single} AND result_type IN ('completed','retirement')"  # rated; W.O. "M Galibi" has no loser
    out: dict[str, list] = {}
    out["self_match"] = q(f"SELECT match_id, winner_id FROM matches WHERE {single} AND winner_id = loser_id")
    out["missing_side"] = q(f"SELECT match_id, tournament_id, event, match_code FROM matches "
                            f"WHERE {decided} AND (winner_id IS NULL) <> (loser_id IS NULL)")
    out["p1_not_a_side"] = q(f"SELECT match_id, p1_id, winner_id, loser_id FROM matches WHERE {single} "
                             f"AND p1_id IS NOT NULL AND winner_id IS NOT NULL AND p1_id NOT IN (winner_id, loser_id)")
    out["unknown_player"] = q(f"""SELECT DISTINCT s.pid FROM (SELECT winner_id pid FROM matches WHERE {single}
                                  UNION SELECT loser_id FROM matches WHERE {single}) s
                                  LEFT JOIN players p ON p.player_id = s.pid
                                  WHERE s.pid IS NOT NULL AND p.player_id IS NULL""")
    out["too_old"] = q(f"""SELECT DISTINCT p.player_id, p.birth_year, m.age_group, substr(m.match_date,7,4)
                           FROM matches m JOIN players p ON p.player_id IN (m.winner_id, m.loser_id)
                           WHERE COALESCE(m.is_double,0)=0 AND m.age_group IS NOT NULL AND p.birth_year IS NOT NULL
                             AND CAST(substr(m.match_date,7,4) AS INT) - p.birth_year > m.age_group""")
    g = defaultdict(set)
    for pid, gender in q(f"""SELECT winner_id, gender FROM matches WHERE {single} AND gender IS NOT NULL
                             UNION SELECT loser_id, gender FROM matches WHERE {single} AND gender IS NOT NULL"""):
        if pid is not None:
            g[pid].add("E" if gender.upper().startswith("E") else "K")
    out["two_genders"] = sorted([pid] for pid, s in g.items() if len(s) > 1)
    played = {r[0] for r in q(f"SELECT winner_id FROM matches WHERE {single} UNION SELECT loser_id FROM matches WHERE {single}")}
    by_key = defaultdict(list)
    for pid, name, by in q("SELECT player_id, name, birth_year FROM players WHERE birth_year IS NOT NULL"):
        if pid in played and name:
            by_key[(norm(name), by)].append(pid)
    tours = defaultdict(set)
    cand = {p for ids in by_key.values() if len(ids) > 1 for p in ids}
    for tid, w, l in q(f"SELECT tournament_id, winner_id, loser_id FROM matches WHERE {single}"):
        for pid in (w, l):
            if pid in cand:
                tours[pid].add(tid)
    out["same_name_birth"] = sorted([k[0], k[1], a, b] for k, ids in by_key.items()
                                    for i, a in enumerate(ids) for b in ids[i + 1:]
                                    if not tours[a] & tours[b])
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", type=Path, default=Path(__file__).resolve().parents[1] / "outputs" / "tennos.db")
    ap.add_argument("--show", type=int, default=5)
    a = ap.parse_args()
    conn = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    res = checks(conn)
    conn.close()
    bad = []
    for name, rows in res.items():
        lim = THRESHOLDS[name]
        flag = "OK  " if len(rows) <= lim else "OVER"
        if len(rows) > lim:
            bad.append(name)
        print(f"{flag} {name:16} {len(rows):6}  (limit {lim})")
        for r in rows[: a.show]:
            print("       ", tuple(r))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("### Identity report\n\n| check | count | limit |\n|---|---|---|\n")
            f.writelines(f"| {n} | {len(r)} | {THRESHOLDS[n]} |\n" for n, r in res.items())
    if bad:
        print("::warning::identity checks over limit: " + ", ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
