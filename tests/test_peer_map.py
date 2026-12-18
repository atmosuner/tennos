"""Elo raporu "Güç × ivme" quadrant data: build_web_db.compute_peer_map and its wiring."""
import sqlite3
import unittest
from datetime import date, timedelta

from _util import WORK
import build_web_db as bw

TODAY = date(2026, 12, 18)


def tr(days_ago):
    return (TODAY - timedelta(days=days_ago)).strftime("%d.%m.%Y")


class PeerMap(unittest.TestCase):
    def db(self):
        c = sqlite3.connect(":memory:")
        c.executescript("""
            CREATE TABLE player_ratings(player_id, age_group, gender, adj_pct, adj_rating, last_match_date);
            CREATE TABLE player_rating_history(player_id, match_date, rating_before, rating_after, completed);""")
        c.executemany("INSERT INTO player_ratings VALUES(?,?,?,?,?,?)", [
            (1, 12, "Erkek", 90, 2100.4, tr(5)),     # active, history before and inside 6 months
            (2, 12, "Erkek", 40, 1600, tr(5)),       # only 4 completed matches -> left out
            (3, 12, "Erkek", 50, 1700, tr(400)),     # inactive -> left out
            (4, 12, "Erkek", None, 1800, tr(5)),     # no percentile -> left out
            (5, 10, "Kadın", 70, 1500, tr(20)),      # all matches inside 6 months: start = first rating_before
        ])
        h = []
        h += [(1, tr(300), 1700, 1750, 1), (1, tr(200), 1750, 1800, 1), (1, tr(100), 1900, 2000, 1),
              (1, tr(50), 2000, 2050, 1), (1, tr(10), 2050, 2100, 0), (1, tr(5), 2100, 2100, 1)]
        h += [(2, tr(d), 1600, 1600, 1) for d in (50, 40, 30, 20)] + [(2, tr(10), 1600, 1600, 0)]
        h += [(3, tr(d), 1700, 1700, 1) for d in (500, 450, 420, 410, 400)]
        h += [(4, tr(d), 1800, 1800, 1) for d in (50, 40, 30, 20, 10)]
        h += [(5, tr(d), 1400 + d, 1500, 1) for d in (100, 80, 60, 40, 20)]
        c.executemany("INSERT INTO player_rating_history VALUES(?,?,?,?,?)", h)
        return c

    def test_points(self):
        m = bw.compute_peer_map(self.db(), TODAY)
        self.assertEqual(sorted(m), ["10|Kadın", "12|Erkek"])
        # [pid, pct, 6m change, completed matches in 12m, Elo]: start = last rating_after before the cut
        self.assertEqual(m["12|Erkek"], [[1, 90, 300, 5, 2100]])
        self.assertEqual(m["10|Kadın"], [[5, 70, 0, 5, 1500]])

    def test_wiring(self):
        html = (WORK / "web" / "index.html").read_text(encoding="utf-8")
        serve = (WORK / "serve.py").read_text(encoding="utf-8")
        src = (WORK / "build_web_db.py").read_text(encoding="utf-8")
        self.assertIn('("peerMap", json.dumps(compute_peer_map(', src)
        self.assertIn("['peerMap']", html)
        self.assertIn("if(r==='peer_map') return ep.peer_map(q);", html)
        self.assertIn("eloPeers(pr);", html)
        self.assertIn("p[5]===pr.birth_year", html)  # same public birth year, never exact age
        self.assertIn("MINM=10", html)
        self.assertIn('path == "/api/peer_map"', serve)


if __name__ == "__main__":
    unittest.main()
