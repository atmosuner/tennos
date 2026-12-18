"""All-period diagnostic for the frozen December 18 combined Elo forecasts.

The fixed replay is descriptive. The optional annual refit uses only older
outcomes for the correction and a separate prior calendar year for scaling.
No per-player or per-match records leave memory.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import csv
from dataclasses import dataclass
from datetime import date
import math
from pathlib import Path
from statistics import fmean

import backtest_estimated_elo as bt
import estimated_elo as ee
import review_ratings as review

VALID_START = bt.END - 547
TEST_START = bt.END - 182
FIRST_REFIT = 2019


@dataclass(frozen=True, slots=True)
class Event:
    day: int
    completed: bool
    eligible: int
    adaptive: float
    core: float
    paired: float
    individual: float | None


def history(source):
    """Keep every dated rated event, even those outside the regular test."""
    adaptive = []

    def capture(day, done, before, sides):
        adaptive.append((day, done, round(bt.br.expected(*before), 4)))

    bt.replay(source, ee.PAIRED_V1, on_event=capture)
    events = []

    def combine(day, done, before, sides):
        d, completed, p = adaptive[len(events)]
        if (day, done) != (d, completed):
            raise ValueError("unaligned history")
        r = bt.predict(day, before, sides, ee.PAIRED_V1, ee.ESTIMATED_V1)
        events.append(Event(day, done, r.eligible, p, r.baseline, r.paired, r.individual))

    bt.parameter_replay(source, on_event=combine)
    if len(events) != len(adaptive) or not events:
        raise ValueError("missing matches")
    return events


@dataclass(frozen=True)
class Scaling:
    adaptive: float
    core: float
    paired: float
    eligible: float
    individual: float | None


def scales(validation):
    def fit(attr, *, both=False):
        return bt.fit_scale(getattr(r, attr) for r in validation
                            if r.completed and (not both or r.eligible == 2))
    return Scaling(fit("adaptive"), fit("core"), fit("paired"), fit("paired", both=True),
                   fit("individual") if validation[0].individual is not None else None)


def adjust(p, t):
    return 1 / (1 + math.exp(-t * bt.logit(p)))


@dataclass(frozen=True, slots=True)
class Scores:
    day: int
    completed: bool
    eligible: int
    adaptive: float
    core: float
    paired: float
    fallback: float
    individual: float | None
    raw_paired: float


def score(r, t):
    core = adjust(r.core, t.core)
    return Scores(r.day, r.completed, r.eligible, adjust(r.adaptive, t.adaptive),
                  core, adjust(r.paired, t.paired),
                  adjust(r.paired, t.eligible) if r.eligible == 2 else core,
                  adjust(r.individual, t.individual) if t.individual is not None else None,
                  r.paired)


def groups(rows):
    """Calendar periods use the full date, including earlier same-day matches."""
    periods = defaultdict(list)
    for r in rows:
        dt = date.fromordinal(r.day)
        periods["summary", "all-rated"].append(r)
        if not r.completed:
            periods["summary", "retirements"].append(r)
            continue
        periods["summary", "completed"].append(r)
        periods["coverage", ("neither", "one", "both")[r.eligible]].append(r)
        if dt.year >= 2017:
            periods["summary", "2017-onward"].append(r)
        split = ("earlier" if r.day < VALID_START else
                 "validation" if r.day < TEST_START else "holdout")
        periods["split", split].append(r)
        periods["year", str(dt.year)].append(r)
        periods["quarter", f"{dt.year}-Q{(dt.month-1)//3+1}"].append(r)
        periods["month", dt.strftime("%Y-%m")].append(r)
    return periods


def summary(kind, label, rows):
    out = dict(period=kind, label=label, matches=len(rows),
               both_eligible=sum(r.eligible == 2 for r in rows),
               one_eligible=sum(r.eligible == 1 for r in rows))
    for name in ("adaptive", "core", "paired", "fallback", "individual", "raw_paired"):
        if name == "individual" and rows[0].individual is None:
            continue
        _, loss, brier, accuracy, ece = review.metrics([getattr(r, name) for r in rows])
        for metric, value in zip(("loss", "brier", "accuracy", "ece"), (loss, brier, accuracy, ece)):
            out[f"{name}_{metric}"] = round(value, 9)
    base = [(r.day, r.core) for r in rows]
    for method in ("paired", "fallback"):
        alt = [(r.day, getattr(r, method)) for r in rows]
        if kind in ("month", "quarter"):
            out[f"{method}_delta"] = round(fmean(review.loss(q)-review.loss(p)
                                                   for (_, p), (_, q) in zip(base, alt)), 9)
            out[f"{method}_low"] = out[f"{method}_high"] = ""
        else:
            _, delta, low, high = review.paired(base, alt)
            for suffix, value in zip(("delta", "low", "high"), (delta, low, high)):
                out[f"{method}_{suffix}"] = round(value, 9)
    return out


def write_report(records, path):
    if not records:
        raise ValueError("empty history report")
    with path.open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    for r in records:
        if r["period"] not in ("month", "quarter"):
            print(r["label"], r["matches"], *(round(r[key + "_loss"], 6)
                  for key in ("adaptive", "core", "paired", "fallback", "individual") if key + "_loss" in r))


def fixed_report(events, path):
    """Freeze the earlier study's scale fit, even when replaying older years."""
    validation = [r for r in events if VALID_START <= r.day < TEST_START]
    t = scales(validation)
    print("frozen scales", t)
    periods = groups(score(r, t) for r in events)
    if not periods.get(("split", "holdout")):
        raise ValueError("missing holdout")
    write_report([summary(k, label, rows) for (k, label), rows in periods.items()], path)


