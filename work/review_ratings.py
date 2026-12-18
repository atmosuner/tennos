"""Local aggregate-only historical diagnostic. No grid selection or deployment."""
from __future__ import annotations

import argparse
import bisect
from collections import defaultdict
from contextlib import closing
import csv
from dataclasses import replace
from datetime import date
import math
from pathlib import Path
import random
import shutil
import sqlite3
from statistics import fmean
import sys
import tempfile

import build_ratings as br
import player_experience
import serve


def loss(p):
    return -math.log(max(1e-12, min(1-1e-12, p)))


def metrics(ps):
    bins = [0.] * 10
    hits = 0
    for p in ps:
        f = max(p, 1-p)
        hit = 1 if p > .5 else .5 if p == .5 else 0
        hits += hit
        bins[min(9, int((f-.5)*20))] += hit-f
    return (len(ps), fmean(map(loss, ps)), fmean((1-p)**2 for p in ps),
            hits/len(ps), sum(map(abs, bins))/len(ps))


def paired(base, alt):
    blocks = defaultdict(list)
    for (d, a), (e, b) in zip(base, alt, strict=True):
        if d != e:
            raise ValueError("unaligned replay")
        blocks[d//7].append(loss(b)-loss(a))
    totals = [(sum(v), len(v)) for v in blocks.values()]
    rng = random.Random(20261217)
    draws = []
    for _ in range(2500):
        sample = rng.choices(totals, k=len(totals))
        draws.append(sum(t for t, n in sample)/sum(n for t, n in sample))
    draws.sort()
    return len(blocks), fmean(x for v in blocks.values() for x in v), draws[62], draws[2437]


def evaluate(conn, model):
    conn.row_factory = sqlite3.Row
    rows = conn.execute("""SELECT match_id,tournament_id,match_date,age_group,gender,
        winner_id,loser_id,result_type,stage,start_time,match_code FROM matches
        WHERE result_type IN ('completed','retirement') AND winner_id IS NOT NULL
        AND loser_id IS NOT NULL AND coalesce(is_double,0)=0""").fetchall()
    rows.sort(key=lambda r: (br.date_key(r["match_date"]), r["tournament_id"] or 0,
                              br.day_order(r["stage"], r["start_time"], r["match_code"]), r["match_id"]))
    end = max(br.day_ordinal(r["match_date"]) or 0 for r in rows if r["result_type"] == "completed")
    starts = {}
    for tid, md in conn.execute("SELECT DISTINCT tournament_id,match_date FROM matches"):
        if day := br.day_ordinal(md):
            starts[tid] = min(starts.get(tid, day), day)
    years = dict(conn.execute("SELECT player_id,birth_year FROM players"))
    history = defaultdict(list)
    completed = defaultdict(list)
    scores = defaultdict(list)
    it = iter(conn.execute("SELECT * FROM player_rating_history ORDER BY rowid"))
    violations = 0
    for row in rows:
        w, l = row["winner_id"], row["loser_id"]
        a, b = next(it), next(it)
        if (a[0], b[0], a[1], a[5], b[5]) != (w, l, row["match_date"], 1, 0):
            raise ValueError("history order")
        violations += (a[3] < a[2]) + (b[3] > b[2])
        day = br.day_ordinal(a[1])
        if not day:
            continue
        done = row["result_type"] == "completed"
        if done and end-548 < day <= end:
            period = "holdout" if day > end-183 else "validation"
            ds = completed[w], completed[l]
            n = min(map(len, ds))
            dt = date.fromordinal(day)
            labels = ["all", player_experience.level(n)[0], str(row["gender"]),
                      f'age-{row["age_group"]}', dt.strftime("%Y-%m"), f'{dt.year}-Q{(dt.month-1)//3+1}']
            if n >= 20:
                labels.append("both20plus")
            if any(len(x) >= 20 and len(x)-bisect.bisect_right(x, day-365) <= 4 for x in ds):
                labels.append("target")
            for label in labels:
                scores[period, label].append((day, a[6]))
            cut = starts[row["tournament_id"]]
            hw, hl = ([x for x in history[pid] if x["day"] < cut] for pid in (w, l))
            # Club correction has frozen zero weight.
            pred = serve.matchup_model(hw, hl, w, l, None, None, {}, cut, years.get(w), years.get(l), model)
            scores[period, "Analiz"].append((day, pred["p"]))
        for pid, side in ((w, a), (l, b)):
            history[pid].extend(serve.mu_history([(*side[1:8], int(done))]))
            if done:
                completed[pid].append(day)
    if next(it, None) is not None:
        raise ValueError("extra history rows")
    print(model.version, date.fromordinal(end), len(rows), "direction violations", violations, file=sys.stderr)
    return scores


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=br.DB_PATH)
    args = parser.parse_args()
    writer = csv.writer(sys.stdout)
    writer.writerow(["model","period","segment","n","logLoss","brier","accuracy","ece",
                     "weeklyBlocks","deltaVsGlobal","low95","high95"])
    baseline = None
    with tempfile.TemporaryDirectory() as scratch:
        db = Path(scratch)/"replay.db"
        for model in (br.LEGACY, replace(br.ADAPTIVE, version="global", half_life=None), br.ADAPTIVE):
            shutil.copyfile(args.db, db)
            from contextlib import redirect_stdout
            with redirect_stdout(sys.stderr):
                br.rebuild(db, model)
            with closing(sqlite3.connect(db)) as conn:
                results = evaluate(conn, model)
            if model.version == "global":
                baseline = results
            for key, obs in sorted(results.items()):
                if len(obs) < 5:
                    continue
                ci = paired(baseline[key], obs) if model == br.ADAPTIVE and key[1] in (
                    "all", "target", "both20plus", "beginner", "Analiz") else [""]*4
                writer.writerow([model.version, *key, *metrics([p for d,p in obs]), *ci])


if __name__ == "__main__":
    main()
