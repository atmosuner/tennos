"""Elo confidence index (work/elo_confidence.py, docs/ELO_CONFIDENCE.md): math properties,
build_ratings integration (display only: Elo, RD and history unchanged; walkovers/byes are
no evidence), the metrics.js mirror and the sync_d1 diff for the added column."""
from __future__ import annotations

import contextlib
import io
import json
import math
import random
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

from _util import NODE, WORK, run_node

import build_ratings as br  # noqa: E402
import elo_confidence as ec  # noqa: E402

METRICS = (WORK / "web" / "metrics.js").as_posix()


class Score(unittest.TestCase):
    def test_anchors_and_bounds(self):
        self.assertAlmostEqual(ec.score(ec.SH_START), 0.0)
        self.assertAlmostEqual(ec.score(ec.SH_FLOOR), 100.0)
        self.assertEqual(ec.score(ec.SH_CAP), 0.0)          # beyond the start: clipped
        self.assertEqual(ec.score(1.0), 100.0)              # below the floor: clipped
        for bad in (None, float("nan"), float("inf"), 0.0, -5.0):
            self.assertIsNone(ec.score(bad))

    def test_monotone_and_finite(self):
        prev = 101.0
        for s in [ec.SH_FLOOR + 0.5 * i for i in range(400)]:
            v = ec.score(s)
            self.assertTrue(0.0 <= v <= 100.0 and math.isfinite(v))
            self.assertLessEqual(v, prev)
            prev = v

    def test_log_scale(self):
        # 10% less rating error = the same number of points anywhere on the scale
        d1 = ec.score(90.0) - ec.score(100.0)
        d2 = ec.score(126.0) - ec.score(140.0)
        self.assertAlmostEqual(d1, d2, places=9)

    def test_levels_provisional(self):
        self.assertEqual([ec.level(x) for x in (100, 90, 89.9, 75, 60, 59.9, 40, 39.9, 0, None)],
                         ["very_high", "very_high", "high", "high", "moderate", "low", "low",
                          "very_low", "very_low", "unavailable"])
        self.assertTrue(ec.provisional(0) and ec.provisional(14) and ec.provisional(None))
        self.assertFalse(ec.provisional(15))

    def test_reasons(self):
        self.assertEqual(ec.reasons(None, 0, None), ["NO_RATED_MATCHES"])
        self.assertEqual(ec.reasons(95, 80, 10), ["RECENT_MATCH_EVIDENCE", "RATING_WELL_ESTABLISHED"])
        self.assertEqual(ec.reasons(20, 5, 400), ["PROVISIONAL_RATING", "LONG_INACTIVITY", "HIGH_RATING_UNCERTAINTY"])
        self.assertEqual(ec.reasons(70, 20, 100), ["LIMITED_MATCH_HISTORY"])


class Shadow(unittest.TestCase):
    def test_growth(self):
        self.assertEqual(ec.shadow_grow(80.0, 0), 80.0)
        self.assertEqual(ec.shadow_grow(80.0, -3), 80.0)
        self.assertEqual(ec.shadow_grow(ec.SH_FLOOR, 10 ** 6), ec.SH_CAP)
        self.assertLess(ec.shadow_grow(70.0, 30), ec.shadow_grow(70.0, 60))

    def test_match_shrinks_within_floor(self):
        rnd = random.Random(3)
        for _ in range(2000):
            s, so = rnd.uniform(1, 260), rnd.uniform(1, 260)
            r, ro = rnd.uniform(800, 2400), rnd.uniform(800, 2400)
            after = ec.shadow_after(s, so, r, ro, br.SCALE)
            self.assertGreaterEqual(after, ec.SH_FLOOR)
            self.assertLessEqual(after, max(s, ec.SH_FLOOR))
            self.assertTrue(math.isfinite(after))

    def test_information(self):
        # a close match and a reliable opponent tell more than a mismatch / an unknown opponent
        close = ec.shadow_after(150, 70, 1500, 1500, br.SCALE)
        mismatch = ec.shadow_after(150, 70, 1500, 2100, br.SCALE)
        unknown = ec.shadow_after(150, 240, 1500, 1500, br.SCALE)
        self.assertLess(close, mismatch)
        self.assertLess(close, unknown)

    def test_same_recursion_as_production_rd(self):
        # with the production constants the shadow update is exactly the production RD update
        rnd = random.Random(5)
        for _ in range(500):
            rd, rdo = rnd.uniform(60, 100), rnd.uniform(60, 100)
            r, ro = rnd.uniform(1000, 2000), rnd.uniform(1000, 2000)
            _, prod = br.glicko_step(r, rd, ro, rdo, 1, 0.7, 1.3)
            q = math.log(10) / br.SCALE
            g = 1.0 / math.sqrt(1.0 + 3.0 * q * q * rdo * rdo / math.pi ** 2)
            e = 1.0 / (1.0 + 10 ** (-g * (r - ro) / br.SCALE))
            mine = max(br.RD_MIN, math.sqrt(1.0 / (1.0 / rd ** 2 + q * q * g * g * e * (1 - e))))
            self.assertAlmostEqual(prod, mine, places=9)
            self.assertEqual(ec.SH_FLOOR, br.RD_MIN)
            self.assertAlmostEqual(ec.shadow_after(rd, rdo, r, ro, br.SCALE), prod, places=9)


