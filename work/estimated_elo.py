"""Paired forecast used by Combined Elo and offline research on private copies.

No player exports. The prediction target is the next ten completed singles
within 183 days, against opponents also rated at the common forecast origin.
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
import random
import sqlite3
import tempfile

import build_ratings as br

HORIZON = 183
LIMIT = 10
VALIDATION = 2
Q = math.log(10) / br.SCALE


@dataclass(frozen=True, slots=True)
class State:
    elo: float
    idle: int
    count: int
    # Completed matches only, oldest first. (Result, pre-match win chance, game share)
    recent: tuple[tuple[int, float, float | None], ...]

    def __post_init__(self):
        if (not math.isfinite(self.elo) or not 0 <= self.idle <= br.RANK_ACTIVE_DAYS
                or self.count < 1 or len(self.recent) != min(self.count, LIMIT)):
            raise ValueError("require an active rated player and completed history")
        if any(w not in (0, 1) or not 0 <= p <= 1 or (s is not None and not 0 <= s <= 1)
               for w, p, s in self.recent):
            raise ValueError("invalid match evidence")

    @property
    def dominant(self):
        return (len(self.recent) == LIMIT and sum(w for w, _, _ in self.recent) >= 9
                and math.fsum(p for _, p, _ in self.recent) >= 9)


def _snapshot(db, cutoff):
    """Use the actual displayed adaptive Elo projected to this date by the formula."""
    with redirect_stdout(io.StringIO()):
        br.rebuild(db, br.ADAPTIVE, as_of=cutoff)
    recent = defaultdict(lambda: deque(maxlen=LIMIT))
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
        for pid, result, prob, share in conn.execute("""
                SELECT player_id, won, expected, game_share
                FROM player_rating_history WHERE completed = 1 ORDER BY rowid"""):
            recent[pid].append((result, prob, share))
        states = {}
        for pid, rating, md, n in conn.execute("""
                SELECT player_id, coalesce(adj_rating,rating), last_match_date, wins+losses
                FROM player_ratings"""):
            idle = cutoff - br.day_ordinal(md)
            if idle < 0 or len(recent[pid]) != min(LIMIT, n):
                raise ValueError("snapshot history inconsistent with cutoff")
            if idle <= br.RANK_ACTIVE_DAYS and n:
                states[pid] = State(rating, idle, n, tuple(recent[pid]))
    return states


def schedule(conn):
    """Only outcomes and ordering fields. Future ratings never enter the forecast."""
    games = []
    for md, tid, stage, time, code, mid, w, l in conn.execute("""
            SELECT match_date,tournament_id,stage,start_time,match_code,match_id,winner_id,loser_id
            FROM matches WHERE result_type='completed' AND coalesce(is_double,0)=0
              AND winner_id IS NOT NULL AND loser_id IS NOT NULL"""):
        day = br.day_ordinal(md)
        if day and w != l:
            games.append((day, tid or 0, br.day_order(stage, time, code), mid, w, l))
    return [(d, w, l) for d, _, _, _, w, l in sorted(games)]


def replay(source, *, progress=None):
    """Non-overlapping outcome windows. Leave at least a year of initial history."""
    with tempfile.TemporaryDirectory(prefix="estimated-elo-") as tmp:
        db = Path(tmp).resolve() / "private.db"
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src:
            games = schedule(src)
            if not games:
                raise ValueError("no dated completed singles")
            start, end = games[0][0], games[-1][0]
            origins = list(reversed(range(end, start + 364, -HORIZON)))
            if len(origins) < VALIDATION + 3:
                raise ValueError("need training, validation and holdout windows")
            with closing(sqlite3.connect(db)) as dest:
                src.backup(dest)
        windows = []
        pos = 0
        for cutoff in origins:
            states = _snapshot(db, cutoff)
            while pos < len(games) and games[pos][0] <= cutoff:
                pos += 1
            stop = pos
            while stop < len(games) and games[stop][0] <= cutoff + HORIZON:
                stop += 1
            windows.append((cutoff, states, games[pos:stop]))
            pos = stop
            if progress:
                progress(date.fromordinal(cutoff), len(states), stop)
        return windows


# Fixed before scoring. A unit coefficient is in log odds, converted to Elo via Q.
FEATURES = ("rating", "inactivity", "experience", "results", "margin",
            "recent_change", "against_favorites", "as_favorite")
RIDGE = 200.0
CAP = 75.0


def features(s):
    """Use evidence as it stood at the origin, including losses and missing scores."""
    results = margin = trend = under = favorite = 0.0
    for i, (won, p, share) in enumerate(reversed(s.recent)):
        residual = won - p
        results += residual
        trend += residual * (1 if i < 5 else -1)
        if p < .5:
            under += residual
        if p >= .9:
            favorite += residual
        if share is not None:
            # Approximate game-share expectation at a flatter scale than match odds.
            a, b = p ** (br.SCALE / 400), (1 - p) ** (br.SCALE / 400)
            margin += share - a / (a + b)
    return ((s.elo - 1800) / 400, math.log1p(s.idle / 30), math.log1p(s.count / 10),
            results / 2, margin, trend / 2, under, favorite)


@dataclass(frozen=True, slots=True)
class Pair:
    day: int
    winner: int
    loser: int
    # Zero means this side has already used its ten slots.
    positions: tuple[int, int]


def next_ten(states, games):
    """Consume slots before checking eligibility. Never replace a missing opponent."""
    positions = Counter()
    pairs = []
    slots = 0
    for day, w, l in games:
        positions[w] += 1
        positions[l] += 1
        a, b = (positions[p] if p in states and positions[p] <= LIMIT else 0 for p in (w, l))
        slots += bool(a) + bool(b)
        if (a or b) and w in states and l in states:
            pairs.append(Pair(day, w, l, (a, b)))
    return pairs, slots


@dataclass(frozen=True)
class Model:
    center: tuple[float, ...]
    weights: tuple[float, ...]
    intercept: float = 0.

    def adjustment(self, state):
        x = features(state)
        logit = self.intercept + sum(w * (x[i] - self.center[i]) for i, w in enumerate(self.weights))
        delta = logit / Q
        return max(-CAP, min(CAP, delta))

    def estimate(self, state):
        return state.elo + self.adjustment(state)


# Frozen offline reference for the original Dec 17 release. Coefficients in
# FEATURES order, trained through 2025-06-11. Used by the separate rolling test.
ESTIMATED_V1 = Model(
    center=(0.,) * len(FEATURES),
    weights=(-.06611111408871755, -.07227882088864242, .03912398583691995,
             -.3236325329189711, .19128848434687767, -.025234518637425388,
             .017462394300485393, -.08281511302945635),
    intercept=-.0638237562446386,
)


# Paired fixed-origin comparator from the same 16 training windows.
PAIRED_V1 = Model(
    center=(0.07865686749778236, 0.7979515565706489, 1.4665665861153123, 0.026004031080476334,
            0.052999759596662845, -0.02570441929203416, -0.006459522370249609, 0.016425462595875302),
    weights=(-0.5951176623059985, -0.11301677624353947, 0.011359072465838267, -0.2841955803257764,
            0.18387628210879284, -0.01511280578408671, 0.013206446839705973, -0.05942206254213379),
)


CORE_T = 1.0770759247721244
PAIRED_T = 1.2177153227832704


def forecast_config():
    """One frozen set of parameters for Python, D1 and the SQLite fallback."""
    return dict(center=list(PAIRED_V1.center), weights=list(PAIRED_V1.weights),
                cap=CAP, limit=LIMIT, activeDays=br.RANK_ACTIVE_DAYS,
                coreT=CORE_T, pairedT=PAIRED_T)


def correction(history, day, rating):
    completed = [r for r in history if r["completed"] and r["day"]]
    last = next((r["day"] for r in reversed(history) if r["day"]), None)
    if not completed or not 0 <= day - last <= br.RANK_ACTIVE_DAYS:
        return None
    recent = tuple((r["won"], r["expected"], r["share"]) for r in completed[-LIMIT:])
    return PAIRED_V1.adjustment(State(rating, day - last, len(completed), recent))


def forecast(ra, rb, da, db):
    """Apply the selected validation scale after the replay's four-place rounding."""
    def calibrated(a, b, scale):
        p = max(1e-9, min(1 - 1e-9, round(br.expected(a, b), 4)))
        return 1 / (1 + math.exp(-scale * math.log(p / (1 - p))))

    return dict(p=calibrated(ra + (da or 0), rb + (db or 0), PAIRED_T),
                pElo=calibrated(ra, rb, CORE_T), combined=True,
                eligible=int(da is not None) + int(db is not None),
                adj=dict(h2h=0, club=0, common=0, form=0), shrink=1)


