"""Kortex metric definitions (work/web/metrics.js, design reference/extract.py): confidence
levels, opponent bands, upsets, close/dominant scores, period windows, Turkish number format.
Also checks that oyuncum.js is wired into index.html."""
from __future__ import annotations

import base64
import json
import unittest
from pathlib import Path

from _util import NODE, WORK, run_node

METRICS = (WORK / "web" / "metrics.js").as_posix()


def km(expr: str):
    """Evaluate a JS expression with KxM in scope -> Python value."""
    out = run_node(f"require({json.dumps(METRICS)});const M=globalThis.KxM;"
                   f"process.stdout.write(JSON.stringify(({expr})))")
    return json.loads(out)


# day numbers (days since 1970-01-01): 2026-12-15 = 20802
TODAY = 20802


def row(date, won, before, after, opp, exp=0.5, score="6-4 6-4", cat="Kategori 2"):
    return {"date": date, "won": won, "expected": exp, "before": before, "after": after, "opponentId": opp,
            "opponentName": f"P{opp}", "tournamentId": 1, "tournamentName": "T", "category": cat,
            "stage": "Ana Tablo", "score": score, "ageGroup": 12}


def match(date, won, opp, orb, score="6-4 6-4"):
    return {"matchId": f"{date}{opp}", "date": date, "opponentId": opp, "won": won, "opponentRating": orb,
            "viewerRating": None, "score": score, "city": "X"}


