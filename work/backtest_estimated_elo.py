"""Compare frozen Estimated Elo corrections against adaptive Elo before every match.

Historical only. Build on a scratch copy and emit aggregate scores. No refitting,
no change to either rating engine, no player output.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
from contextlib import closing, redirect_stdout
from dataclasses import dataclass
from datetime import date
import io
import math
from pathlib import Path
import sqlite3
from statistics import fmean
import tempfile
from unittest.mock import patch

import build_ratings as br
import estimated_elo as ee
import review_ratings as review


END = date(2026, 12, 12).toordinal()
TRAIN_END = date(2025, 6, 11).toordinal()


@dataclass(frozen=True)
class Forecast:
    day: int
    baseline: float
    paired: float
    individual: float
    solo_a: float
    solo_b: float
    eligible: int
    experienced: bool
    dominant: bool


class History:
    def __init__(self):
        self.recent = deque(maxlen=ee.LIMIT)
        self.last = None
        self.count = 0

    def state(self, day, rating):
        if not self.count or day - self.last > br.RANK_ACTIVE_DAYS:
            return None
        return ee.State(rating, day - self.last, self.count, tuple(self.recent))

    def update(self, day, completed, won, expected, share):
        self.last = day
        if completed:
            self.recent.append((won, expected, share))
            self.count += 1


def predict(day, ratings, histories, paired, individual):
    """Return probabilities for side A before observing either player's result."""
    ra, rb = ratings
    a, b = (h.state(day, r) for h, r in zip(histories, ratings, strict=True))

    def adjust(model, state):
        return model.adjustment(state) if state else 0.

    def p(da=0., db=0.):
        # Match the precision used for the stored adaptive history.
        return round(br.expected(ra + da, rb + db), 4)

    da, db = adjust(individual, a), adjust(individual, b)
    return Forecast(day, p(), p(adjust(paired, a), adjust(paired, b)), p(da, db),
                    p(da), p(0., db), int(a is not None) + int(b is not None),
                    all(h.count >= 10 for h in histories),
                    any(s is not None and s.dominant for s in (a, b)))


def walk(rows, ratings, paired, individual, start, end, *, on_event=None):
    """Build history in canonical rating order, including earlier same-day events."""
    history = defaultdict(History)
    previous = 0
    rows = iter(rows)
    forecasts = []
    for before in ratings:
        a, b = next(rows, None), next(rows, None)
        if (a is None or b is None or a[0] != b[1] or b[0] != a[1] or a[0] == b[0]
                or a[2:4] != b[2:4] or (a[4], b[4]) != (1, 0)):
            raise ValueError("unaligned rating history")
        day, done = br.day_ordinal(a[2]), a[3]
        if not day or not previous <= day <= end:
            raise ValueError("invalid day or out-of-order history")
        previous = day
        sides = history[a[0]], history[b[0]]
        if round(br.expected(*before), 4) != a[5]:
            raise ValueError("pre-match probability mismatch")
        if on_event is not None:
            on_event(day, bool(done), before, sides)
        if done and day >= start:
            forecasts.append(predict(day, before, sides, paired, individual))
        for h, side in zip(sides, (a, b)):
            h.update(day, done, *side[4:])
    if next(rows, None) is not None:
        raise ValueError("extra history rows")
    return forecasts


def replay(source, paired, individual=ee.ESTIMATED_V1, *, engine=br.ADAPTIVE, on_event=None):
    """Capture the exact pre-match rating pair before storage rounds Elo to 0.1."""
    if END - 548 < TRAIN_END:
        raise ValueError("evaluation overlaps training")
    with tempfile.TemporaryDirectory(prefix="estimated-rolling-") as tmp:
        db = Path(tmp).resolve() / "private.db"
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(db)) as dest:
                src.backup(dest)
        ratings = []
        original = br.expected

        def observe(a, b):
            ratings.append((a, b))
            return original(a, b)

        # One call per rated event. Never substitute a corrected expectation in Elo.
        with patch.object(br, "expected", observe), redirect_stdout(io.StringIO()):
            br.rebuild(db, engine, as_of=END)
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            rows = conn.execute("""SELECT player_id, opponent_id, match_date, completed,
                                   won, expected, game_share
                                   FROM player_rating_history ORDER BY rowid""")
            return walk(rows, ratings, paired, individual, END - 547, END, on_event=on_event)


def report(rows):
    for label, sample in (("validation", [r for r in rows if r.day <= END - 183]),
                          ("holdout", [r for r in rows if r.day > END - 183])):
        if not sample:
            raise ValueError("missing evaluation period")
        print(label, "eligible sides per match", dict(sorted(Counter(r.eligible for r in sample).items())))
        groups = {"all": sample, "both eligible": [r for r in sample if r.eligible == 2],
                  "both 10+": [r for r in sample if r.experienced],
                  "either dominant": [r for r in sample if r.dominant]}
        for name, group in groups.items():
            if len(group) < 100:
                continue
            print(name, "n loss Brier accuracy ECE | weeks delta lower upper")
            for method in ("baseline", "paired", "individual", "solo"):
                # For solo, score both orientations equally, never pick the winner.
                base, alt = [], []
                for row in group:
                    for attr in (("solo_a", "solo_b") if method == "solo" else (method,)):
                        base.append((row.day, row.baseline))
                        alt.append((row.day, getattr(row, attr)))
                metrics = review.metrics([p for _, p in alt])
                diff = review.paired(base, alt) if method != "baseline" else ()
                print(method, *(round(x, 9) for x in (*metrics, *diff)))
                if name == "all" and method != "solo":
                    print("  mean favorite probability", round(fmean(max(p, 1-p) for _, p in alt), 6))
                    if diff:
                        changes = defaultdict(list)
                        for (day, p), (_, q) in zip(base, alt, strict=True):
                            changes[date.fromordinal(day).strftime("%Y-%m")].append(
                                review.loss(q) - review.loss(p))
                        print("  monthly delta", {k: round(fmean(v), 6)
                                                   for k, v in changes.items() if len(v) >= 100})


