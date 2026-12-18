"""Player experience classification (work/player_experience.py, docs/PLAYER_EXPERIENCE.md):
boundaries, invalid counts, the completed-match definition, no inactivity decay, the
11-segment research bands, the metrics.js mirror and the UI wiring."""
from __future__ import annotations

import json
import random
import re
import unittest

from _util import NODE, WORK, run_node

import player_experience as px  # noqa: E402

METRICS = (WORK / "web" / "metrics.js").as_posix()
INDEX = WORK / "web" / "index.html"

ALL_RESULT_TYPES = ("completed", "retirement", "walkover", "doubleWalkover", "bye",
                    "placeholder", "scheduled", "unknown", None, "")


class Levels(unittest.TestCase):
    def test_boundaries(self):
        cases = {0: "beginner", 4: "beginner", 5: "developing", 9: "developing",
                 10: "intermediate", 19: "intermediate", 20: "established", 29: "established",
                 30: "experienced", 49: "experienced", 50: "highly_experienced",
                 500: "highly_experienced"}
        for n, key in cases.items():
            self.assertEqual(px.level(n)[0], key, n)

    def test_labels(self):
        self.assertEqual([px.level(n)[1] for n in (0, 5, 10, 20, 30, 50)],
                         ["Başlangıç", "Gelişen", "Orta deneyimli", "Yerleşen", "Deneyimli",
                          "Çok deneyimli"])

    def test_levels_table(self):
        mins = [lo for lo, _, _ in px.LEVELS]
        self.assertEqual(mins, sorted(mins, reverse=True))
        self.assertEqual(mins[-1], 0)
        self.assertEqual(len({k for _, k, _ in px.LEVELS}), len(px.LEVELS))

    def test_missing_or_invalid(self):
        for bad in (None, -1, -0.5, 1.5, float("nan"), float("inf"), float("-inf"), "12",
                    True, False, [3], object()):
            self.assertEqual(px.level(bad), px.UNAVAILABLE, repr(bad))
            self.assertIsNone(px.normalize_count(bad))
            self.assertIsNone(px.research_band(bad))
        self.assertEqual(px.level(20.0)[0], "established")  # integral float is fine

    def test_monotone(self):
        order = [k for _, k, _ in reversed(px.LEVELS)]
        prev = 0
        for n in range(0, 300):
            i = order.index(px.level(n)[0])
            self.assertGreaterEqual(i, prev)
            prev = i


class CompletedCount(unittest.TestCase):
    def test_only_completed_counts(self):
        self.assertEqual(px.completed_count(ALL_RESULT_TYPES), 1)
        for t in ALL_RESULT_TYPES[1:]:
            self.assertEqual(px.completed_count([t] * 7), 0, t)

    def test_excluded_types_do_not_lift_level(self):
        history = ["completed"] * 19 + ["walkover", "bye", "retirement", "doubleWalkover",
                                        "placeholder", "unknown"] * 5
        self.assertEqual(px.level(px.completed_count(history))[0], "intermediate")
        self.assertEqual(px.level(px.completed_count(history + ["completed"]))[0], "established")

    def test_no_inactivity_decay(self):
        # The classification takes no date: a long break leaves the count, and so the level,
        # unchanged. Only new completed matches move it, and only upward.
        played = ["completed"] * 30
        before = px.level(px.completed_count(played))
        years_later = px.level(px.completed_count(played))  # nothing new after a 3-year gap
        self.assertEqual(before, years_later)
        self.assertEqual(before[0], "experienced")
        n_prev, lv_prev = 0, 0
        order = [k for _, k, _ in reversed(px.LEVELS)]
        for t in random.Random(3).choices(ALL_RESULT_TYPES, k=400):
            played.append(t)
            n = px.completed_count(played)
            self.assertGreaterEqual(n, n_prev)
            lv = order.index(px.level(n)[0])
            self.assertGreaterEqual(lv, lv_prev)
            n_prev, lv_prev = n, lv


