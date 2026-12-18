"""Combined rating replay, forecasts and public historical projections."""
from contextlib import closing
from datetime import date
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from _util import NODE, assert_close, dbcore_call, make_db
import build_ratings as br
import serve


class Combined(unittest.TestCase):
    def test_combined_config(self):
        self.assertEqual(br.COMBINED.digest(), "d44bba88960b80a530933e1fb202aff2d95924cd97c8cf846811219834b3db4e")
        self.assertAlmostEqual(br.match_score(1, .5, br.COMBINED), .6)
        self.assertEqual(br.initial_rating(12, br.COMBINED), 1560)

    def test_curve_and_transition(self):
        self.assertEqual([br.initial_rating(a, br.ADAPTIVE) for a in (8,11,12,13,14,None)],
                         [1320,1500,1554,1602,1650,1500])
        self.assertEqual([br.transition(n) for n in (0,10,15,20,25,30,100)],
                         [0,0,.15625,.5,.84375,1,1])
        self.assertEqual(br.ADAPTIVE.digest(), "263f2ef5ef9a3a2467698f9339e0af01183d300f23ce36c85c51188c5b7c1a87")

    def test_prior_only(self):
        days = [635,820,910,1000,1001]
        self.assertEqual(br.drift_factor(days, 10, 1000, br.ADAPTIVE), .85+.85*3/4)
        self.assertEqual(br.drift_factor(days, 30, 1000, br.ADAPTIVE), .85+.85*1.75/4)
        self.assertEqual(br.drift_factor(days, 100, 2000, br.ADAPTIVE), .85)
        self.assertIsNone(br.day_ordinal('31.02.2026'))

    def test_direction(self):
        self.assertLess(br.margin_mult(0), 0)
        self.assertEqual(br.margin_mult(0, br.ADAPTIVE), .2)
        self.assertEqual(br.margin_mult(None, br.ADAPTIVE), 1)
        for share in (0, .25, .5, 1, None):
            for won in (0,1):
                score = br.match_score(won, share, br.ADAPTIVE)
                after, rd = br.glicko_step(1600, 50, 1500, 115, won, score, .2, br.ADAPTIVE)
                self.assertEqual(won, after > 1600)
                self.assertEqual(rd, 50)

    def test_guard(self):
        with self.assertRaises(ValueError):
            br.rebuild(br.DB_PATH, br.ADAPTIVE)


def fixture(db):
    make_db(db)
    with closing(sqlite3.connect(db)) as c:
        c.executescript("""
        CREATE TABLE sets(match_id TEXT,set_number INTEGER,set_type TEXT,p1_games INTEGER,
                          p2_games INTEGER,p1_tiebreak INTEGER,p2_tiebreak INTEGER);
        CREATE TABLE match_players(match_id TEXT, player_id INTEGER, club_abbrev TEXT);
        ALTER TABLE clubs ADD COLUMN city TEXT;
        ALTER TABLE klasman_puan ADD COLUMN gender INTEGER;
        UPDATE matches SET result_type='retirement',p1_id=winner_id,sets_json='[[0,6,null,null,0]]' WHERE match_id='m0';
        INSERT INTO sets VALUES ('m0',1,NULL,0,6,NULL,NULL);
        UPDATE matches SET result_type='walkover' WHERE match_id='m1';
        UPDATE matches SET is_double=1 WHERE match_id='m2';
        """)