def solve(matrix, rhs):
    """Solve a small positive definite ridge system by elimination."""
    n = len(rhs)
    a = [row + [b] for row, b in zip(matrix, rhs)]
    for i in range(n):
        if a[i][i] <= 0:
            raise ArithmeticError("invalid curvature")
        pivot = [v / a[i][i] for v in a[i]]
        for j in range(n):
            if i != j:
                a[j] = [v - a[j][i] * u for v, u in zip(a[j], pivot)]
        a[i] = pivot
    return [row[-1] for row in a]


def fit(windows, *, scale_only=False, individual=False):
    """Ridge logistic regression with frozen Elo difference as an offset.

    A winner-first row has likelihood sigmoid(offset + beta · (x_w - x_l)).
    The paired model counts each match once and has no identifiable intercept.
    The individual model learns one signed offset against unchanged opponents
    for each eligible side. Its intercept is identifiable on that scale.
    """
    n = 1 if scale_only else len(FEATURES)
    center = [0.] * n
    examples = []
    for _, states, games in windows:
        xs = {p: features(s)[:n] for p, s in states.items()}
        for pair in next_ten(states, games)[0]:
            w, l = pair.winner, pair.loser
            a, b = xs[w], xs[l]
            offset = Q * (states[w].elo - states[l].elo)
            if individual:
                if pair.positions[0]:
                    examples.append((offset, (1., *a)))
                if pair.positions[1]:
                    examples.append((offset, (-1., *(-v for v in b))))
            else:
                for j in range(n):
                    center[j] += a[j] + b[j]
                examples.append((offset, tuple(u - v for u, v in zip(a, b))))
    if not examples:
        raise ValueError("no eligible training matches")
    n += int(individual)
    beta = [0.] * n
    for _ in range(12):
        grad = [-RIDGE * b for b in beta]
        h = [[RIDGE * (i == j) for j in range(n)] for i in range(n)]
        for offset, x in examples:
            p = 1 / (1 + math.exp(-offset - sum(w * v for w, v in zip(beta, x))))
            v = p * (1 - p)
            for i, xi in enumerate(x):
                grad[i] += (1 - p) * xi
                hi, vi = h[i], v * xi
                for j in range(i + 1):
                    hi[j] += vi * x[j]
        for i in range(n):
            for j in range(i):
                h[j][i] = h[i][j]
        step = solve(h, grad)
        beta = [b + d for b, d in zip(beta, step)]
        if max(map(abs, step)) < 1e-7:
            if individual:
                return Model(tuple(center), tuple(beta[1:]), beta[0])
            return Model(tuple(c / (2 * len(examples)) for c in center), tuple(beta))
    raise ArithmeticError("fit did not converge")