def tiny_db(path: Path, extra_walkover: bool = False) -> None:
    conn = sqlite3.connect(path)
    conn.executescript("""
      CREATE TABLE players (player_id INTEGER PRIMARY KEY, name TEXT, birth_year INTEGER, gender TEXT,
        club_id INTEGER, club_name TEXT);
      CREATE TABLE tournaments (tournament_id INTEGER PRIMARY KEY, category TEXT);
      CREATE TABLE matches (match_id TEXT PRIMARY KEY, tournament_id INTEGER, match_date TEXT,
        age_group INTEGER, gender TEXT, winner_id INTEGER, loser_id INTEGER, p1_id INTEGER, p2_id INTEGER,
        result_type TEXT, stage TEXT, start_time TEXT, match_code TEXT);
      CREATE TABLE sets (match_id TEXT, set_type TEXT, p1_games INTEGER, p2_games INTEGER);
    """)
    rnd = random.Random(11)
    pids = list(range(1, 13))
    conn.executemany("INSERT INTO players VALUES (?,?,?,?,?,?)",
                     [(p, f"P{p}", 2013 + p % 3, "Erkek" if p % 2 else "Kadın", None, None) for p in pids])
    conn.execute("INSERT INTO tournaments VALUES (1,'Kategori 2')")
    i = 0
    for week in range(40):
        for _ in range(6):
            a, b = rnd.sample(pids[:-1] if week > 20 else pids, 2)   # player 12 stops after week 20
            md = f"{(week % 28) + 1:02d}.{week // 28 + 1:02d}.2025"
            conn.execute("INSERT INTO matches VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (f"m{i}", 1, md, 12, "Erkek", a, b, a, b, "completed", "Ana Tablo", None, f"M{i % 30 + 1}"))
            conn.execute("INSERT INTO sets VALUES (?,?,?,?)", (f"m{i}", "set", 6, rnd.randint(0, 4)))
            i += 1
    conn.execute("INSERT INTO matches VALUES ('bye1',1,'03.02.2025',12,'Erkek',3,NULL,3,NULL,'bye','Ana Tablo',NULL,'M1')")
    if extra_walkover:
        conn.execute("INSERT INTO matches VALUES ('wo1',1,'10.02.2025',12,'Erkek',5,12,5,12,'walkover','Ana Tablo',NULL,'M2')")
    conn.execute("ALTER TABLE matches ADD COLUMN is_double INTEGER DEFAULT 0")
    conn.commit()
    conn.close()


def build(path: Path) -> sqlite3.Connection:
    argv = sys.argv
    load = br.load_birth_dates
    try:
        br.load_birth_dates = lambda: {}
        sys.argv = ["build_ratings", "--db", str(path), "--top", "0"]
        with contextlib.redirect_stdout(io.StringIO()):
            br.main()
    finally:
        sys.argv = argv
        br.load_birth_dates = load
    return sqlite3.connect(path)


class Integration(unittest.TestCase):
    def test_build_writes_confidence_and_walkover_is_no_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.db", Path(tmp) / "b.db"
            tiny_db(a)
            tiny_db(b, extra_walkover=True)
            ca, cb = build(a), build(b)
            ra = ca.execute("SELECT player_id, rating, rating_rd, elo_conf, matches FROM player_ratings ORDER BY 1").fetchall()
            rb = cb.execute("SELECT player_id, rating, rating_rd, elo_conf, matches FROM player_ratings ORDER BY 1").fetchall()
            self.assertEqual(ra, rb)                       # walkover/bye change nothing
            for pid, _, _, conf, n in ra:
                self.assertIsNotNone(conf)
                self.assertTrue(0.0 <= conf <= 100.0)
            # the player who stopped playing is less certain than regulars with as many matches
            conf = {p: c for p, _, _, c, _ in ra}
            self.assertLess(conf[12], min(v for p, v in conf.items() if p != 12))
            # history and ratings deterministic across runs
            hist_a = ca.execute("SELECT * FROM player_rating_history ORDER BY rowid").fetchall()
            ca.close(); cb.close()
            again = build(a)
            self.assertEqual(hist_a, again.execute("SELECT * FROM player_rating_history ORDER BY rowid").fetchall())
            self.assertEqual(ra, again.execute("SELECT player_id, rating, rating_rd, elo_conf, matches FROM player_ratings ORDER BY 1").fetchall())
            again.close()


@unittest.skipUnless(NODE, "node not installed")
class Mirror(unittest.TestCase):
    def km(self, expr):
        out = run_node(f"require({json.dumps(METRICS)});const M=globalThis.KxM;"
                       f"process.stdout.write(JSON.stringify(({expr})))")
        return json.loads(out)

    def test_constants(self):
        c = self.km("M.ELO_CONF")
        self.assertEqual(c["VERSION"], ec.CONF_MODEL_VERSION)
        self.assertEqual(c["PROV"], ec.PROVISIONAL_MATCHES)
        self.assertEqual(c["LIMITED"], ec.LIMITED_MATCHES)
        self.assertEqual(c["LONG_IDLE"], ec.LONG_IDLE_DAYS)
        self.assertEqual(c["RECENT"], ec.RECENT_DAYS)
        self.assertEqual([tuple(x) for x in c["LEVELS"]], [tuple(x) for x in ec.LEVELS])

    def test_same_outputs(self):
        rnd = random.Random(9)
        cases = [(None, 0, None)] + [(round(rnd.uniform(0, 100), 1), rnd.randint(0, 120), rnd.choice([None, rnd.randint(0, 900)]))
                                     for _ in range(300)]
        cases += [(x, n, d) for x in (39.9, 40, 59.9, 60, 74.9, 75, 89.9, 90) for n in (14, 15, 29, 30) for d in (60, 61, 180, 181)]
        js = self.km("[" + ",".join(f"M.eloConf({json.dumps(s)},{n},{json.dumps(d)})" for s, n, d in cases) + "]")
        for (s, n, d), j in zip(cases, js):
            self.assertEqual(j["level"], ec.level(s), (s, n, d))
            self.assertEqual(j["reasons"], ec.reasons(s, n, d), (s, n, d))
            if s is not None:
                self.assertEqual(j["provisional"], ec.provisional(n))
                self.assertEqual(j["score"], math.floor(s + 0.5))


class SyncD1AddedColumn(unittest.TestCase):
    def test_diff_adds_column_without_full_reload(self):
        import sync_d1
        with tempfile.TemporaryDirectory() as tmp:
            prev, new = Path(tmp) / "prev.db", Path(tmp) / "new.db"
            for p, extra in ((prev, False), (new, True)):
                c = sqlite3.connect(p)
                for t, key in sync_d1.TABLES.items():
                    if t == "meta":
                        c.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
                        c.execute("INSERT INTO meta VALUES ('version', ?)", ("v2" if extra else "v1",))
                    elif t == "player_ratings":
                        c.execute("CREATE TABLE player_ratings (player_id INTEGER PRIMARY KEY, rating REAL"
                                  + (", elo_conf REAL)" if extra else ")"))
                        c.executemany("INSERT INTO player_ratings VALUES (?,?" + (",?)" if extra else ")"),
                                      [(i, 1500.0 + i) + ((None if i == 3 else 50.0 + i,) if extra else ()) for i in range(1, 6)])
                    elif t == "player_rating_history":
                        c.execute("CREATE TABLE player_rating_history (player_id INTEGER, x REAL)")
                    else:
                        c.execute(f'CREATE TABLE "{t}" ({", ".join(f"{k} TEXT" for k in key)}, v TEXT)')
                c.commit(); c.close()
            buf = io.StringIO()
            stats = sync_d1.diff(prev, new, buf)
            self.assertEqual(stats["player_ratings"]["changed"], 4)   # player 3 stays NULL: no write
            applied = Path(tmp) / "applied.db"
            applied.write_bytes(prev.read_bytes())
            c = sqlite3.connect(applied)
            c.executescript(buf.getvalue())
            self.assertEqual(c.execute("SELECT * FROM player_ratings ORDER BY 1").fetchall(),
                             sqlite3.connect(new).execute("SELECT * FROM player_ratings ORDER BY 1").fetchall())


if __name__ == "__main__":
    unittest.main()
