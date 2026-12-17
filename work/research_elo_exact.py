#!/usr/bin/env python3
"""Isolated exact-birth-date Elo audit; export aggregate statistics only.

Uses canonical build_ratings on a temporary DB copy. Never exports histories,
player IDs, names, birth dates, per-match predictions, or the decryption key.
"""
from __future__ import annotations
import argparse
import collections
import contextlib
import csv
import datetime as dt
import hashlib
import io
import itertools
import json
import math
import pathlib
import random
import shutil
import sqlite3
import statistics
import sys
import tempfile
import types

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "work" / "build_ratings.py"
SOURCE_TEXT = SOURCE.read_text(encoding="utf-8")
START_LINE = "rating[pid] = START_RATING + (age_offset(age_at(b, day)) if b and day else 0.0)"
START_REPL = "rating[pid] = START_RATING + INITIAL_AGE_FACTOR * (age_offset(age_at(b, day)) if b and day else 0.0)"
if SOURCE_TEXT.count(START_LINE) != 1:
    raise SystemExit("Canonical initialization changed; review audit patch before running.")

def module(params):
    p = dict(params)
    src = SOURCE_TEXT.replace(START_LINE, START_REPL)
    strict = p.pop("ASOF_INFERENCE", False)
    if strict:
        a = "birth: dict[int, int | date] = {**inferred, **known_birth}"
        b = "        for pid in (w, l):\n            b = birth.get(pid)"
        if src.count(a) != 1 or src.count(b) != 1:
            raise RuntimeError("Canonical inference changed; review strict variant.")
        src = src.replace(a, "birth: dict[int, int | date] = dict(known_birth)")
        src = src.replace(b, "        for pid in (w, l):\n"
                          "            if pid not in known_birth and pid not in exact and r['age_group'] and year != 9999:\n"
                          "                birth[pid] = max(birth.get(pid, 0), year - r['age_group'])\n"
                          "            b = birth.get(pid)")
    mod = types.ModuleType("audit_build_ratings")
    mod.__file__ = str(SOURCE)
    exec(compile(src, str(SOURCE), "exec"), mod.__dict__)
    mod.INITIAL_AGE_FACTOR = p.pop("INITIAL_AGE_FACTOR", 1.0)
    floor = p.pop("MOV_MIN_MULT", None)
    for key, val in p.items():
        if not key.isupper() or not hasattr(mod, key):
            raise ValueError("Unknown canonical parameter: " + key)
        setattr(mod, key, val)
    mod.Q = math.log(10) / mod.SCALE
    mod.TIER_MULT = {t: mod.TIER_BASE * (w / mod.TIER_WEIGHT["hs"]) ** mod.TIER_GAMMA
                     for t, w in mod.TIER_WEIGHT.items()}
    if floor is not None:
        original = mod.margin_mult
        mod.margin_mult = lambda share: max(floor, original(share))
    return mod

def match_metadata(db, mod):
    with sqlite3.connect(db) as con:
        con.row_factory = sqlite3.Row
        rows = con.execute("""
          SELECT match_id,tournament_id,match_date,age_group,gender,winner_id,loser_id,
                 result_type,stage,start_time,match_code
          FROM matches WHERE result_type IN ('completed','retirement')
          AND winner_id IS NOT NULL AND loser_id IS NOT NULL
        """).fetchall()
        rows.sort(key=lambda r: (mod.date_key(r["match_date"]), r["tournament_id"] or 0)
                  + mod.day_order(r["stage"], r["start_time"], r["match_code"])
                  + (r["match_id"],))
        counts = collections.Counter()
        meta = []
        for r in rows:
            w, l = r["winner_id"], r["loser_id"]
            n = min(counts[w], counts[l])
            meta.append((w, l, r["match_date"], mod.day_ordinal(r["match_date"]),
                         r["result_type"], r["age_group"], r["gender"], n))
            counts.update((w, l))
    return meta

