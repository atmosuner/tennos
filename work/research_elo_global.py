#!/usr/bin/env python3
"""Global Elo search on the canonical exact-date replay.

All exported data are aggregate metrics, parameter vectors and input digests.
No identities, dates of birth, per-match outputs or decrypted assets are exported.
"""
from __future__ import annotations
import argparse
import collections
import datetime as dt
import hashlib
import json
import math
import pathlib
import random
import shutil
import statistics
import tempfile
import time

import optuna
import research_elo_exact as ex

# Fix the Elo unit (SCALE=190) and the redundant KAPPA*TIER_BASE scale.
# Optimize all other coupled parameters simultaneously.
# Each tuple: lower, upper, step, integer.
SPACE = {
    "INITIAL_AGE_FACTOR": (0.0, 1.0, .05, False),
    "A_YOUNG": (70, 170, 5, True),
    "A_OLD": (45, 140, 5, True),
    "AGE_BREAK": (10.5, 13.5, .25, False),
    "ACT_FMIN": (.55, 1.20, .05, False),
    "ACT_FMAX": (1.25, 2.25, .05, False),
    "ACT_NSAT": (3, 16, 1, True),
    "UP_GROWTH": (0.0, .60, .05, False),
    "UP_WINDOW": (3, 20, 1, True),
    "RD_START": (80, 140, 5, True),
    "RD_MIN": (30, 75, 5, True),
    "RD_GROWTH": (3.0, 7.0, .2, False),
    "KAPPA": (.8, 2.0, .05, False),
    "SCORE_ALPHA": (.25, .85, .05, False),
    "SCORE_GAMMA": (.75, 1.75, .05, False),
    "SCORE_FLOOR": (.05, .30, .025, False),
    "MOV_BETA": (.15, .65, .05, False),
    "MOV_MIN_MULT": (.025, .30, .025, False),
    "TIER_GAMMA": (0.0, .15, .025, False),
    "RETIRE_WEIGHT": (.25, .85, .05, False),
}
# Previous exact-date winner, with canonical defaults made explicit.
REFERENCE = {
    "INITIAL_AGE_FACTOR": .5, "A_YOUNG":120, "A_OLD":96,
    "AGE_BREAK":11.5, "ACT_FMIN":.85, "ACT_FMAX":1.7, "ACT_NSAT":4,
    "UP_GROWTH":.15, "UP_WINDOW":5, "RD_START":100, "RD_MIN":50,
    "RD_GROWTH":4.8, "KAPPA":1.4, "SCORE_ALPHA":.65, "SCORE_GAMMA":1.25,
    "SCORE_FLOOR":.1, "MOV_BETA":.4, "MOV_MIN_MULT":.2,
    "TIER_GAMMA":.05, "RETIRE_WEIGHT":.75,
}
# Keep exact previous winner even where a coarse grid does not include its A_OLD=96.
REFERENCE_EXACT = dict(REFERENCE)
FIXED = {"SCALE":190.0, "TIER_BASE":1.3, "MOV_MEAN":.53}
FINAL_NAMES = ["baseline","initial_age_only","coordinate_reference","global_selected"]

def digest(path):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            h.update(chunk)
    return h.hexdigest()

def dump(path,obj):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj,indent=2,allow_nan=False),encoding="utf-8")
    tmp.replace(path)

def key(p):
    return json.dumps(p,sort_keys=True,separators=(",",":"))

def snap(name,value):
    lo,hi,step,isint=SPACE[name]
    x=lo+round((max(lo,min(hi,value))-lo)/step)*step
    x=max(lo,min(hi,x))
    return int(round(x)) if isint else round(x,8)

def grid_params(p):
    return {n:snap(n,p[n]) for n in SPACE}

def lhs(n,seed):
    rng=random.Random(seed)
    permutations={}
    for name in SPACE:
        x=list(range(n))
        rng.shuffle(x)
        permutations[name]=x
    for i in range(n):
        yield {name:snap(name,lo+(hi-lo)*(permutations[name][i]+rng.random())/n)
               for name,(lo,hi,_,_) in SPACE.items()}

def suggest(trial):
    p={}
    for name,(lo,hi,step,isint) in SPACE.items():
        if isint:
            p[name]=trial.suggest_int(name,lo,hi,step=step)
        else:
            p[name]=trial.suggest_float(name,lo,hi,step=step)
    return p

def losses(p,ids):
    return statistics.fmean(ex.loss(p[i]) for i in ids)

