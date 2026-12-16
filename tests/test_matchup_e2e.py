"""Analiz (matchup) end to end: serve.py /api/matchup and dbcore.js `matchup` on the same
database must return the same numbers (probabilities, corrections, summaries, common list)."""
import random
import sqlite3
import tempfile
import unittest
from pathlib import Path

from _util import NODE, assert_close, dbcore_call, make_db

import serve


@unittest.skipUnless(NODE, "node not installed")
class MatchupEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = Path(cls.tmp.name) / "t.db"
        make_db(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def py(self, q):
        conn = sqlite3.connect(self.db)
        conn.row_factory = sqlite3.Row
        try:
            return serve.Handler.api_matchup(None, conn, q)
        finally:
            conn.close()

    def check(self, q):
        assert_close(self, self.py(q), dbcore_call(self.db, ["matchup"], q))

    def test_asof_dates(self):
        rnd = random.Random(3)
        for asof in ("2024-03-01", "2024-08-15", "2025-02-01"):
            p = rnd.randint(1001, 1030)
            opps = ",".join(str(x) for x in rnd.sample(range(1001, 1031), 6))
            with self.subTest(asof=asof):
                self.check({"p": str(p), "opps": opps, "asof": asof})

    def test_tournament_cut(self):
        self.check({"p": "1005", "opps": "1001,1002,1010,1020", "t": "110"})

    def test_probabilities_sane(self):
        r = self.py({"p": "1005", "opps": "1001,1002,1010", "asof": "2025-01-01"})
        for o in r["opponents"]:
            self.assertTrue(0 < o["p"] < 1 and 0 < o["pElo"] < 1)



@unittest.skipUnless(NODE, "node not installed")
class PairRoutesEndToEnd(unittest.TestCase):
    """Compare screen: serve.py /api/h2h and /api/common vs dbcore.js `h2h` / `common`."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = Path(cls.tmp.name) / "t.db"
        make_db(cls.db, seed=11)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_pairs(self):
        conn = sqlite3.connect(self.db)
        conn.row_factory = sqlite3.Row
        h = serve.Handler.__new__(serve.Handler)
        rnd = random.Random(5)
        try:
            for _ in range(8):
                a, b = rnd.sample(range(1001, 1031), 2)
                with self.subTest(a=a, b=b):
                    assert_close(self, h.api_h2h(conn, a, b), dbcore_call(self.db, ["h2h", str(a), str(b)]))
                    assert_close(self, h.api_common(conn, a, b), dbcore_call(self.db, ["common", str(a), str(b)]))
        finally:
            conn.close()


@unittest.skipUnless(NODE, "node not installed")
class KlasmanRankEndToEnd(unittest.TestCase):
    """Oyuncum klasman tile: serve.py /api/klasman_rank vs dbcore.js `klasman_rank`."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = Path(cls.tmp.name) / "t.db"
        make_db(cls.db, seed=13)
        conn = sqlite3.connect(cls.db)
        rnd = random.Random(2)
        conn.executemany("INSERT INTO klasman_puan VALUES (?,?,?,?,?)",
                         [(p, 2026, w, t, rnd.randint(0, 60)) for p in range(1001, 1031)
                          for w in (49, 50) for t in ("KLASMAN_12", "GENEL")])
        conn.execute("UPDATE players SET gender='Kadın' WHERE player_id % 4 = 0")
        conn.commit()
        conn.close()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_rank(self):
        conn = sqlite3.connect(self.db)
        h = serve.Handler.__new__(serve.Handler)
        try:
            for q in ({"type": "KLASMAN_12", "year": "2026", "week": "50", "gender": "Erkek", "points": "31"},
                      {"type": "KLASMAN_12", "year": "2026", "week": "49", "gender": "Kadın", "points": "0"},
                      {"type": "GENEL", "year": "2026", "week": "50", "gender": "Erkek", "points": "99"},
                      {"type": "KLASMAN_12", "year": "2025", "week": "50", "gender": "Erkek", "points": "5"},
                      {"type": "KLASMAN_12", "year": "2026", "week": "50", "gender": "Erkek", "points": "x"}):
                with self.subTest(q=q):
                    py = h.api_klasman_rank(conn, q)
                    assert_close(self, py, dbcore_call(self.db, ["klasman_rank"], q))
            r = h.api_klasman_rank(conn, {"type": "KLASMAN_12", "year": "2026", "week": "50", "gender": "Erkek", "points": "-1"})
            self.assertEqual(r["rank"], r["total"] + 1)
            self.assertIsNone(h.api_klasman_rank(conn, {"type": "KLASMAN_12", "year": "2025", "week": "50",
                                                        "gender": "Erkek", "points": "5"})["rank"])
        finally:
            conn.close()

    def test_http_route_sends(self):
        """route_api must answer /api/klasman_rank (it once computed the result and sent nothing)."""
        sent = []
        h = serve.Handler.__new__(serve.Handler)
        h.send_json = lambda payload, status=200: sent.append((status, payload))
        orig = serve.db
        serve.db = lambda: sqlite3.connect(self.db)
        try:
            q = {"type": "KLASMAN_12", "year": "2026", "week": "50", "gender": "Erkek", "points": "31"}
            h.route_api("/api/klasman_rank", q)
        finally:
            serve.db = orig
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][0], 200)
        self.assertEqual(sent[0][1]["points"], 31)

    def test_every_api_branch_sends(self):
        """No route_api branch may compute a result without sending it."""
        import inspect, re
        src = inspect.getsource(serve.Handler.route_api)
        self.assertEqual(re.findall(r"^\s+\w+ = self\.api_\w+\(", src, re.M), [])


if __name__ == "__main__":
    unittest.main()