def probabilities(db, meta):
    with sqlite3.connect(db) as con:
        rows = con.execute(
            "SELECT player_id,opponent_id,match_date,expected,rating_before,rating_after "
            "FROM player_rating_history WHERE won=1 ORDER BY rowid"
        ).fetchall()
        losers = con.execute(
            "SELECT player_id,opponent_id,match_date,rating_before,rating_after "
            "FROM player_rating_history WHERE won=0 ORDER BY rowid"
        ).fetchall()
    if len(rows) != len(meta) or len(losers) != len(meta):
        raise RuntimeError("Canonical rating history count mismatch")
    out = []
    violations = collections.Counter()
    for r, l, m in zip(rows, losers, meta):
        if tuple(r[:3]) != tuple(m[:3]) or tuple(l[:3]) != (m[1], m[0], m[2]):
            raise RuntimeError("Canonical rating history ordering mismatch")
        p = float(r[3])
        if not math.isfinite(p) or not 0 <= p <= 1:
            raise RuntimeError("Invalid expected probability")
        out.append(p)
        if r[5] < r[4] - 1e-8:
            violations["winner_lost_" + m[4]] += 1
        if l[4] > l[3] + 1e-8:
            violations["loser_gained_" + m[4]] += 1
    return out, dict(violations)

def replay(db, birth, params, meta):
    mod = module(params)
    original = mod.load_birth_dates
    exact = original(birth)
    if not exact:
        raise RuntimeError("Exact birth-date asset missing or empty; refusing year-only fallback")
    mod.load_birth_dates = lambda: exact
    old = sys.argv
    try:
        sys.argv = ["build_ratings", "--db", str(db), "--top", "0"]
        with contextlib.redirect_stdout(io.StringIO()):
            if mod.main() != 0:
                raise RuntimeError("Canonical rating build failed")
        return (*probabilities(db, meta), len(exact))
    finally:
        sys.argv = old

def loss(p):
    return -math.log(max(1e-12, min(1-1e-12, p)))

def metric(p, indices):
    if not indices:
        return {"n": 0, "log_loss": None, "brier": None, "accuracy": None, "ece": None}
    vals = [p[i] for i in indices]
    bins = [[] for _ in range(10)]
    for x in vals:
        f = max(x, 1-x)
        y = 1.0 if x > .5 else 0.0 if x < .5 else .5
        bins[min(9, int((f-.5)*20))].append((f,y))
    ece = sum(abs(sum(y-x for x,y in b)) for b in bins)/len(vals)
    return {"n":len(vals),"log_loss":statistics.fmean(map(loss,vals)),
            "brier":statistics.fmean((1-x)**2 for x in vals),
            "accuracy":statistics.fmean(1 if x>.5 else .5 if x==.5 else 0 for x in vals),
            "ece":ece}

def write_csv(path, rows):
    if not rows:
        return
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