def eval_summary(p,folds,established):
    f=[losses(p,ids) for ids in folds]
    e=[losses(p,ids) for ids in established]
    return {"fold_log_loss":f,"established_fold_log_loss":e,
            "mean_fold_log_loss":statistics.fmean(f),
            "mean_established_log_loss":statistics.fmean(e)}

def objective(s,b):
    # Pre-registered: equal weighting over four chronological validation blocks.
    # Soft guard against degrading established-player predictions.
    # No holdout outcomes are used during search.
    penalty=.5*max(0.0,s["mean_established_log_loss"]-b["mean_established_log_loss"])
    return s["mean_fold_log_loss"]+penalty

def partitions(meta):
    # Freeze cutoff to phase-1 holdout; later matches are not used in model selection.
    cut=dt.date(2026,6,12).toordinal()
    valid=[i for i,m in enumerate(meta) if m[3] and m[4]=="completed"]
    folds=[]
    for k in range(4,0,-1):
        lo=cut-k*183
        hi=cut-(k-1)*183
        folds.append([i for i in valid if lo<meta[i][3]<=hi])
    established=[[i for i in ids if meta[i][7]>=30] for ids in folds]
    test=[i for i in valid if cut<meta[i][3]<=dt.date(2026,12,12).toordinal()]
    prospective=[i for i in valid if meta[i][3]>dt.date(2026,12,12).toordinal()]
    if any(len(x)<100 for x in folds+established+[test]):
        raise RuntimeError("Insufficient validation/holdout observations")
    return valid,folds,established,test,prospective

def load_inputs(root,expected_fingerprints=None):
    files=sorted(root.rglob("search_*.json"))
    if not files:
        raise RuntimeError("No aggregate search files")
    data=[json.loads(f.read_text(encoding="utf-8")) for f in files]
    fingerprints=data[0]["fingerprints"]
    if any(d["fingerprints"]!=fingerprints for d in data):
        raise RuntimeError("Research jobs used different source snapshots")
    if expected_fingerprints is not None and fingerprints!=expected_fingerprints:
        raise RuntimeError("Source release changed since search; abort comparability")
    rows={}
    for d in data:
        if not d.get("complete"):
            raise RuntimeError("Incomplete search artifact")
        for r in d["trials"]:
            if r.get("objective") is None:
                continue
            k=key(r["params"])
            if k not in rows or r["objective"]<rows[k]["objective"]:
                rows[k]=r
    return sorted(rows.values(),key=lambda r:(r["objective"],key(r["params"]))),data

