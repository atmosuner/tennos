"""Offline forecast contract, independent of the private snapshot."""
from contextlib import closing
from datetime import date, timedelta
import math
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from _util import WORK
from test_elo_confidence import tiny_db
import estimated_elo as ee


def state(elo=1800, won=1, p=.5, share=None):
    return ee.State(elo, 0, 10, ((won, p, share),) * 10)


class EstimatedElo(unittest.TestCase):
    def test_signed_adjustments_and_cap(self):
        model = ee.Model((0.,) * 4, (0., 0., 0., 2.))
        self.assertEqual(model.estimate(state()), 1875)
        self.assertEqual(model.estimate(state(won=0)), 1725)
        self.assertEqual(model.estimate(state(p=1.)), 1800)
        self.assertEqual(ee.features(state(share=None))[4], 0.)
        self.assertGreater(ee.features(state(share=.7))[4], 0.)

    def test_dominant_requires_favorite_and_full_history(self):
        self.assertTrue(state(p=.95).dominant)
        self.assertFalse(state(p=.05).dominant)
        self.assertFalse(state(won=0, p=.95).dominant)
        self.assertFalse(ee.State(1800, 0, 9, state(p=.95).recent[:9]).dominant)

    def test_missing_opponent_consumes_slot_and_pair_counts_once(self):
        games = [(1, 1, 99)] + [(2, 1, 2)] * 15
        pairs, slots = ee.next_ten({1: state(), 2: state()}, games)
        self.assertEqual(slots, 20)
        self.assertEqual(len(pairs), 10)
        self.assertEqual(pairs[0].positions, (2, 1))
        self.assertEqual(pairs[-1].positions, (0, 10))

    def test_fit_learns_direction_from_results_without_identity(self):
        states = {1: state(), 2: state(won=0)}
        games = [(1, 1, 2)] * 8 + [(1, 2, 1)] * 2
        model = ee.fit([(0, states, games)])
        self.assertGreater(model.estimate(states[1]), 1800)
        self.assertLess(model.estimate(states[2]), 1800)
        self.assertEqual(model, ee.fit([(0, {1: states[2], 2: states[1]},
                                         [(d, l, w) for d, w, l in games])]))
        self.assertRaises(ValueError, ee.fit, [])

    def test_fixed_forecasts_complement_on_opposite_outcomes(self):
        states = {1: state(2000), 2: state(1700)}
        model = ee.Model((0.,), (.4,))
        counts, groups = ee.scored([(0, states, [(1, 1, 2), (2, 2, 1)])], model, model)
        self.assertEqual(counts["scored_slots"], 4)
        a, b = groups["all"][0]
        self.assertAlmostEqual(a.estimated + b.estimated, 1)
        self.assertGreater(a.estimated, a.current)
        self.assertEqual(len(groups["solo"][0]), 4)
        self.assertNotIn("full_10", groups)

    def test_individual_fit_and_scoring_hold_opponent_fixed(self):
        states = {1: state(2000), 2: state(1800, won=0)}
        part = [(0, states, [(1, 1, 2)] * 10)]
        model = ee.fit(part, individual=True)
        self.assertGreater(model.adjustment(states[1]), 0)
        self.assertLess(model.adjustment(states[2]), 0)
        _, groups = ee.scored(part, model, model, individual=True)
        self.assertEqual(len(groups["full_10"][0]), 20)
        win = groups["up"][0][0]
        loss = groups["down"][0][0]
        self.assertAlmostEqual(win.estimated, ee.probability(model.estimate(states[1]) - 1800))
        self.assertAlmostEqual(loss.estimated, ee.probability(2000 - model.estimate(states[2])))

    def test_reference_uses_margin_and_rejects_invalid_history(self):
        strong = state(p=.9, share=.95)
        close = state(p=.9, share=.55)
        self.assertAlmostEqual(ee.ESTIMATED_V1.estimate(strong), 1810.00188104)
        self.assertLess(ee.ESTIMATED_V1.estimate(close), 1800)
        self.assertRaises(ValueError, state, p=1.1)
        self.assertRaises(ValueError, ee.State, 1800, 0, 10, ())
        self.assertRaises(ValueError, ee.State, 1800, 366, 10, strong.recent)

    def test_overlapping_outcome_windows_rejected(self):
        self.assertRaises(ValueError, ee.evaluate, [(i, {}, []) for i in range(6)])

    def test_weekly_interval_and_brier(self):
        rows = [ee.Forecast(i, .5, .6, .75) for i in range(10)]
        self.assertEqual(ee.interval(rows), (round(math.log(2/3), 6),) * 2)
        self.assertEqual(ee.metrics(rows, "estimated")[1], .0625)

    @patch.object(ee.br, "load_birth_dates", return_value={})
    def test_read_only_replay_cutoffs_and_future_invariance(self, _):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.db"
            tiny_db(path, extra_walkover=True)
            first = date(2019, 1, 1)
            with closing(sqlite3.connect(path)) as c:
                c.executemany("UPDATE matches SET match_date=? WHERE match_id=?",
                              [((first + timedelta(days=8*i)).strftime("%d.%m.%Y"), f"m{i}")
                               for i in range(240)])
                c.execute("UPDATE matches SET result_type='retirement' WHERE match_id='m1'")
                c.execute("UPDATE matches SET is_double=1 WHERE match_id='m2'")
                c.commit()
                games = ee.schedule(c)
                self.assertEqual(len(games), 238)
            before = path.read_bytes()
            windows = ee.replay(path)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(windows[-1][2], [])
            for d, states, games in windows:
                self.assertTrue(all(d < day <= d + ee.HORIZON for day, _, _ in games))
                self.assertTrue(all(s.idle >= 0 for s in states.values()))
            with closing(sqlite3.connect(path)) as c:
                c.execute("UPDATE matches SET winner_id=loser_id, loser_id=winner_id WHERE match_id='m239'")
                c.commit()
            changed = ee.replay(path)
            self.assertEqual(windows[-2][1], changed[-2][1])
            self.assertNotEqual(windows[-2][2], changed[-2][2])
            self.assertEqual(ee.fit(windows[:-4]), ee.fit(changed[:-4]))
