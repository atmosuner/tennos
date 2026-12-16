"""AI endpoint lockdown, health check, identity report and backtest helpers."""
import json
import re
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from _util import NODE, ROOT, WORK, dbcore_call, make_db, run_node

import backtest
import build_ratings
import health_check
import identity_check

WORKER = (WORK / "cloudflare-worker.js").read_text(encoding="utf-8")
INDEX = (WORK / "web" / "index.html").read_text(encoding="utf-8")


class AiEndpoints(unittest.TestCase):
    def test_worker_never_forwards_client_prompt(self):
        # every Groq call is built from a server-side template
        self.assertNotRegex(WORKER, r"body\.prompt|body\s*&&\s*typeof\s+body\.prompt")
        for m in re.finditer(r"groqBody\((\w+)", WORKER):
            self.assertEqual(m.group(1), "prompt")
        self.assertIn('"/ai/profile"', WORKER)
        self.assertIn('import "./web/aiprompt.js"', WORKER)

    def test_site_sends_only_the_id(self):
        self.assertNotIn("function buildAiPrompt", INDEX)
        self.assertIn('<script src="aiprompt.js', INDEX)
        self.assertRegex(INDEX, r"AI_PROXY_URL\+'/ai/profile'")
        self.assertNotRegex(INDEX, r"JSON\.stringify\(\{prompt:")

    def test_deploy_watches_aiprompt(self):
        wf = (ROOT / ".github" / "workflows" / "deploy-worker.yml").read_text(encoding="utf-8")
        self.assertIn("work/web/aiprompt.js", wf)

    @unittest.skipUnless(NODE, "node not installed")
    def test_prompt_from_player_route(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "t.db"
            make_db(db)
            d = dbcore_call(db, ["player", "1005"])
        out = run_node("require('./work/web/aiprompt.js');"
                       f"const d={json.dumps(d)};"
                       "const a=buildProfilePrompt(1005,d,20802), b=buildProfilePrompt(1005,d,20802);"
                       "const names=[d.player.name,...d.recentMatches.map(m=>m.opponentName),d.player.club_name].filter(Boolean);"
                       "process.stdout.write(JSON.stringify({a,same:a===b,names}))")
        r = json.loads(out)
        self.assertTrue(r["same"])
        # F-106: five fixed sections, A-00 labels, numbers only (no player/opponent/club names)
        for part in ("## SEVİYE", "## RAKİP SEVİYESİNE GÖRE", "güven:", "**Gözlenen**", "**İstatistiksel bulgu**",
                     "**Yorum**", "**Öneri**", "**Güven**"):
            self.assertIn(part, r["a"])
        self.assertTrue(r["names"])
        for n in r["names"]:
            self.assertNotIn(n, r["a"])
        self.assertNotIn("**Seviye**", r["a"])


class Health(unittest.TestCase):
    def test_version_age(self):
        now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        self.assertAlmostEqual(health_check.version_age_hours("20261215030000", now), 9.0)
        self.assertIsNone(health_check.version_age_hours("", now))
        self.assertIsNone(health_check.version_age_hours("garbage", now))

    def test_newest_match_age(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "t.db"
            make_db(db)
            conn = sqlite3.connect(db)
            last = max(datetime.strptime(d, "%d.%m.%Y") for (d,) in conn.execute("SELECT match_date FROM matches"))
            conn.execute("INSERT INTO matches (match_id, match_date) VALUES ('future', '01.01.2099')")
            conn.commit()
            conn.close()
            today = last.replace(tzinfo=timezone.utc)
            self.assertEqual(health_check.newest_match_age_days(db, today), 0)  # future dates ignored


class Identity(unittest.TestCase):
    def test_clean_db_and_injected_problems(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "t.db"
            make_db(db)
            conn = sqlite3.connect(db)
            base = identity_check.checks(conn)
            self.assertTrue(all(len(v) == 0 for v in base.values()), {k: len(v) for k, v in base.items()})
            conn.execute("INSERT INTO matches (match_id, tournament_id, match_date, result_type, winner_id, loser_id, p1_id) "
                         "VALUES ('x1', 1, '01.01.2024', 'completed', 1001, 1001, 1001)")
            conn.execute("INSERT INTO matches (match_id, tournament_id, match_date, result_type, winner_id, loser_id, p1_id) "
                         "VALUES ('x2', 1, '01.01.2024', 'completed', 1002, 1003, 1004)")
            conn.execute("INSERT INTO matches (match_id, tournament_id, match_date, result_type, winner_id, loser_id) "
                         "VALUES ('x3', 1, '01.01.2024', 'completed', 1002, NULL)")
            conn.execute("INSERT INTO players (player_id, name, birth_year) VALUES (2001, 'Player 1001', "
                         "(SELECT birth_year FROM players WHERE player_id=1001))")
            conn.execute("INSERT INTO matches (match_id, tournament_id, match_date, result_type, winner_id, loser_id, p1_id) "
                         "VALUES ('x4', 999, '01.01.2024', 'completed', 2001, 1010, 2001)")
            r = identity_check.checks(conn)
            conn.close()
        self.assertEqual(len(r["self_match"]), 1)
        self.assertEqual(len(r["p1_not_a_side"]), 1)
        self.assertEqual(len(r["missing_side"]), 1)
        self.assertEqual([row[2:] for row in r["same_name_birth"]], [[1001, 2001]])  # name match ignores case/İ


class Backtest(unittest.TestCase):
    def test_overrides_restore_and_recompute(self):
        before = (build_ratings.KAPPA, dict(build_ratings.TIER_MULT), build_ratings.Q)
        old = backtest.apply({"KAPPA": 2.0, "TIER_BASE": 2.6, "SCALE": 380.0})
        self.assertEqual(build_ratings.KAPPA, 2.0)
        self.assertAlmostEqual(build_ratings.TIER_MULT["hs"], 2.6)
        self.assertAlmostEqual(build_ratings.Q, before[2] / 2)
        backtest.apply(old)
        self.assertEqual((build_ratings.KAPPA, build_ratings.TIER_MULT, build_ratings.Q), before)
        with self.assertRaises(SystemExit):
            backtest.apply({"NOT_A_CONSTANT": 1})


if __name__ == "__main__":
    unittest.main()