class ResearchBands(unittest.TestCase):
    def test_eleven_segments(self):
        self.assertEqual(len(px.RESEARCH_BOUNDS), 11)
        self.assertEqual(len(px.RESEARCH_LABELS), 11)
        got = [px.research_band(n) for n in (0, 1, 4, 5, 9, 10, 19, 20, 29, 30, 49, 50, 74, 75,
                                              99, 100, 149, 150, 249, 250, 10_000)]
        self.assertEqual(got, ["0", "1-4", "1-4", "5-9", "5-9", "10-19", "10-19", "20-29",
                               "20-29", "30-49", "30-49", "50-74", "50-74", "75-99", "75-99",
                               "100-149", "100-149", "150-249", "150-249", "250+", "250+"])

    def test_user_levels_align_with_research_bands(self):
        # every user-facing threshold is a research band boundary
        for lo, _, _ in px.LEVELS:
            self.assertIn(lo, px.RESEARCH_BOUNDS)


@unittest.skipUnless(NODE, "node not installed")
class Mirror(unittest.TestCase):
    def km(self, expr):
        out = run_node(f"require({json.dumps(METRICS)});const M=globalThis.KxM;"
                       f"process.stdout.write(JSON.stringify(({expr})))")
        return json.loads(out)

    def test_constants(self):
        c = self.km("M.EXPERIENCE")
        self.assertEqual(c["VERSION"], px.EXPERIENCE_VERSION)
        self.assertEqual(c["COUNTED"], list(px.COUNTED_RESULT_TYPES))
        self.assertEqual([tuple(x) for x in c["LEVELS"]], list(px.LEVELS))
        self.assertEqual(tuple(c["UNAVAILABLE"]), px.UNAVAILABLE)
        self.assertEqual(tuple(c["BANDS"]), px.RESEARCH_BOUNDS)
        self.assertEqual(tuple(c["BAND_LABELS"]), px.RESEARCH_LABELS)

    def test_same_outputs(self):
        ns = list(range(0, 260)) + [1000]
        js = self.km(f"{json.dumps(ns)}.map(n=>[M.experience(n).level,M.experience(n).label,"
                     f"M.experienceBand(n)])")
        self.assertEqual(js, [[*px.level(n), px.research_band(n)] for n in ns])

    def test_invalid_inputs(self):
        js = self.km("[null,undefined,-1,1.5,NaN,Infinity,'12',true,[3]].map(n=>"
                     "[M.experience(n).level,M.experience(n).n,M.experienceBand(n)])")
        for level, n, band in js:
            self.assertEqual((level, n, band), (px.UNAVAILABLE[0], None, None))

    def test_completed_count(self):
        types = [t for t in ALL_RESULT_TYPES if t is not None]
        rnd = random.Random(5)
        seq = rnd.choices(types, k=300)
        objs = [{"resultType": t} for t in seq[:100]] + [{"result_type": t} for t in seq[100:200]] + seq[200:]
        self.assertEqual(self.km(f"M.completedCount({json.dumps(objs)})"), px.completed_count(seq))
        self.assertEqual(self.km("M.completedCount(null)"), 0)


class UiWiring(unittest.TestCase):
    html = INDEX.read_text(encoding="utf-8")

    def test_thresholds_only_in_source_of_truth(self):
        # labels live in metrics.js (mirror of player_experience.py), never hard-coded in the page
        for _, _, label in px.LEVELS:
            if label == "Başlangıç":  # also used as plain Turkish elsewhere ("başlangıç puanı")
                continue
            self.assertNotIn(label, self.html, label)

    def test_profile_and_report_use_completed_matches(self):
        self.assertIn("expChip(KxM.completedCount(allMatches))", self.html)
        self.assertEqual(len(re.findall(r"expLine\(all\.filter\(r=>!r\.retired\)\.length,", self.html)), 2)

    def test_tooltip_semantics(self):
        start = self.html.index("function expTip")
        tip = self.html[start:self.html.index("\nfunction ", start + 1)]
        for phrase in ("tamamlanmış maç", "tüm tenis deneyimini veya seviyesini göstermez",
                       "Hükmen, bye", "deneyimi düşürmez", "Elo (oyun gücü) ve reyting güveninden ayrıdır"):
            self.assertIn(phrase, tip)


if __name__ == "__main__":
    unittest.main()