def logit(p):
    p = max(1e-9, min(1 - 1e-9, p))
    return math.log(p / (1 - p))


def fit_scale(probs):
    """Minimize validation loss over a single multiplier of winner log odds."""
    odds = [logit(p) for p in probs]
    if not odds:
        raise ValueError("missing validation probabilities")
    lo, hi = .5, 2.
    for _ in range(45):
        t = (lo + hi) / 2
        slope = -sum(x / (1 + math.exp(t*x)) for x in odds)
        if slope == 0:
            return 1. if not any(odds) else t
        if slope < 0:
            lo = t
        else:
            hi = t
    return (lo + hi) / 2


def calibrated_report(rows):
    """Secondary diagnostic following the December 18 experiment protocol."""
    validation = [r for r in rows if r.day <= END - 183]
    test = [r for r in rows if r.day > END - 183]
    if not test:
        raise ValueError("missing test probabilities")
    print("validation-scaled holdout: model coverage T n loss Brier accuracy ECE")
    for method in ("baseline", "paired", "individual"):
        policies = ("all",) if method == "baseline" else ("all", "both", "both-scaled")
        for policy in policies:
            # "both" applies the fitted multiplier even to baseline fallback games.
            # "both-scaled" fits and applies it only where both players qualify.
            def raw(row):
                if policy != "all" and row.eligible != 2:
                    return row.baseline
                return getattr(row, method)

            t = fit_scale(raw(r) for r in validation if policy != "both-scaled" or r.eligible == 2)
            ps = [r.baseline if policy == "both-scaled" and r.eligible != 2
                  else 1 / (1 + math.exp(-t * logit(raw(r)))) for r in test]
            print(method, policy, round(t, 6), *(round(x, 9) for x in review.metrics(ps)))


def parameter_replay(source, **kwargs):
    """Run the actual Combined rating engine on a private copy."""
    return replay(source, ee.PAIRED_V1, engine=br.COMBINED, **kwargs)


def forecasts(rows, method, *, both=False, fixed=None, fallback_t=None):
    """Combine the frozen correction with one core. Fit T on validation only."""
    if fallback_t is not None and not both:
        raise ValueError("core fallback requires two eligible sides for adjustments")

    def raw(r):
        return r.baseline if both and r.eligible < 2 else getattr(r, method)

    t = fixed if fixed is not None else fit_scale(
        raw(r) for r in rows if r.day <= END - 183 and (fallback_t is None or r.eligible == 2))

    def scaled(r):
        multiplier = fallback_t if fallback_t is not None and r.eligible < 2 else t
        return 1 / (1 + math.exp(-multiplier * logit(raw(r))))

    return t, [(r.day, scaled(r)) for r in rows if r.day > END - 183]


def combination_report(original, combined):
    """Compare adding the same frozen corrections to either rating engine."""
    if not combined or any((a.day, a.eligible, a.experienced) != (b.day, b.eligible, b.experienced)
                           for a, b in zip(original, combined, strict=True)):
        raise ValueError("unaligned core replays")
    test = [r for r in combined if r.day > END - 183]
    if not test:
        raise ValueError("missing test matches")
    t_core, core = forecasts(combined, "baseline")
    print("T n loss Brier accuracy ECE | paired delta and interval against December 18 core")
    print("core", round(t_core, 6), *review.metrics([p for _, p in core]))
    for method in ("individual", "paired"):
        for both in (False, True):
            print(method, "both required" if both else "each eligible side")
            t_ref, reference = forecasts(original, method, both=both)
            t, pred = forecasts(combined, method, both=both)
            for name, multiplier, series in (("adaptive", t_ref, reference), ("December 18", t, pred)):
                print(name, round(multiplier, 6), *review.metrics([p for _, p in series]),
                      *review.paired(core, series))
            print("delta vs corrected adaptive", *review.paired(reference, pred))
            if both:
                t, protected = forecasts(combined, method, both=True, fallback_t=t_core)
                print("original calibrated fallback", round(t, 6),
                      *review.metrics([p for _, p in protected]), *review.paired(core, protected))
                continue
            _, fixed = forecasts(combined, method, fixed=t_core)
            print("unchanged core T", *review.metrics([p for _, p in fixed]),
                  *review.paired(core, fixed))
            # Use the same matches and the same fitted multiplier in every subset.
            groups = {"both eligible": lambda r: r.eligible == 2,
                      "one eligible": lambda r: r.eligible == 1,
                      "neither eligible": lambda r: r.eligible == 0,
                      "both 10+": lambda r: r.experienced,
                      "either dominant": lambda r: r.dominant}
            for label, include in groups.items():
                idx = [i for i, r in enumerate(test) if include(r)]
                if len(idx) < 100:
                    continue
                base = [core[i] for i in idx]
                alt = [pred[i] for i in idx]
                print(label, len(idx), fmean(review.loss(p) for _, p in base),
                      fmean(review.loss(p) for _, p in alt), *review.paired(base, alt))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=br.DB_PATH)
    parser.add_argument("--combined", action="store_true",
                        help="also test frozen corrections on the December 18 settings")
    args = parser.parse_args()
    if not br.BIRTH_DATES_PATH.exists():
        print("Year-only formula input. Baseline will differ from the private replay.")
    rows = replay(args.db, ee.PAIRED_V1)
    report(rows)
    calibrated_report(rows)
    if args.combined:
        combination_report(rows, parameter_replay(args.db))


if __name__ == "__main__":
    main()