def annual_models(windows):
    """Expanding fit. Keep the entire preceding year free for calibration."""
    models = {}
    for year in range(FIRST_REFIT, date.fromordinal(bt.END).year + 1):
        cutoff = date(year - 1, 1, 1).toordinal()
        training = [w for w in windows if w[0] + ee.HORIZON < cutoff]
        if not training:
            raise ValueError("no completed training window before calibration")
        models[year] = ee.fit(training)
    return models


def fold_scores(year, events):
    """Fit calibration in Y-1, then use a single frozen scale during Y."""
    start = date(year-1, 1, 1).toordinal()
    split = date(year, 1, 1).toordinal()
    stop = date(year+1, 1, 1).toordinal()
    if any(not start <= r.day < stop or not r.completed for r in events):
        raise ValueError("unexpected annual fold data")
    calibration = [r for r in events if r.day < split]
    test = [r for r in events if r.day >= split]
    if not calibration or not test:
        raise ValueError("incomplete annual fold")
    t = scales(calibration)
    return [score(r, t) for r in test]


def forward_report(source, events, models, path):
    """Hold core settings fixed. Re-estimate paired weights before each year."""
    folds = defaultdict(list)
    it = iter(events)

    def annual(day, done, before, sides):
        event = next(it)
        if (event.day, event.completed) != (day, done):
            raise ValueError("annual replay order mismatch")
        if not done:
            return
        year = date.fromordinal(day).year
        # Each match can score one forecast year and calibrate the following year.
        for target in (year, year+1):
            if target not in models:
                continue
            model = models[target]
            a, b = (h.state(day, r) for h, r in zip(sides, before))
            da = model.adjustment(a) if a else 0.
            db = model.adjustment(b) if b else 0.
            raw = round(bt.br.expected(before[0]+da, before[1]+db), 4)
            # This check covers only the paired correction. Individual is omitted.
            folds[target].append(Event(day, True, event.eligible, event.adaptive,
                                       event.core, raw, None))

    bt.parameter_replay(source, on_event=annual)
    if next(it, None) is not None or folds.keys() != models.keys():
        raise ValueError("missing annual folds")
    scored = []
    for year in sorted(folds):
        scored.extend(fold_scores(year, folds[year]))
    expected = [r.day for r in events if r.completed and date.fromordinal(r.day).year in models]
    if [r.day for r in scored] != expected:
        raise ValueError("missing or repeated test match")
    results = []
    for (kind, label), part in groups(scored).items():
        if (kind == "summary" and label != "completed") or kind == "split":
            continue
        results.append(summary(kind, label, part))
    write_report(results, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=bt.br.DB_PATH)
    parser.add_argument("--fixed", type=Path, required=True, help="new aggregate CSV path")
    parser.add_argument("--forward", type=Path, help="also run annual refits into a new CSV")
    args = parser.parse_args()
    if args.fixed.exists() or (args.forward and (args.forward.exists() or
                                                  args.fixed.resolve() == args.forward.resolve())):
        parser.error("provide distinct new output paths")
    if not bt.br.BIRTH_DATES_PATH.exists():
        print("Year-only formula input. Private replay results will differ.")
    events = history(args.db)
    fixed_report(events, args.fixed)
    if args.forward:
        models = annual_models(ee.replay(args.db))
        forward_report(args.db, events, models, args.forward)


if __name__ == "__main__":
    main()
