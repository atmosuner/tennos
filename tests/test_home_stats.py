"""Home summary cards: recomputed from the DB on every build, labels match what they count."""
import sqlite3
import unittest
from datetime import date, timedelta

from _util import WORK
import build_web_db as bw


def tr(d):
    return d.strftime("%d.%m.%Y")


class HomeStats(unittest.TestCase):
    def db(self):
        c = sqlite3.connect(":memory:")
        c.executescript("""
            CREATE TABLE players(player_id); CREATE TABLE clubs(club_id); CREATE TABLE tournaments(t);
            CREATE TABLE matches(result_type, match_date);
            CREATE TABLE player_ratings(player_id,name,rating,club_name,age_group,gender,last_match_date);""")
        recent, old = tr(date.today() - timedelta(days=10)), tr(date.today() - timedelta(days=400))
        c.executemany("INSERT INTO players VALUES(?)", [(i,) for i in range(5)])
        c.executemany("INSERT INTO player_ratings VALUES(?,?,?,?,?,?,?)",
                      [(1, "A", 1500, "K", 12, "Erkek", recent), (2, "B", 1400, "K", 12, "Erkek", old)])
        c.executemany("INSERT INTO matches VALUES(?,?)", [(t, recent) for t in
                      ("completed", "completed", "retirement", "walkover", "bye", "doubleWalkover")])
        return c

    def test_counts(self):
        s = bw.compute_stats(self.db())
        self.assertEqual((s["players"], s["ratedPlayers"], s["activeRatedPlayers"]), (5, 2, 1))
        self.assertEqual((s["completed"], s["scored"]), (2, 3))  # retirement has a score

    def test_home_labels(self):
        html = (WORK / "web" / "index.html").read_text()
        self.assertIn("statCard(s.ratedPlayers.toLocaleString('tr'),'Reytingli Oyuncu'", html)
        self.assertIn("'Skorlu Maç'", html)
        self.assertNotIn("Toplam Oyuncu", html)
        self.assertNotIn("Kulüp güç sıralaması", html)

    def test_rebuilt_each_refresh(self):
        # write_web_precomputed recomputes stats/homeInsights from the fresh DB every build.
        src = (WORK / "build_web_db.py").read_text()
        self.assertIn('("stats", json.dumps(stats))', src.replace("'", '"'))


if __name__ == "__main__":
    unittest.main()
