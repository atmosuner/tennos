"""Scraper parsing on a saved İ-KORT page.

tests/fixtures/ikort_match_schedule.html is a real day schedule (tournament 5803, eleme day
05.12.2026, fetched 15 Dec 2026) with every player name and profile id replaced
("OYUNCU n (KLBk)", ids 900000+n) and whitespace collapsed. It has completed matches, a
retirement, set tie-breaks, match tie-breaks and matches without a start time.

The .expected.json next to it is the parser's output when the fixture was saved. If a
parser change is intended, regenerate it (see docs/TESTING.md) and review the diff.
"""
import json
import unittest

from _util import ROOT

import build_db
import scrape_tournament_details as std

FIX = ROOT / "tests" / "fixtures"
DAY = {"dayId": "1", "dayName": "Cumartesi", "date": "05.12.2026"}


def parsed():
    return std.parse_match_schedule((FIX / "ikort_match_schedule.html").read_text(encoding="utf-8"), DAY)


class MatchSchedule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = parsed()
        cls.m = cls.r["matches"]

    def test_golden(self):
        expected = json.loads((FIX / "ikort_match_schedule.expected.json").read_text(encoding="utf-8"))
        self.assertEqual(json.loads(json.dumps(self.r)), expected)

    def test_shape(self):
        self.assertEqual(len(self.m), 62)
        self.assertTrue(all(len(x["players"]) == 2 and not x["isDouble"] for x in self.m))
        self.assertTrue(all(x["matchCode"] and x["matchCode"].startswith("M") for x in self.m))
        self.assertTrue(all(p["playerId"] and int(p["playerId"]) >= 900000 for x in self.m for p in x["players"]))

    def test_result_types(self):
        types = [x["result"]["type"] for x in self.m]
        self.assertEqual(types.count("retirement"), 1)
        self.assertEqual(types.count("completed"), 61)

    def test_winner_takes_more_sets(self):
        for x in self.m:
            if x["result"]["type"] != "completed":
                continue
            w = x["result"]["winner"]["playerId"]
            p1 = x["players"][0]["playerId"]
            sets = [(s["p1"]["games"], s["p2"]["games"]) for s in x["sets"]
                    if isinstance(s["p1"]["games"], int) and isinstance(s["p2"]["games"], int)]
            p1_sets = sum(a > b for a, b in sets)
            with self.subTest(code=x["matchCode"]):
                self.assertEqual(p1_sets > len(sets) - p1_sets, w == p1)

    def test_match_tiebreak_is_last_set(self):
        mtb = [x for x in self.m if any(s["type"] == "matchTiebreak" for s in x["sets"])]
        self.assertGreater(len(mtb), 0)
        for x in mtb:
            self.assertEqual(x["sets"][-1]["type"], "matchTiebreak")
            self.assertGreaterEqual(max(x["sets"][-1]["p1"]["games"], x["sets"][-1]["p2"]["games"]), 10)

    def test_times_and_events(self):
        self.assertTrue(any(x["startTime"] is None for x in self.m))
        for x in self.m:
            if x["startTime"]:
                self.assertRegex(x["startTime"], r"^\d{2}:\d{2}$")
            age, gender = build_db.derive_event(x["event"])
            self.assertEqual(age, 12)
            self.assertIn(gender, ("Erkek", "Kadın"))

    def test_db_conversion(self):
        uids = {build_db.match_uid("5803", DAY["dayId"], x["court"], x["matchCode"], x["rawText"]) for x in self.m}
        self.assertEqual(len(uids), len(self.m))  # stable and unique per match
        for x in self.m:
            packed = json.loads(build_db.pack_sets(x["sets"]))
            self.assertEqual(len(packed), len(x["sets"]))
            self.assertEqual(packed[-1][4], 1 if x["sets"][-1]["type"] == "matchTiebreak" else 0)


if __name__ == "__main__":
    unittest.main()
