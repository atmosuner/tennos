"""Coverage, chronology, and aggregation in the all-period replay."""
from dataclasses import replace
from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from _util import WORK
import backtest_estimated_history as history


def event(year, p=.7):
    return history.Event(date(year, 1, 1).toordinal(), True, 2, .65, .6, p, .61)


class HistoryTest(unittest.TestCase):
    def test_periods_and_retirements(self):
        t = history.Scaling(1, 1, 1, 1, 1)
        rows = [event(2016), event(2026), replace(event(2026), completed=False)]
        parts = history.groups(history.score(r, t) for r in rows)
        self.assertEqual(len(parts["summary", "all-rated"]), 3)
        self.assertEqual(len(parts["summary", "completed"]), 2)
        self.assertEqual(len(parts["summary", "2017-onward"]), 1)
        self.assertEqual(len(parts["summary", "retirements"]), 1)
        self.assertEqual(len(parts["quarter", "2026-Q1"]), 1)
        self.assertEqual(len(parts["month", "2016-01"]), 1)

    def test_exact_core_fallback(self):
        t = history.Scaling(1, 1.08, 1.22, 1.24, 1)
        for count in (0, 1):
            actual = history.score(replace(event(2020), eligible=count), t)
            self.assertEqual(actual.core, actual.fallback)
        self.assertAlmostEqual(history.score(event(2020), t).fallback, history.adjust(.7, 1.24))

    def test_no_future_outcome_in_annual_calibration(self):
        rows = [event(2020, .6), event(2020, .4), event(2021)]
        first = history.fold_scores(2021, rows)
        changed = history.fold_scores(2021, rows+[event(2021, .01)])
        self.assertEqual(first, changed[:1])
        self.assertRaises(ValueError, history.fold_scores, 2021, rows+[event(2022)])

    def test_training_horizon_ends_before_prior_year(self):
        boundary = date(2018, 1, 1).toordinal() - history.ee.HORIZON
        windows = [(boundary-1, {}, []), (boundary, {}, [])]
        with patch.object(history.ee, "fit", side_effect=lambda x: x):
            folds = history.annual_models(windows)
        self.assertEqual(folds[2019], windows[:1])
        self.assertEqual(folds[2020], windows)

    def test_aggregate_only_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "timeline.csv"
            history.write_report([dict(period="month", label="2026-01", matches=12)], p)
            self.assertEqual(p.read_text().splitlines()[1], "month,2026-01,12")
            self.assertRaises(FileExistsError, history.write_report, [dict(period="month")], p)
