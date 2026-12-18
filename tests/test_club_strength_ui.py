"""Kulüp Gücü page: list filters/order, wiring, and that it stays inside Kulüpler."""
import json
import re
import unittest

from _util import NODE, WORK, run_node

WEB = WORK / "web"
JS = WEB / "clubstrength.js"


def club(cid, shrunk, n, rank=None, city="A", active=20, grade="high", seg=None):
    mode = dict(n=n, rawMean=shrunk + 2, weightedMean=shrunk + 1, weightedShrunk=shrunk, rank=rank,
                roster=dict(active365=active), confidence=dict(grade=grade, reasons=[]))
    return dict(clubId=cid, name=f"K{cid}", city=city, modes={"learned_weighted": mode},
                segments={"Kadın": dict(n=5, weightedShrunk=seg, rawMean=seg, weightedMean=seg)} if seg else {})


@unittest.skipUnless(NODE, "node not installed")
class Select(unittest.TestCase):
    def run_select(self, q):
        data = dict(clubs=[club(1, 60, 12, 2, active=40, seg=70), club(2, 70, 11, 1, city="B"),
                           club(3, 65, 6, grade="limited", seg=50), club(4, 65, 30, 3, active=30)])
        out = run_node(f"require({json.dumps(str(JS))});const r=KxClubStrength.select("
                       f"{json.dumps(data)},{json.dumps(q)});"
                       "console.log(JSON.stringify({ids:r.rows.map(x=>x.c.clubId),sort:r.sort,segment:r.segment}))")
        return json.loads(out)

    def test_orders_and_filters(self):
        self.assertEqual(self.run_select({})["ids"], [2, 3, 4, 1])  # strength, tie -> club id
        self.assertEqual(self.run_select({"sort": "rank"})["ids"], [2, 1, 4, 3])  # unranked last
        self.assertEqual(self.run_select({"sort": "confidence"})["ids"], [1, 2, 4, 3])
        self.assertEqual(self.run_select({"city": "B"})["ids"], [2])
        self.assertEqual(self.run_select({"boutique": "1"})["ids"], [2, 4])  # n>=10, active<=35

    def test_segment_uses_segment_values_and_drops_roster_sorts(self):
        r = self.run_select({"segment": "Kadın", "sort": "rank"})
        self.assertEqual((r["ids"], r["sort"], r["segment"]), ([1, 3], "strength", "Kadın"))
        self.assertEqual(self.run_select({"segment": "x"})["segment"], "")


class Wiring(unittest.TestCase):
    def test_only_kulupler_uses_it(self):
        html = (WEB / "index.html").read_text()
        self.assertRegex(html, r'<script src="clubstrength\.js\?v=[^"]+"></script>')
        self.assertRegex(html, r'<link href="clubstrength\.css\?v=[^"]+" rel="stylesheet">')
        self.assertIn("if(r==='club_strength') return ep.club_strength();", html)
        users = {m.group(1) for m in re.finditer(r"\nasync function (\w+)\([^)]*\)\{(?:(?!\nasync function ).)*?KxClubStrength",
                                                 html, re.S)}
        self.assertEqual(users, {"clubs", "clubDetail", "route"})
        self.assertEqual(html.count("KxClubStrength"), 4)  # tabs, card, list/compare route
        for other in ("oyuncum.js", "metrics.js"):
            self.assertNotIn("KxClubStrength", (WEB / other).read_text())

    def test_serve_mirror(self):
        serve = (WORK / "serve.py").read_text()
        self.assertIn('path == "/api/club_strength"', serve)
        self.assertIn("def api_club_strength", serve)


if __name__ == "__main__":
    unittest.main()