def probability(gap):
    return 1 / (1 + math.exp(-Q * gap))


@dataclass(frozen=True, slots=True)
class Forecast:
    week: int
    current: float
    scale: float
    estimated: float
    focal: int | None = None


def scored(windows, model, scale, *, individual=False):
    groups = defaultdict(list)
    players = defaultdict(set)
    counts = Counter()
    for _, states, games in windows:
        pairs, slots = next_ten(states, games)
        counts.update(games=len(games), slots=slots, matches=len(pairs), origins=1)
        delta = {p: model.adjustment(s) for p, s in states.items()}
        simple = {p: scale.adjustment(s) for p, s in states.items()}
        observed = Counter(p for pair in pairs for p, k in
                           zip((pair.winner, pair.loser), pair.positions) if k)
        for pair in pairs:
            w, l = pair.winner, pair.loser
            base = states[w].elo - states[l].elo
            current = probability(base)
            if not individual:
                row = Forecast(pair.day // 7, current, probability(base + simple[w] - simple[l]),
                               probability(base + delta[w] - delta[l]))
                groups["all"].append(row)
                players["all"].update((w, l))
            for pid, k, sign in zip((w, l), pair.positions, (1, -1)):
                if not k:
                    continue
                counts["scored_slots"] += 1
                # Solo uses the opponent's original Elo. The sign converts back to
                # the winner probability so a loss contributes -log(1-p_focal).
                solo = Forecast(pair.day // 7, current, probability(base + sign * simple[pid]),
                                probability(base + sign * delta[pid]), pid)
                groups["solo"].append(solo)
                players["solo"].add(pid)
                if not individual:
                    continue
                labels = ["first_5" if k <= 5 else "last_5",
                          "new" if states[pid].count < 10 else "established",
                          "up" if delta[pid] > 0 else "down" if delta[pid] < 0 else "flat"]
                if observed[pid] == LIMIT:
                    labels.append("full_10")
                if states[pid].dominant:
                    labels.append("dominant")
                if states[pid].elo >= 2600:
                    labels.append("high_rating")
                for name in labels:
                    groups[name].append(solo)
                    players[name].add(pid)
    return counts, {name: (rows, len(players[name])) for name, rows in groups.items()}