class Replay(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name)/'test.db'
        fixture(self.db)
        self.c = sqlite3.connect(self.db)
        self.c.row_factory = sqlite3.Row
        self.addCleanup(self.c.close)
        self.trace = []
        with patch.object(br, "load_birth_dates", return_value={}):
            br.rebuild(self.db, br.COMBINED, as_of=date(2025, 10, 1).toordinal(),
                       observe=lambda *args:self.trace.append(args))
    def test_events(self):
        self.assertEqual(len(self.trace), 598*2)
        self.assertEqual(sum(not x[4] for x in self.trace), 2)
        a,b = self.c.execute("SELECT * FROM player_rating_history ORDER BY rowid LIMIT 2")
        self.assertEqual(a["completed"], 0)
        self.assertAlmostEqual(a["expected"]+b["expected"],1)
        self.assertGreater(a["rating_after"],a["rating_before"])
        self.assertLess(b["rating_after"],b["rating_before"])
        self.assertEqual(a["rating_after"],round(self.trace[0][5],1))
        self.assertEqual(a["clipped"],1)
        self.assertEqual(a["base_k"],b["base_k"])

    @unittest.skipUnless(NODE, "node")
    def test_cutoff_and_mirrors(self):
        for cut in ("2024-01-05","2024-04-05","2024-08-01",""):
            q = {"p":"1005","opps":"1006,1007","asof":cut}
            py = serve.Handler.api_matchup(None, self.c, q)
            assert_close(self, py, dbcore_call(self.db, ["matchup"], q))
            if cut == "2024-01-05":
                self.assertEqual(py["player"]["matches"], 0)
        pid = self.trace[0][0]
        py = serve.Handler.api_elo_report(None, self.c, pid)
        self.assertAlmostEqual(py["rows"][0]["marginMult"], .8 - .2/.53)
        assert_close(self, py, dbcore_call(self.db, ["elo_report",str(pid)]))

    def test_forecast_matches_frozen_replay(self):
        import backtest_estimated_elo as bt
        import backtest_estimated_history as replay
        import estimated_elo as ee
        q = {"p":"1005","opps":"1006,1007"}
        result = serve.Handler.api_matchup(None, self.c, q)
        day = date.fromisoformat(result["snapshot"]["asOf"]).toordinal()
        def side(pid):
            hist = bt.History()
            for r in self.c.execute("SELECT * FROM player_rating_history WHERE player_id=? ORDER BY rowid", (pid,)):
                hist.update(br.day_ordinal(r["match_date"]), r["completed"], r["won"], r["expected"], r["game_share"])
            rating = self.c.execute("SELECT coalesce(adj_rating,rating) FROM player_ratings WHERE player_id=?", (pid,)).fetchone()[0]
            return rating, hist
        for opp in result["opponents"]:
            ratings, histories = zip(side(1005), side(opp["playerId"]))
            pred = bt.predict(day, ratings, histories, ee.PAIRED_V1, ee.ESTIMATED_V1)
            self.assertEqual(opp["eligible"], pred.eligible)
            self.assertEqual(opp["p"], replay.adjust(pred.paired, 1.2177153227832704))
            self.assertEqual(opp["pElo"], replay.adjust(pred.baseline, 1.0770759247721244))
            self.assertFalse(any(opp["adj"].values()))
            rev = serve.Handler.api_matchup(None, self.c, {"p":str(opp["playerId"]),"opps":"1005"})
            self.assertAlmostEqual(opp["p"] + rev["opponents"][0]["p"], 1)

    def test_historical_excludes_today_and_cutoff_day(self):
        q = {"p":"1005","opps":"1006","asof":"2024-08-01"}
        before = serve.Handler.api_matchup(None, self.c, q)
        self.c.execute("UPDATE player_ratings SET adj_rating=2500 WHERE player_id=1005")
        self.c.execute("UPDATE player_rating_history SET rating_after=2500,won=1,expected=.1 "
                       "WHERE player_id=1005 AND substr(match_date,7,4)||substr(match_date,4,2)||substr(match_date,1,2)>='20240801'")
        self.assertEqual(before, serve.Handler.api_matchup(None, self.c, q))
        now = serve.Handler.api_matchup(None, self.c, {"p":"1005","opps":"1006"})
        self.assertEqual(now["player"]["ratingNow"], 2500)