def paired_ci(base, alt, indices, meta, repeats=2500):
    # Paired weekly block bootstrap; weights reflect unequal block sizes.
    blocks = collections.defaultdict(list)
    for i in indices:
        blocks[meta[i][3] // 7].append(loss(alt[i])-loss(base[i]))
    totals = [(sum(x),len(x)) for x in blocks.values()]
    rng = random.Random(20261217)
    draws = []
    for _ in range(repeats):
        chosen = rng.choices(totals,k=len(totals))
        draws.append(sum(x for x,n in chosen)/sum(n for x,n in chosen))
    draws.sort()
    return {"delta": statistics.fmean(loss(alt[i])-loss(base[i]) for i in indices),
            "lower95":draws[int(.025*repeats)],"upper95":draws[int(.975*repeats)],
            "weekly_blocks":len(totals)}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=pathlib.Path, required=True)
    ap.add_argument("--birth-dates", type=pathlib.Path, required=True)
    ap.add_argument("--out", type=pathlib.Path, required=True)
    ap.add_argument("--max-models",type=int,default=100)
    args = ap.parse_args()
    if not args.db.is_file() or not args.birth_dates.is_file():
        raise SystemExit("Required source assets not available")
    args.out.mkdir(parents=True, exist_ok=True)
    canonical = module({})
    meta = match_metadata(args.db, canonical)
    valid = [i for i,m in enumerate(meta) if m[3] and m[4]=="completed"]
    last = max(meta[i][3] for i in valid)
    test_cut = last-183
    val_cut = test_cut-365
    train = [i for i in valid if meta[i][3] <= val_cut]
    val = [i for i in valid if val_cut < meta[i][3] <= test_cut]
    test = [i for i in valid if meta[i][3] > test_cut]
    if min(map(len,(train,val,test))) < 100:
        raise RuntimeError("Insufficient chronological evaluation data")
    stored = None
    try:
        stored, stored_violations = probabilities(args.db,meta)
    except (sqlite3.OperationalError,RuntimeError):
        stored_violations = None
    with tempfile.TemporaryDirectory(prefix="elo-audit-") as tmp:
        db = pathlib.Path(tmp)/"replay.db"
        shutil.copyfile(args.db,db)
        cache = {}
        report = []
        def evaluate(label, p, *, eligible=True):
            key = json.dumps(p,sort_keys=True)
            if key in cache:
                return cache[key][0]
            if len(cache) >= args.max_models:
                return float("inf")
            probs, violations, birth_count = replay(db,args.birth_dates,p,meta)
            row = {"label":label,"parameters":key,"eligible":eligible,
                   "birth_count":birth_count,"direction_violations":sum(violations.values())}
            for name,ids in (("train",train),("validation",val)):
                row.update({name+"_"+k:v for k,v in metric(probs,ids).items()})
            report.append(row)
            score = row["validation_log_loss"]
            cache[key] = (score,label,dict(p),eligible)
            print("Evaluated",len(cache),label,"validation LL",round(score,6),flush=True)
            return score

        evaluate("canonical_baseline",{})
        baseline, base_violations, exact_n = replay(db,args.birth_dates,{},meta)
        parity = None
        if stored is not None:
            parity = {"stored_test":metric(stored,test),
                      "mean_abs_probability_delta":statistics.fmean(abs(a-b) for a,b in zip(stored,baseline)),
                      "max_abs_probability_delta":max(abs(a-b) for a,b in zip(stored,baseline))}
        # Fix sign bug first. Choose positive floor by validation only.
        floors = [.01,.05,.10,.20]
        floor = min(floors,key=lambda f:evaluate("positive_margin_"+str(f),{"MOV_MIN_MULT":f}))
        fix = {"MOV_MIN_MULT":floor}
        init_grid = [0,.25,.4,.5,.6,.75,1.,1.25,1.5]
        initial = min(init_grid,key=lambda x:evaluate("initial_age_"+str(x),
                        {**fix,"INITIAL_AGE_FACTOR":x}))
        base_candidate = {**fix,"INITIAL_AGE_FACTOR":initial}
        # Coordinate search on validation only, keeping owner's score sign and positive floor.
        axes = [
            ("SCORE_FLOOR",[.10,.15,.20,.30]),
            ("ACT_FMIN",[.65,.85,1.,1.15]),
            ("ACT_FMAX",[1.3,1.5,1.7,2.]),
            ("ACT_NSAT",[4,8,12,16]),
            ("A_YOUNG",[96,120,144]),
            ("A_OLD",[60,80,96,120]),
            ("AGE_BREAK",[11.5,12.5,13.5]),
            ("UP_GROWTH",[0,.15,.30,.50]),
            ("UP_WINDOW",[5,10,20]),
            ("RD_START",[80,100,120]),
            ("RD_MIN",[35,50,60,75]),
            ("RD_GROWTH",[3.5,4.8,6.]),
            ("KAPPA",[1.1,1.4,1.7]),
            ("SCALE",[170,190,210]),
            ("SCORE_ALPHA",[.35,.50,.65]),
            ("SCORE_GAMMA",[1.,1.25,1.5]),
            ("MOV_BETA",[.20,.40,.60]),
            ("TIER_GAMMA",[0,.05,.15]),
            ("RETIRE_WEIGHT",[.25,.50,.75]),
        ]
        current = dict(base_candidate)
        current_score = evaluate("initial_candidate",current)
        for name,values in axes:
            options = [(current_score,dict(current))]
            for v in values:
                cand = {**current,name:v}
                if cand.get("RD_MIN",60)>cand.get("RD_START",100):
                    continue
                options.append((evaluate("coordinate_"+name+"_"+str(v),cand),cand))
            current_score,current = min(options,key=lambda x:x[0])
        # Retest initialization after other parameters change.
        for v in [.25,.5,.75,1.]:
            cand = {**current,"INITIAL_AGE_FACTOR":v}
            score = evaluate("joint_initial_"+str(v),cand)
            if score < current_score:
                current_score,current = score,cand
        # Diagnostic only: strict as-of inferred birth years vs retrospective.
        strict = {**current,"ASOF_INFERENCE":True}
        evaluate("asof_inference_diagnostic",strict,eligible=False)
        # Select before computing holdout statistics. Never rank using test results.
        candidates = [x for x in cache.values() if x[3] and x[2].get("MOV_MIN_MULT",0)>0]
        selected = min(candidates,key=lambda x:x[0])
        selected_p = selected[2]
        frozen = [("baseline",{}),("bug_fix_only",fix),
                  ("initial_age_0_50",{**fix,"INITIAL_AGE_FACTOR":.5}),
                  ("validation_selected",selected_p),
                  ("asof_diagnostic",strict)]
        finals = []
        segments = []
        calibration = []
        rolling = []
        paired = []
        selected_probs = None
        for label,p in frozen:
            probs,violations,_ = replay(db,args.birth_dates,p,meta)
            if label=="validation_selected":
                selected_probs = probs
            row = {"label":label,"parameters":json.dumps(p,sort_keys=True),
                   "violations":json.dumps(violations,sort_keys=True)}
            for period,ids in (("train",train),("validation",val),("holdout",test)):
                row.update({period+"_"+k:v for k,v in metric(probs,ids).items()})
            finals.append(row)
            paired.append({"label":label,**paired_ci(baseline,probs,test,meta)})
            groups = collections.defaultdict(list)
            for i in test:
                m = meta[i]
                groups[("age_group",str(m[5]))].append(i)
                groups[("gender",str(m[6]))].append(i)
                groups[("experience","new_lt5" if m[7]<5 else "intermediate" if m[7]<30 else "established_30plus")].append(i)
                f = max(baseline[i],1-baseline[i])
                groups[("baseline_favorite_band",str(min(9,int((f-.5)*20))))].append(i)
            for (typ,group),ids in groups.items():
                if len(ids)>=30:
                    segments.append({"label":label,"type":typ,"group":group,**metric(probs,ids)})
            for k in range(10):
                ids=[i for i in test if min(9,int((max(probs[i],1-probs[i])-.5)*20))==k]
                if len(ids)>=30:
                    calibration.append({"label":label,"band":k,"n":len(ids),
                        "predicted":statistics.fmean(max(probs[i],1-probs[i]) for i in ids),
                        "actual":metric(probs,ids)["accuracy"]})
            halfs=collections.defaultdict(list)
            for i in valid:
                d=dt.date.fromordinal(meta[i][3])
                if d.year>=2023:
                    halfs[f"{d.year}-H{1 if d.month<=6 else 2}"].append(i)
            for h,ids in sorted(halfs.items()):
                if len(ids)>=30:
                    rolling.append({"label":label,"period":h,**metric(probs,ids)})
        if selected_probs is None:
            raise RuntimeError("Selection failed")
        write_csv(args.out/"model_comparison.csv",report)
        write_csv(args.out/"final_holdout.csv",finals)
        write_csv(args.out/"segments.csv",segments)
        write_csv(args.out/"calibration.csv",calibration)
        write_csv(args.out/"periods.csv",rolling)
        write_csv(args.out/"paired_bootstrap.csv",paired)
        summary={"canonical_source_sha256":hashlib.sha256(SOURCE_TEXT.encode()).hexdigest(),
                 "rated_match_count":len(meta),"completed_dated_count":len(valid),
                 "exact_birth_date_entries":exact_n,"candidate_count":len(cache),
                 "train_n":len(train),"validation_n":len(val),"holdout_n":len(test),
                 "last_match":dt.date.fromordinal(last).isoformat(),
                 "validation_start_exclusive":dt.date.fromordinal(val_cut).isoformat(),
                 "holdout_start_exclusive":dt.date.fromordinal(test_cut).isoformat(),
                 "stored_baseline_parity":parity,"baseline_direction_violations":base_violations,
                 "selected_parameters":selected_p,
                 "selection_rule":"minimum validation log-loss among positive-margin candidates; holdout only after selection",
                 "caveats":["Current full birth-date directory is static metadata; as-of variant restricts category-based inference only.",
                            "Historical periods used in previous development are not truly unseen.",
                            "Period metrics are stability checks, not independent refits.",
                            "Aggregate artifacts only; no player-level data exported."]}
        (args.out/"summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
        print("Audit complete; aggregate model results only.",flush=True)

if __name__=="__main__":
    main()