def interval(rows, against="current", *, by_player=False):
    """Resample paired changes by whole weeks or by whole focal players."""
    clusters = defaultdict(list)
    for r in rows:
        clusters[r.focal if by_player else r.week].append(math.log(getattr(r, against) / r.estimated))
    blocks = [(sum(v), len(v)) for v in clusters.values()]
    if len(blocks) < 5:
        return None
    rng = random.Random(20261217)
    draws = []
    for _ in range(2000):
        sample = rng.choices(blocks, k=len(blocks))
        draws.append(sum(s for s, _ in sample) / sum(n for _, n in sample))
    draws.sort()
    return round(draws[49], 6), round(draws[1949], 6)


def metrics(rows, attr):
    ps = [getattr(r, attr) for r in rows]
    return (sum(-math.log(p) for p in ps) / len(ps),
            sum((1-p)**2 for p in ps) / len(ps))


def evaluate(windows):
    train = windows[:-VALIDATION-2]
    validation = windows[-VALIDATION-2:-2]
    holdout = windows[-2:-1]
    if not train or windows[-1][2]:
        raise ValueError("expected training windows and an unscored final origin")
    for cutoff, _, games in windows:
        if any(not cutoff < d <= cutoff + HORIZON for d, _, _ in games):
            raise ValueError("outcome outside forecast window")
    if any(b[0] - a[0] != HORIZON for a, b in zip(windows, windows[1:])):
        raise ValueError("origins must be consecutive and disjoint")
    print("fit origins", len(train), "matches", sum(len(next_ten(s, g)[0]) for _, s, g in train))
    for individual in (False, True):
        print("individual adjustment" if individual else "paired adjustment and one-sided diagnostic")
        model = fit(train, individual=individual)
        scale = fit(train, scale_only=True, individual=individual)
        print("intercept and coefficients (Elo)", round(model.intercept / Q, 3),
              {k: round(v / Q, 3) for k, v in zip(FEATURES, model.weights)})
        print("rating-only intercept and slope (Elo)", round(scale.intercept / Q, 3),
              round(scale.weights[0] / Q, 3))
        for label, part in (("validation", validation), ("holdout", holdout)):
            counts, groups = scored(part, model, scale, individual=individual)
            print(label, date.fromordinal(part[0][0]+1), date.fromordinal(part[-1][0]+HORIZON),
                  dict(counts))
            if "solo" not in groups:
                raise ValueError("no eligible evaluation matches")
            print("group players n loss(current/rating-only/estimated) Brier(same order) "
                  "delta vs current [95%] [95% vs rating-only]")
            for name, (rows, n) in groups.items():
                if n < 5:
                    continue
                loss, brier = zip(*(metrics(rows, k) for k in ("current", "scale", "estimated")))
                print(name, n, len(rows), *(round(x, 6) for x in (*loss, *brier, loss[2]-loss[0])),
                      interval(rows), interval(rows, "scale"))
                if individual and name in ("solo", "dominant", "high_rating"):
                    print("  player-cluster interval vs current", interval(rows, by_player=True))
    return model


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=br.DB_PATH)
    args = parser.parse_args()
    if not br.BIRTH_DATES_PATH.exists():
        print("No local private formula input. Year-only results differ from the private replay.")
    windows = replay(args.db, progress=lambda d, n, _: print("origin", d, "eligible", n, flush=True))
    evaluate(windows)


if __name__ == "__main__":
    main()