class Migration(unittest.TestCase):
    def test_first_diff_and_next_diff(self):
        import io
        import sync_d1
        with tempfile.TemporaryDirectory() as tmp:
            old, new = (Path(tmp)/f"{name}.db" for name in ("old", "new"))
            for path in (old, new):
                with closing(sqlite3.connect(path)) as conn:
                    conn.executescript("""
                        CREATE TABLE player_rating_history(player_id INTEGER, won INTEGER);
                        INSERT INTO player_rating_history VALUES(1,1),(1,0);
                        CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT);
                        INSERT INTO meta VALUES('version','1');
                    """)
                    if path == new:
                        conn.executescript("""
                            ALTER TABLE player_rating_history ADD COLUMN completed INTEGER;
                            ALTER TABLE player_rating_history ADD COLUMN clipped INTEGER;
                            ALTER TABLE player_rating_history ADD COLUMN base_k REAL;
                            UPDATE player_rating_history SET completed=won, clipped=0, base_k=52.5;
                            CREATE TABLE rating_model(id INTEGER PRIMARY KEY,payload TEXT);
                            INSERT INTO rating_model VALUES(1,'{}');
                            UPDATE meta SET value='2';
                        """)
            tables = {k: sync_d1.TABLES[k] for k in ("player_rating_history", "rating_model", "meta")}
            with patch.object(sync_d1, "TABLES", tables):
                sql = io.StringIO()
                sync_d1.diff(old, new, sql)
                with closing(sqlite3.connect(old)) as conn:
                    conn.executescript(sql.getvalue())
                    self.assertEqual(conn.execute("SELECT * FROM player_rating_history ORDER BY rowid").fetchall(),
                                     [(1, 1, 1, 0, 52.5), (1, 0, 0, 0, 52.5)])
                    self.assertEqual(conn.execute("SELECT value FROM meta").fetchone()[0], "2")
                repeat = io.StringIO()
                stats = sync_d1.diff(old, new, repeat)
                self.assertEqual(stats["player_rating_history"]["rows"], 0)
                self.assertNotIn("ALTER TABLE", repeat.getvalue())

    def test_quiet_day_rebuilds_but_unrecognized_list_fails(self):
        import refresh_current as refresh
        with patch("sys.argv", ["refresh_current"]), patch.object(refresh, "fetch_html", return_value="html"), \
                patch.object(refresh, "parse_tournaments_html") as parse, \
                patch.object(refresh, "load_existing", return_value={}), \
                patch.object(refresh, "atomic_write_json"), \
                patch.object(refresh, "get_db_guncel_ids", return_value=set()), \
                patch.object(refresh, "refresh_directory", return_value=True) as directory, \
                patch.object(refresh, "run", return_value=True) as run, \
                patch.object(refresh, "rebuild_ratings_and_web", return_value=0) as rebuild:
            parse.return_value = [dict(tab="gecmis", turnuvaId=1)]
            self.assertEqual(refresh.main(), 0)
            rebuild.assert_called_once()
            directory.assert_called_once()
            steps = [Path(c.args[0][1]).name for c in run.call_args_list]
            # Quiet day: no detail scrape, but the directory and club lookups reach build_db.
            self.assertNotIn("scrape_tournament_details.py", steps)
            self.assertLess(steps.index("resolve_clubs.py"), steps.index("build_db.py"))
            parse.return_value = []
            self.assertEqual(refresh.main(), 1)
            rebuild.assert_called_once()
        with patch("sys.argv", ["refresh_current", "--no-directory"]), \
                patch.object(refresh, "fetch_html", return_value="html"), \
                patch.object(refresh, "parse_tournaments_html", return_value=[dict(tab="gecmis", turnuvaId=1)]), \
                patch.object(refresh, "load_existing", return_value={}), \
                patch.object(refresh, "atomic_write_json"), \
                patch.object(refresh, "get_db_guncel_ids", return_value=set()), \
                patch.object(refresh, "refresh_directory") as directory, \
                patch.object(refresh, "run", return_value=True), \
                patch.object(refresh, "rebuild_ratings_and_web", return_value=0):
            self.assertEqual(refresh.main(), 0)
            directory.assert_not_called()