def verify_base(db,meta,baseline,stored):
    if len(baseline)!=len(stored):
        raise RuntimeError("Baseline length mismatch")
    # Canonical exact-date production parity is mandatory for this experiment.
    mx=max(abs(a-b) for a,b in zip(baseline,stored))
    if mx>1e-8:
        raise RuntimeError("Canonical baseline differs from stored production; snapshot or formula mismatch")
    return mx

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--db",type=pathlib.Path,required=True)
    ap.add_argument("--birth-dates",type=pathlib.Path,required=True)
    ap.add_argument("--out",type=pathlib.Path,required=True)
    ap.add_argument("--phase",choices=["global","fine","final"],required=True)
    ap.add_argument("--shard",type=int,default=0)
    ap.add_argument("--inputs",type=pathlib.Path)
    ap.add_argument("--global-samples",type=int,default=50)
    ap.add_argument("--adaptive-trials",type=int,default=125)
    ap.add_argument("--fine-trials",type=int,default=75)
    args=ap.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    fingerprints={"db_sha256":digest(args.db),
                  "encrypted_asset_sha256":digest(args.birth_dates.parent/"birth_dates.json.enc"),
                  "canonical_sha256":hashlib.sha256(ex.SOURCE_TEXT.encode()).hexdigest()}
    prior=[]
    if args.phase!="global":
        prior,_=load_inputs(args.inputs,fingerprints)
    mod=ex.module({})
    meta=ex.match_metadata(args.db,mod)
    valid,folds,established,test,prospective=partitions(meta)
    stored,_=ex.probabilities(args.db,meta)
    with tempfile.TemporaryDirectory(prefix="elo-global-") as temp:
        db=pathlib.Path(temp)/"replay.db"
        shutil.copyfile(args.db,db)
        baseline,base_v,birth_n=ex.replay(db,args.birth_dates,{},meta)
        parity=verify_base(db,meta,baseline,stored)
        base_summary=eval_summary(baseline,folds,established)
        del stored
        print("Production baseline parity verified; completed matches",len(valid),flush=True)
        if args.phase=="final":
            finish(args,db,meta,valid,folds,established,test,prospective,
                   baseline,base_v,base_summary,prior,fingerprints,birth_n,parity)
            return
        rng=random.Random(98173+args.shard+1000*(args.phase=="fine"))
        trials=[]
        seen={}
        output=args.out/f"search_{args.phase}_{args.shard}.json"
        def checkpoint(complete=False):
            dump(output,{"phase":args.phase,"shard":args.shard,"complete":complete,
                        "fingerprints":fingerprints,"birth_count":birth_n,
                        "baseline_parity_max":parity,"baseline":base_summary,
                        "fold_sizes":[len(x) for x in folds],
                        "trials":trials})
        def run(p,origin):
            k=key(p)
            if k in seen:
                return seen[k]
            start=time.monotonic()
            probs,v,_=ex.replay(db,args.birth_dates,{**FIXED,**p},meta)
            s=eval_summary(probs,folds,established)
            score=objective(s,base_summary)
            violations=sum(v.values())
            if violations:
                score=None
            row={"params":p,"source":origin,"objective":score,**s,
                 "direction_violations":violations,"seconds":round(time.monotonic()-start,2)}
            trials.append(row)
            seen[k]=score
            checkpoint()
            print(args.phase,args.shard,len(trials),origin,"objective",
                  round(score,7) if score is not None else "INVALID",flush=True)
            return score
        # Record exact phase-1 winner independently of the coarser sampling grid.
        run(REFERENCE_EXACT,"coordinate_reference")
        if args.phase=="global":
            sampler=optuna.samplers.TPESampler(seed=98173+args.shard,
                                              multivariate=True,n_startup_trials=0)
            study=optuna.create_study(direction="minimize",sampler=sampler)
            for p in lhs(args.global_samples,123451+args.shard):
                study.enqueue_trial(p)
            # The nearest on-grid reference is a warm-start, not a replacement
            # for the exact reference retained above.
            study.enqueue_trial(grid_params(REFERENCE))
            target=args.global_samples+args.adaptive_trials+1
            for i in range(target):
                t=study.ask()
                p=suggest(t)
                value=run(p,"latin_hypercube" if i<args.global_samples else
                            "reference_grid" if i==args.global_samples else "tpe")
                study.tell(t,value if value is not None else 10.0)
        else:
            # Multi-start local exploration around several distinct global winners.
            # Vary several coupled parameters together; keep global winner in pool.
            anchors=[r["params"] for r in prior[:12]]
            prior_keys={key(r["params"]) for r in prior}
            for i in range(args.fine_trials):
                for attempt in range(1000):
                    a=anchors[(i+args.shard*5)%len(anchors)]
                    p=dict(a)
                    count=rng.randint(2,8)
                    for name in rng.sample(list(SPACE),count):
                        lo,hi,step,_=SPACE[name]
                        scale=(hi-lo)*(.12 if i<args.fine_trials//2 else .06)
                        p[name]=snap(name,p[name]+rng.gauss(0,scale))
                    if key(p) not in seen and key(p) not in prior_keys:
                        break
                run(p,"joint_local")
        checkpoint(True)
        print("Search shard complete",len(trials),"unique models",flush=True)

def finish(args,db,meta,valid,folds,established,test,prospective,
           baseline,base_v,base_summary,prior,fingerprints,birth_n,parity):
    # Only one winner is frozen before holdout metrics are calculated.
    selected=prior[0]["params"]
    models=[("baseline",{}),("initial_age_only",{"INITIAL_AGE_FACTOR":.5,"MOV_MIN_MULT":.2}),
            ("coordinate_reference",{**FIXED,**REFERENCE_EXACT}),
            ("global_selected",{**FIXED,**selected})]
    rows=[]
    segments=[]
    calibration=[]
    periods=[]
    paired=[]
    preds={}
    for label,p in models:
        if label=="baseline":
            probs,v=baseline,base_v
        else:
            probs,v,_=ex.replay(db,args.birth_dates,p,meta)
        preds[label]=probs
        row={"label":label,"parameters":key(p),"direction_violations":sum(v.values())}
        s=eval_summary(probs,folds,established)
        row.update({"objective":objective(s,base_summary),
                    "mean_fold_log_loss":s["mean_fold_log_loss"],
                    "mean_established_log_loss":s["mean_established_log_loss"]})
        for j,ids in enumerate(folds):
            row.update({f"validation_{j+1}_{k}":v for k,v in ex.metric(probs,ids).items()})
        row.update({"holdout_"+k:v for k,v in ex.metric(probs,test).items()})
        if prospective:
            row.update({"prospective_"+k:v for k,v in ex.metric(probs,prospective).items()})
        rows.append(row)
        groups=collections.defaultdict(list)
        for i in test:
            m=meta[i]
            groups[("age_group",str(m[5]))].append(i)
            groups[("gender",str(m[6]))].append(i)
            groups[("experience","new_lt5" if m[7]<5 else "intermediate" if m[7]<30 else "established_30plus")].append(i)
            f=max(baseline[i],1-baseline[i])
            groups[("baseline_favorite_band",str(min(9,int((f-.5)*20))))].append(i)
        for (typ,group),ids in groups.items():
            if len(ids)>=30:
                segments.append({"label":label,"type":typ,"group":group,**ex.metric(probs,ids)})
        for band in range(10):
            ids=[i for i in test if min(9,int((max(probs[i],1-probs[i])-.5)*20))==band]
            if len(ids)>=30:
                calibration.append({"label":label,"band":band,"n":len(ids),
                  "predicted":statistics.fmean(max(probs[i],1-probs[i]) for i in ids),
                  "actual":ex.metric(probs,ids)["accuracy"]})
        halves=collections.defaultdict(list)
        for i in valid:
            d=dt.date.fromordinal(meta[i][3])
            if d.year>=2023:
                halves[f"{d.year}-H{1 if d.month<=6 else 2}"].append(i)
        for period,ids in sorted(halves.items()):
            if len(ids)>=30:
                periods.append({"label":label,"period":period,**ex.metric(probs,ids)})
    for reference in ["baseline","coordinate_reference","initial_age_only"]:
        paired.append({"candidate":"global_selected","reference":reference,
                       **ex.paired_ci(preds[reference],preds["global_selected"],test,meta)})
        for segment,ids in [("established",[i for i in test if meta[i][7]>=30]),
                            ("new",[i for i in test if meta[i][7]<5])]:
            if len(ids)>=30:
                paired.append({"candidate":"global_selected_"+segment,"reference":reference,
                               **ex.paired_ci(preds[reference],preds["global_selected"],ids,meta)})
    # Selection-stability diagnostic: rank candidate pool under leave-one-fold-out.
    # This is NOT independent nested walk-forward tuning, because the pool itself
    # was generated using all four validation folds.
    stability=[]
    for excluded in range(4):
        def obj(r):
            f=[x for j,x in enumerate(r["fold_log_loss"]) if j!=excluded]
            e=[x for j,x in enumerate(r["established_fold_log_loss"]) if j!=excluded]
            be=[x for j,x in enumerate(base_summary["established_fold_log_loss"]) if j!=excluded]
            return statistics.fmean(f)+.5*max(0,statistics.fmean(e)-statistics.fmean(be))
        best=min(prior,key=obj)
        stability.append({"excluded_fold":excluded+1,"selected_params":key(best["params"]),
                          "excluded_fold_log_loss":best["fold_log_loss"][excluded],
                          "global_winner_fold_log_loss":prior[0]["fold_log_loss"][excluded],
                          "baseline_fold_log_loss":base_summary["fold_log_loss"][excluded]})
    out=args.out
    ex.write_csv(out/"global_final.csv",rows)
    ex.write_csv(out/"global_segments.csv",segments)
    ex.write_csv(out/"global_calibration.csv",calibration)
    ex.write_csv(out/"global_periods.csv",periods)
    ex.write_csv(out/"global_bootstrap.csv",paired)
    ex.write_csv(out/"selection_stability.csv",stability)
    ex.write_csv(out/"all_candidates.csv",[
        {**r,"params":key(r["params"]),
         "fold_log_loss":json.dumps(r["fold_log_loss"]),
         "established_fold_log_loss":json.dumps(r["established_fold_log_loss"])}
        for r in prior])
    dump(out/"global_summary.json",{"fingerprints":fingerprints,"birth_count":birth_n,
         "rated_matches":len(meta),"completed_matches":len(valid),"baseline_parity_max":parity,
         "unique_valid_candidate_count":len(prior),"selected_parameters":{**FIXED,**selected},
         "selected_objective":prior[0]["objective"],"fold_sizes":[len(x) for x in folds],
         "holdout_n":len(test),"prospective_n":len(prospective),
         "objective":"mean of four pre-holdout 183-day log-loss blocks + 0.5*positive established-player mean log-loss deterioration vs baseline",
         "fixed_units":FIXED,
         "caveats":["Phase-1 holdout has been seen; this is a locked retrospective benchmark, not a fresh blind test.",
                    "Selection stability is not independent nested walk-forward tuning.",
                    "Global optimum is not guaranteed; candidate budget and parameter bounds are finite.",
                    "No player-level outputs or raw dates are exported."]})
    print("Final aggregate results complete",flush=True)

if __name__=="__main__":
    main()
