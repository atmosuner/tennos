"""Chronology and score parity for the rolling Estimated Elo backtest."""
from contextlib import closing
from dataclasses import replace
from datetime import date
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from _util import WORK
import backtest_estimated_elo as bt
import estimated_elo as ee
from test_elo_confidence import tiny_db


def pair(md, win=1, done=True, share=.6):
    return [(win, 3-win, md, done, 1, .5, share),
            (3-win, win, md, done, 0, .5, 1-share)]


def rolling(rows):
    return bt.walk(rows, [(1800, 1800)] * (len(rows)//2), ee.PAIRED_V1, ee.ESTIMATED_V1,
                   date(2026, 1, 1).toordinal(), bt.END)


class Rolling(unittest.TestCase):
    def test_combined_uses_only_validation_for_scaling_and_can_preserve_fallback(self):
        row = bt.Forecast(bt.END-183, .70, .75, .65, .5, .5, 2, False, False)
        train = [row] * 3 + [replace(row, paired=.25), replace(row, eligible=1)]
        test = [replace(row, day=bt.END), replace(row, day=bt.END, eligible=1)]
        t, pred = bt.forecasts(train+test, "paired", both=True, fallback_t=1.1)
        self.assertAlmostEqual(t, 1.)
        self.assertAlmostEqual(pred[0][1], .75)
        self.assertEqual(pred[1], bt.forecasts(test, "baseline", fixed=1.1)[1][1])
        changed = [replace(r, paired=.01) for r in test]
        self.assertEqual(t, bt.forecasts(train+changed, "paired", both=True, fallback_t=1.1)[0])
        self.assertRaises(ValueError, bt.combination_report, test, test[:-1])

    def test_parameter_changes_are_isolated_even_on_failure(self):
        original, margin = bt.br.ADAPTIVE, bt.br.MOV_BETA

        def check(source, model, *, engine):
            self.assertIs(engine, bt.br.COMBINED)
            self.assertEqual((engine.brk, engine.alpha, engine.beta),
                             (12.5, .8, .2))
            self.assertIs(model, ee.PAIRED_V1)
            raise RuntimeError("aborted replay")

        with patch.object(bt, "replay", check):
            self.assertRaises(RuntimeError, bt.parameter_replay, None)
        self.assertIs(bt.br.ADAPTIVE, original)
        self.assertEqual(bt.br.MOV_BETA, margin)

    def test_validation_multiplier(self):
        self.assertAlmostEqual(bt.fit_scale([.75, .75, .75, .25]), 1.)
        self.assertAlmostEqual(bt.fit_scale([.5, .5]), 1.)
        self.assertAlmostEqual(bt.fit_scale([.8, .8]), 2.)
        self.assertAlmostEqual(bt.fit_scale([.2, .2]), .5)
        self.assertRaises(ValueError, bt.fit_scale, [])

    def test_current_score_and_later_results_cannot_change_forecast(self):
        prefix = pair("31.12.2025") + pair("01.01.2026")
        a = rolling(prefix + pair("02.01.2026"))
        b = rolling(prefix + pair("02.01.2026", share=.95) + pair("04.01.2026", win=2))
        self.assertEqual(a, b[:len(a)])
        self.assertEqual(a[0].eligible, 2)
        self.assertNotEqual(a[0].baseline, a[0].individual)

    def test_same_day_prior_match_and_cold_start(self):
        first, second = rolling(pair("01.01.2026") * 2)
        self.assertEqual(first.eligible, 0)
        self.assertEqual((first.paired, first.individual), (.5, .5))
        self.assertEqual(second.eligible, 2)
        self.assertNotEqual(second.paired, first.paired)

    def test_reversing_winner_complements_prediction(self):
        prior = pair("31.12.2025")
        a = rolling(prior + pair("01.01.2026"))[0]
        b = rolling(prior + pair("01.01.2026", win=2))[0]
        for x, y in ((a.paired, b.paired), (a.individual, b.individual),
                     (a.solo_a, b.solo_b), (a.solo_b, b.solo_a)):
            self.assertAlmostEqual(x + y, 1.)

    def test_retirement_changes_idle_clock_only(self):
        prior = pair("01.01.2024")
        inactive = rolling(prior + pair("01.01.2026"))[0]
        self.assertEqual(inactive.eligible, 0)
        active, = rolling(prior + pair("01.01.2026", done=False) + pair("02.01.2026"))
        self.assertEqual(active.eligible, 2)
        without_retirement = rolling(pair("01.01.2026") + pair("02.01.2026"))[-1]
        self.assertEqual(active, without_retirement)

    def test_misaligned_data_rejected(self):
        self.assertRaises(ValueError, rolling, pair("01.01.2026") + pair("31.12.2025"))
        self.assertRaises(ValueError, rolling, pair("01.01.2026")[:1])
        wrong = pair("01.01.2026")
        wrong[0] = (*wrong[0][:5], .6, .7)
        self.assertRaises(ValueError, rolling, wrong)

    @patch.object(bt.br, "load_birth_dates", return_value={})
    def test_source_untouched_and_formula_restored(self, _):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "test.db"
            tiny_db(source, extra_walkover=True)
            with closing(sqlite3.connect(source)) as c:
                c.execute("UPDATE matches SET match_date='05.08.2026'")
                c.execute("UPDATE matches SET result_type='retirement' WHERE match_id='m1'")
                c.execute("UPDATE matches SET is_double=1 WHERE match_id='m2'")
                c.commit()
            before = source.read_bytes()
            original = bt.br.expected
            rows = bt.replay(source, ee.PAIRED_V1)
            self.assertEqual(len(rows), 238)
            combined = bt.parameter_replay(source)
            self.assertEqual(len(combined), len(rows))
            self.assertNotEqual([r.baseline for r in rows], [r.baseline for r in combined])
            self.assertEqual(source.read_bytes(), before)
            self.assertIs(original, bt.br.expected)
