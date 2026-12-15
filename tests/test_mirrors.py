"""The Elo / matchup / ordering logic exists in Python (build_ratings.py, serve.py) and JS
(web/dbcore.js, which the browser and the Cloudflare worker run). These tests fail when one
copy changes without the others."""
from __future__ import annotations

import json
import random
import unittest

from _util import NODE, js_const, run_node

import build_ratings as br  # noqa: E402
import serve  # noqa: E402


def close(a, b):
    return abs(float(a) - float(b)) < 1e-9


@unittest.skipUnless(NODE, "node not installed")
class ConstantsMirror(unittest.TestCase):
    def test_elo_report_constants(self):
        js = js_const("ELO_RPT")
        py = serve.ELO_RPT
        expect = {"RETIRE": br.RETIRE_WEIGHT, "MOV_BETA": br.MOV_BETA, "MOV_MEAN": br.MOV_MEAN,
                  "GAMMA": br.TIER_GAMMA, "BASE": br.TIER_BASE, "SCORE_ALPHA": br.SCORE_ALPHA,
                  "SCORE_GAMMA": br.SCORE_GAMMA, "SCORE_FLOOR": br.SCORE_FLOOR}
        for k, v in expect.items():
            self.assertTrue(close(py[k], v), f"serve.ELO_RPT[{k}]={py[k]} != build_ratings {v}")
            self.assertTrue(close(js[k], v), f"dbcore ELO_RPT.{k}={js[k]} != build_ratings {v}")
        self.assertTrue(close(js["SCALE"], br.SCALE))
        self.assertEqual(py["W"], br.TIER_WEIGHT)
        self.assertEqual({k: float(v) for k, v in js["W"].items()}, br.TIER_WEIGHT)
        self.assertEqual(set(py["SUPER"]), br.SUPER_CATEGORIES)
        self.assertEqual(set(js["SUPER"]), br.SUPER_CATEGORIES)

    def test_matchup_age_constants(self):
        js = js_const("MU_AGE")
        expect = {"ref": br.REF_AGE, "young": br.A_YOUNG, "old": br.A_OLD, "brk": br.AGE_BREAK,
                  "act_nsat": br.ACT_NSAT, "act_fmin": br.ACT_FMIN, "act_fmax": br.ACT_FMAX}
        for k, v in expect.items():
            self.assertTrue(close(serve.MU_AGE[k], v), f"serve.MU_AGE[{k}]")
            self.assertTrue(close(js[k], v), f"dbcore MU_AGE.{k}")

    def test_matchup_model_constants(self):
        js = js_const("MU")
        self.assertTrue(close(serve.MU_SCALE, br.SCALE))
        self.assertTrue(close(js["SCALE"], br.SCALE))
        self.assertTrue(close(js["START"], br.START_RATING))
        self.assertEqual(js["PROV"], serve.MU_PROVISIONAL)
        self.assertTrue(close(js["HALF"], serve.MU_HALF_LIFE))
        self.assertEqual(js["FORM_N"], serve.MU_FORM_N)
        self.assertTrue(close(js["ADJ_CAP"], serve.MU_ADJ_CAP))
        self.assertTrue(close(js["TOTAL_CAP"], serve.MU_TOTAL_CAP))
        self.assertEqual({k: [float(x) for x in v] for k, v in js["W"].items()},
                         {k: [float(x) for x in v] for k, v in serve.MU_W.items()})
        self.assertEqual([float(x) for x in js["GEXP"]], [float(x) for x in serve.MU_GEXP])
        self.assertTrue(close(js["SHARE_C"], serve.MU_SHARE_C))

    def test_day_stage_rank(self):
        js = js_const("DAY_STAGE")
        self.assertEqual(js, br.DAY_STAGE_RANK)
        self.assertEqual(serve.DAY_STAGE_RANK, br.DAY_STAGE_RANK)


STAGES = ["Eleme", "Haftasonu Grup", "Ana Tablo", "Final", "Teselli", "", None]
TIMES = ["09:00", "9:30", "10:00", "13:30", "", None, "09", "müteakip", "109:00"]
CODES = ["M1", "M5 G1 A", "M17 G2 A", "M23", "M100", "", None]


def sample_rows(n=300, seed=7):
    rnd = random.Random(seed)
    rows = []
    for i in range(n):
        rows.append({"match_id": f"{i:04x}", "match_date": rnd.choice(["08.12.2026", "09.12.2026", "10.12.2026"]),
                     "tournament_id": rnd.choice([5803, 5804]), "stage": rnd.choice(STAGES),
                     "start_time": rnd.choice(TIMES), "match_code": rnd.choice(CODES),
                     "winner_id": 1 if i % 2 else 2, "loser_id": 2 if i % 2 else 1, "p1_id": 1,
                     "event": "12 Yaş Erkek", "age_group": 12, "result_type": "completed",
                     "sets_json": None, "winner_rating": None, "loser_rating": None,
                     "tname": "T", "city": "X"})
    return rows


@unittest.skipUnless(NODE, "node not installed")
class SameDayOrderMirror(unittest.TestCase):
    """build_ratings.day_order (rating order) == serve.chrono_key == dbcore chrono (lists)."""

    def test_orders_agree(self):
        rows = sample_rows()
        py_rating = sorted(rows, key=lambda r: (br.date_key(r["match_date"]), r["tournament_id"])
                           + br.day_order(r["stage"], r["start_time"], r["match_code"]) + (r["match_id"],))
        py_serve = sorted(rows, key=lambda r: (serve.chrono_key(r), r["match_id"]))
        # dbcore playerMatches: newest first, stable sort -> reverse of chronological
        script = f"""
require('./work/web/dbcore.js');
const rows={json.dumps(rows[::-1])};
const db={{all:async(sql)=>/m\\.start_time,m\\.winner_id/.test(sql)?rows:/FROM players WHERE player_id=\\?/.test(sql)?[{{player_id:1,name:'P'}}]:[]}};
makeDbCore(db).player(1).then(r=>process.stdout.write(JSON.stringify(r.recentMatches.map(m=>m.matchId)))).catch(e=>{{console.error(e);process.exit(1)}});
"""
        js_desc = json.loads(run_node(script))
        key = lambda r: (br.date_key(r["match_date"]), r["tournament_id"]) + br.day_order(r["stage"], r["start_time"], r["match_code"])
        # ids with identical keys may legitimately differ in order; compare keys, not ids
        by_id = {r["match_id"]: r for r in rows}
        self.assertEqual([key(by_id[i]) for i in js_desc][::-1], [key(r) for r in py_rating])
        self.assertEqual([key(r) for r in py_serve], [key(r) for r in py_rating])

    def test_stage_beats_time(self):
        # an eleme match at 15:00 comes before a main-draw match at 09:00 the same day
        self.assertLess(br.day_order("Eleme", "15:00", "M40"), br.day_order("Ana Tablo", "09:00", "M1"))
        self.assertLess(br.day_order("Ana Tablo", "", "M30"), br.day_order("Teselli", "09:00", "M16"))
        self.assertLess(br.day_order("Teselli", None, "M19"), br.day_order("Teselli", None, "M23"))
        self.assertLess(br.day_order("Teselli", "09:00", "M23"), br.day_order("Teselli", "", "M19"))


if __name__ == "__main__":
    unittest.main()
