"""Data rules: manual consolation matches, the outputs guard, birth-date privacy."""
from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _util import ROOT, WORK

import build_db  # noqa: E402


class ManualMatches(unittest.TestCase):
    doc = json.loads((WORK / "data" / "manual_matches.json").read_text(encoding="utf-8"))

    def test_rows_are_valid(self):
        seen = set()
        for m in self.doc["matches"]:
            self.assertIn(m["result"], ("completed", "retired", "walkover"), m)
            self.assertIn(m["gender"], ("Erkek", "Kadın"), m)
            self.assertRegex(m["date"], r"^\d{2}\.\d{2}\.\d{4}$")
            self.assertIsInstance(m["winner_id"], int)
            self.assertIsInstance(m["loser_id"], int)
            self.assertNotEqual(m["winner_id"], m["loser_id"], m)
            if m["result"] == "walkover":
                self.assertIsNone(m["score"], m)
            elif m["score"] is not None:
                sets = build_db.parse_score(m["score"])  # raises on a bad token
                if m["result"] == "completed":  # the winner took more sets
                    won = sum(1 for a, b, _, _ in sets if a > b)
                    self.assertGreater(won, len(sets) - won, m)
            key = (m["tournament_id"], m["gender"], m["stage"], m["match_code"])
            self.assertNotIn(key, seen, f"duplicate match_id key {key}")
            seen.add(key)

    def test_parse_score(self):
        self.assertEqual(build_db.parse_score("6-4 7-6(5)"), [(6, 4, None, False), (7, 6, 5, False)])
        self.assertEqual(build_db.parse_score("4-6 6-3 [10-8]"),
                         [(4, 6, None, False), (6, 3, None, False), (10, 8, None, True)])
        self.assertEqual(build_db.parse_score(None), [])
        with self.assertRaises(ValueError):
            build_db.parse_score("6:4")

    def _db(self):
        conn = sqlite3.connect(":memory:")
        conn.executescript(build_db.SCHEMA)
        return conn

    def test_merge_and_skip_existing(self):
        conn = self._db()
        cur = conn.cursor()
        first = self.doc["matches"][0]
        # ikort's program already has the first pair on that day -> that row is skipped
        cur.execute("INSERT INTO matches (match_id, tournament_id, match_date, winner_id, loser_id, p1_id, p2_id) "
                    "VALUES ('x', ?, ?, ?, ?, ?, ?)",
                    (first["tournament_id"], first["date"], first["loser_id"], first["winner_id"],
                     first["loser_id"], first["winner_id"]))
        n_in, n_skip, tids = build_db.insert_manual_matches(cur, {}, {})
        self.assertEqual(n_skip, 1)
        self.assertEqual(n_in, len(self.doc["matches"]) - 1)
        rows = cur.execute("SELECT stage, winner_id, p1_id, result_type FROM matches WHERE match_id<>'x'").fetchall()
        self.assertTrue(all(st == "Teselli" and w == p1 for st, w, p1, _ in rows))
        self.assertLessEqual({r[3] for r in rows}, {"completed", "retirement", "walkover"})
        # deterministic ids: a second build gives the same ids
        ids1 = {r[0] for r in cur.execute("SELECT match_id FROM matches")}
        conn2 = self._db()
        build_db.insert_manual_matches(conn2.cursor(), {}, {})
        ids2 = {r[0] for r in conn2.execute("SELECT match_id FROM matches")}
        self.assertEqual(ids1 - {"x"}, ids2 - {self._skipped_id(first)})

    @staticmethod
    def _skipped_id(m):
        import hashlib
        return hashlib.md5(f"manual|{m['tournament_id']}|{m['gender']}|{m['stage']}|{m['match_code']}".encode()).hexdigest()[:16]


class OutputsGuard(unittest.TestCase):
    """work/check_outputs.py must refuse a shrunken or broken tennos.db."""

    def _make(self, path: Path, n: int):
        conn = sqlite3.connect(path)
        for t in ("tournaments", "matches", "players", "clubs", "player_ratings",
                  "player_rating_history", "klasman_puan"):
            conn.execute(f"CREATE TABLE {t} (x)")
            conn.executemany(f"INSERT INTO {t} VALUES (?)", [(i,) for i in range(n)])
        conn.commit()
        conn.close()

    def _run(self, new: Path, old: Path) -> int:
        return subprocess.run([sys.executable, str(WORK / "check_outputs.py"), "--db", str(new),
                               "--baseline", str(old)], capture_output=True).returncode

    def test_growth_passes_shrink_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, grown, shrunk = (Path(tmp) / f for f in ("old.db", "grown.db", "shrunk.db"))
            self._make(old, 1000)
            self._make(grown, 1005)
            self._make(shrunk, 900)
            self.assertEqual(self._run(grown, old), 0)
            self.assertEqual(self._run(shrunk, old), 1)
            self.assertEqual(self._run(Path(tmp) / "missing.db", old), 1)


class BirthDatePrivacy(unittest.TestCase):
    """Full birth dates may only be read by build_ratings.py (formula) and the scraper.
    Known gap (docs/SECURITY.md): exact dates can be back-calculated from a newcomer's
    first rating_before; the owner accepted it (Dec 2026)."""

    ALLOWED = {"build_ratings.py", "scrape_birth_dates.py", "refresh_current.py",
               "backtest.py",  # backtest: passes the path to build_ratings, prints log-loss only
               "backtest_confidence.py"}  # same: passes it to build_ratings, prints aggregate metrics

    def test_only_formula_reads_birth_dates(self):
        for p in list(WORK.glob("*.py")) + list((WORK / "web").glob("*.js")) + [WORK / "web" / "index.html",
                                                                               WORK / "cloudflare-worker.js"]:
            if p.name in self.ALLOWED:
                continue
            text = p.read_text(encoding="utf-8", errors="replace")
            # the encrypted asset name (birth_dates.json.enc) is fine; the plain file is not
            self.assertIsNone(re.search(r"birth_dates\.json(?!\.enc)", text), f"{p.name} reads birth_dates.json")

    def test_plain_file_never_shipped(self):
        wf = (ROOT / ".github" / "workflows" / "daily-refresh.yml").read_text(encoding="utf-8")
        self.assertIn("--exclude outputs/birth_dates.json", wf)
        for line in wf.splitlines():
            if "release upload" in line:
                self.assertNotRegex(line, r"birth_dates\.json(\s|$)", line)
        ignored = subprocess.run(["git", "check-ignore", "-q", "outputs/birth_dates.json"], cwd=ROOT).returncode
        self.assertEqual(ignored, 0, "outputs/birth_dates.json must be git-ignored")

    def test_web_db_builder_has_no_date_columns(self):
        src = (WORK / "build_web_db.py").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"birth_date\b|birth_dates", src))


if __name__ == "__main__":
    unittest.main()