@unittest.skipUnless(NODE, "node not installed")
class Format(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(km("[M.intTR(2021.4),M.decTR(3.46),M.sgn(274),M.sgn(-1),M.sgn(0),M.sgn(3.46,1),M.pctTR(93.2)]"),
                         ["2.021", "3,5", "+274", "−1", "±0", "+3,5", "%93"])

    def test_score_and_stage(self):
        self.assertEqual(km("[M.scoreTxt('6-4 7-6(5-3)'),M.stageTR('Haftasonu Grup')]"), ["6–4 7–6(5–3)", "Grup"])


@unittest.skipUnless(NODE, "node not installed")
class Definitions(unittest.TestCase):
    def test_confidence(self):
        got = km("[[4],[5],[9],[10],[29],[30],[30,90],[30,null,false]].map(a=>M.conf(...a).key)")
        self.assertEqual(got, ["yetersiz", "dusuk", "dusuk", "orta", "orta", "yuksek", "dusuk", "dusuk"])

    def test_closeness(self):
        got = km("['6-4 3-6 10-8','7-6 6-2','6-3 6-1','6-4 6-2','',null].map(M.closeness)")
        self.assertEqual(got, ["close", "close", "dom", "", None, None])
        # short sets to 4: a 2-game margin is already dominant; 4-3 is close; 5-3 counts as short
        got = km("['4-2 4-1','2-4 1-4','4-1 5-3','4-2 4-3','4-2 3-4 10-6','6-4 4-2'].map(M.closeness)")
        self.assertEqual(got, ["dom", "dom", "dom", "close", "close", ""])

    def test_tiebreaks(self):
        cases = {
            "7-6 6-4": [["set", True]],
            "6-7 6-4 10-8": [["set", False], ["match", True]],
            "4-2 3-5 4-7": [["match", False]],          # 7-point match tie-break after short sets
            "5-4 2-4 7-5": [["set", True], ["match", True]],
            "6-4 4-6 7-5": [],                          # a full third set, not a tie-break
            "6-4 4-6 7-6": [["set", True]],
            "2-6 6-3 13-11": [["match", True]],
            "4-5 4-2": [["set", False]],
            "6-5 6-4": [],                              # 6-5 is not a finished tie-break set
            "": [],
        }
        got = km("(" + json.dumps(list(cases)) + ").map(s=>M.tiebreaks(s).map(t=>[t.kind,t.won]))")
        self.assertEqual(got, list(cases.values()))
        st = km("M.tbStats([{d:5,score:'7-6 6-7 10-4'},{d:9,score:'4-5 4-2'},{d:2,score:'7-6 6-1'}],3)")
        self.assertEqual(st, {"set": [1, 2], "match": [1, 0]})

    def test_klasman_rank(self):
        self.assertEqual(km("M.klasmanRank(31,[40,31,31,20,50])"), {"rank": 3, "total": 5})

    def test_name_i_repair(self):
        # NEHIR is mostly written NEHİR in the data -> "Nehir"; YILMAZ/IRMAK keep ı; ties keep ı
        expr = ("(()=>{const W=new Map(Object.entries({NEHIR:42,'NEHİR':300,YILMAZ:518,'YİLMAZ':4,"
                "IRMAK:163,'YIĞIT':63,'YİĞİT':355,ARIN:5,'ARİN':5}));M.setNameFix(M.nameFixMap(W));"
                "const r=['NEHIR YILMAZ','IRMAK ARIN','YIĞIT ÇINAR','Nehır Aydoğan','TED TENİS ESKRİM DAĞCILIK'].map(M.titleTR);"
                "M.setNameFix(new Map());return r;})()")
        self.assertEqual(km(expr), ["Nehir Yılmaz", "Irmak Arın", "Yiğit Çınar", "Nehir Aydoğan",
                                    "TED Tenis Eskrim Dağcılık"])

    def test_klasman_simulator(self):
        # best-6 rule: full slots replace the lowest (2); a result not above it changes nothing
        self.assertEqual(km("M.simNew(31,[7,7,6,6,3,2],2+9)"), 40)
        self.assertEqual(km("M.simNew(31,[7,7,6,6,3,2],2)"), 31)
        self.assertEqual(km("M.simNew(31,[7,7,6,6,3,2],1+6)"), 36)
        self.assertEqual(km("M.simNew(20,[7,7,6],5)"), 25)  # free slot: added
        j = {"rows": [
            {"type": "header", "cells": ["Klasman Puan Detayları"]},
            {"type": "header", "cells": ["Haftasonu Turnuvaları Puanları"]},
            {"type": "data", "cells": ["", "26-11-2026 (48)", "12 Yaş Haftasonu Turnuvası", "K", "Haftasonu-A", "7", "0"], "counted": True},
            {"type": "data", "cells": ["", "03-09-2026 (36)", "12 Yaş Haftasonu Turnuvası", "K", "Haftasonu-A", "0", "0"], "counted": False},
            {"type": "header", "cells": ["Kendi Yaş Grubu Puanları"]},
            {"type": "data", "cells": ["", "19-01-2026 (04)", "12 Yaş Kış Kupası", "K", "Kategori 1", "2", "0"], "counted": True},
            {"type": "header", "cells": ["Çift Yaş Grubu Puanları"]},
            {"type": "data", "cells": ["", "19-01-2026 (04)", "Çift", "K", "Kategori 1", "5", "0"], "counted": True},
        ]}
        d = km("M.simDetail(%s)" % json.dumps(j))
        self.assertEqual([(x["pts"], x["counted"], x["wk"]) for x in d], [(7, True, "48"), (0, False, "36"), (2, True, "04")])
        self.assertEqual(d[0]["day"], km("M.dayOf('26.11.2026')"))

    def test_window_bands_upsets(self):
        rows = [row("01.06.2026", 1, 1800, 1810, 1),               # outside the 3-month window
                row("01.11.2026", 1, 1810, 1840, 2, exp=0.3),      # opp +100 -> strong band, upset
                row("02.11.2026", 0, 1840, 1835, 3, exp=0.6),      # opp -100 -> weak band
                row("03.11.2026", 1, 1835, 1845, 4, exp=0.5, score="6-4 4-6 10-7"),  # opp +40 -> even, close
                row("04.11.2026", 1, 1845, 1850, 5, exp=0.5)]      # no opponent rating -> no band
        ms = [match("01.06.2026", True, 1, 1700), match("01.11.2026", True, 2, 1910),
              match("02.11.2026", False, 3, 1740), match("03.11.2026", True, 4, 1875),
              match("04.11.2026", True, 5, None)]
        w = km(f"(()=>{{const G=M.buildGames({json.dumps(rows)},{json.dumps(ms)});"
               f"const w=M.windowStats(G,3,{TODAY},1900);delete w.games;return w}})()")
        self.assertEqual(w["n"], 4)
        self.assertEqual((w["w"], w["l"]), (3, 1))
        self.assertEqual(w["bands"], {"g": [1, 0], "d": [1, 0], "z": [0, 1]})
        self.assertEqual(w["upsets"], 1)
        self.assertEqual(w["close"], [1, 0])
        self.assertEqual(w["from"], 1810)                 # rating at the window start
        self.assertEqual(w["delta"], 90)                  # displayed Elo (adj) replaces the end value
        self.assertAlmostEqual(w["xa"], 1.1)              # 3 wins - 1.9 expected
        self.assertEqual(w["oppavg"], round((1910 + 1740 + 1875) / 3))

    def test_form_and_since(self):
        rows = [row(f"{d:02d}.12.2026", d % 2, 1800 + d, 1801 + d, d) for d in range(1, 13)]
        f = km(f"M.form(M.buildGames({json.dumps(rows)},[]),10)")
        self.assertEqual((f["n"], f["w"], f["l"]), (10, 5, 5))
        s = km(f"(()=>{{const s=M.sinceVisit(M.buildGames({json.dumps(rows)},[]),{TODAY - 6},1900);delete s.games;return s}})()")
        self.assertEqual(s["n"], 3)                       # 13, 14, 15 Dec only exist up to 12 -> days 10..12
        self.assertEqual(s["elo"], 1900 - (1800 + 10))


@unittest.skipUnless(NODE, "node not installed")
class AiPromptConf(unittest.TestCase):
    """aiprompt.js (runs in the worker without metrics.js) mirrors the A-00 confidence rule."""

    def test_same_as_kxm_conf(self):
        ai = (WORK / "web" / "aiprompt.js").as_posix()
        out = run_node(f"require({json.dumps(METRICS)});require({json.dumps(ai)});"
                       "const K={yetersiz:'yetersiz veri',dusuk:'düşük',orta:'orta',yuksek:'yüksek'},bad=[];"
                       "for(const n of [0,4,5,9,10,29,30,80])for(const rd of [null,60,86])"
                       "{if(K[KxM.conf(n,rd).key]!==KxAiPrompt.confLabel(n,rd))bad.push([n,rd]);}"
                       "process.stdout.write(JSON.stringify(bad))")
        self.assertEqual(json.loads(out), [])


@unittest.skipUnless(NODE, "node not installed")
class FollowCode(unittest.TestCase):
    """Takip move code: short K2 form round-trips, links and the older KX1 form are read."""

    F = "[{id:178873,role:'mine'},{id:165272,role:'team'},{id:167002,role:'other'}]"

    def test_round_trip(self):
        c = km(f"M.packFollows({self.F})")
        self.assertEqual(c, "K2-3u0pB-3jiwT-3kuy")
        want = [{"id": 178873, "r": "mine"}, {"id": 165272, "r": "team"}, {"id": 167002, "r": "other"}]
        self.assertEqual(km(f"M.unpackFollows({json.dumps(c)})"), want)
        self.assertEqual(km(f"M.unpackFollows('https://x.io/tennos/#/takip?k={c}')"), want)
        self.assertEqual(km(f"M.unpackFollows(' {c} \\n')"), want)

    def test_rejects(self):
        for bad in ("", "abc", "K2-", "K2-!!", "K2-3u0pX"):
            self.assertIsNone(km(f"M.unpackFollows({json.dumps(bad)})"), bad)

    def test_old_kx1(self):
        old = "KX1." + base64.b64encode(json.dumps([[178873, "Cihangir Üner", 2015, 1], [165272, "A", 0, 2]]).encode()).decode()
        self.assertEqual(km(f"M.unpackFollows({json.dumps(old)})"),
                         [{"id": 178873, "name": "Cihangir Üner", "by": 2015, "r": "mine"},
                          {"id": 165272, "name": "A", "by": None, "r": "team"}])


@unittest.skipUnless(NODE, "node not installed")
class OyuncumScript(unittest.TestCase):
    """oyuncum.js parses, is loaded after metrics.js, and its routes are wired."""

    def test_wired(self):
        web = Path(__file__).resolve().parent.parent / "work" / "web"
        run_node("new Function(require('fs').readFileSync(%s,'utf8'))" % json.dumps(str(web / "oyuncum.js")))
        html = (web / "index.html").read_text(encoding="utf-8")
        self.assertLess(html.index('src="metrics.js?v='), html.index('src="oyuncum.js?v='))
        for r in ("'oyuncum'", "'takip'"):
            self.assertIn("parts[0]===%s" % r, html)
        self.assertIn('href="#/oyuncum"', html)
        self.assertIn('href="#/takip"', html)

if __name__ == "__main__":
    unittest.main()
