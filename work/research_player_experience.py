#!/usr/bin/env python3
"""Exact-date experience and convergence diagnostics; aggregate outputs only."""
from __future__ import annotations
import argparse
import bisect
import collections
import contextlib
import datetime as dt
import hashlib
import json
import math
import pathlib
import shutil
import sqlite3
import statistics
import tempfile

import numpy as np
from scipy.optimize import minimize
import research_elo_exact as ex

COORD = {"INITIAL_AGE_FACTOR":.5,"A_YOUNG":120,"A_OLD":96,"AGE_BREAK":11.5,
         "ACT_FMIN":.85,"ACT_FMAX":1.7,"ACT_NSAT":4,"UP_GROWTH":.15,"UP_WINDOW":5,
         "RD_START":100,"RD_MIN":50,"RD_GROWTH":4.8,"KAPPA":1.4,"SCALE":190,
         "SCORE_ALPHA":.65,"SCORE_GAMMA":1.25,"SCORE_FLOOR":.1,"MOV_BETA":.4,
         "MOV_MEAN":.53,"MOV_MIN_MULT":.2,"TIER_BASE":1.3,"TIER_GAMMA":.05,
         "RETIRE_WEIGHT":.75}
GLOBAL = {**COORD,"RD_START":115,"UP_WINDOW":4}
BOUNDS = [0,1,5,10,20,30,50,75,100,150,250]
LABELS = ["0","1-4","5-9","10-19","20-29","30-49","50-74","75-99","100-149","150-249","250+"]
COARSE = [0,5,10,30,50,100,150]
COARSE_LABELS = ["0-4","5-9","10-29","30-49","50-99","100-149","150+"]
TRAIN_CUT = dt.date(2025,6,12).toordinal()
VAL_CUT = dt.date(2026,6,12).toordinal()
TEST_END = dt.date(2026,12,12).toordinal()
MIN_N = 100

def band(n, bounds=BOUNDS, labels=LABELS):
    return labels[bisect.bisect_right(bounds,n)-1]

def trace_replay(db,birth,params,meta,perturb=0,seed=0):
    """Trace the canonical update function without altering production code.
    Perturb each player's initial rating by balanced pseudo-random +/- points.
    Opposite perturbation runs share signs; network propagation is intentional."""
    original_module=ex.module
    original_source=ex.SOURCE_TEXT
    trace=[]
    if perturb:
        line=ex.START_LINE
        sign=f"(1 if ((int(pid) * 2654435761 + {seed} * 2246822519) & 0xffffffff) < 2147483648 else -1)"
        ex.SOURCE_TEXT=original_source.replace(line,line+f"\n                rating[pid] += ({perturb}) * {sign}")
    def factory(p):
        mod=original_module(p)
        step=mod.glicko_step
        def wrapped(r,rd,ro,rdo,won,score,mult):
            after=step(r,rd,ro,rdo,won,score,mult)
            trace.append((r,rd,ro,rdo,after[0],after[1],won))
            return after
        mod.glicko_step=wrapped
        return mod
    ex.module=factory
    try:
        p,v,bn=ex.replay(db,birth,params,meta)
    finally:
        ex.module=original_module
        ex.SOURCE_TEXT=original_source
    t=np.asarray(trace,dtype=np.float64)
    if t.shape!=(2*len(meta),7) or not np.all(t[::2,6]==1) or not np.all(t[1::2,6]==0):
        raise RuntimeError("Trace shape or winner/loser ordering mismatch")
    # Check captured pre-match rating difference against canonical stored probability.
    expected=1/(1+10**(-(t[::2,0]-t[1::2,0])/params.get("SCALE",190)))
    if np.max(np.abs(expected-np.asarray(p)))>0.00005001:
        raise RuntimeError("Trace probability alignment failed")
    return p,v,bn,t

def histories(meta,t):
    """Pre-match evidence state; completed and rated counts kept separately.
    No current/future outcomes enter features. Retirement weight only for rated
    count, not completed-match evidence. Features follow canonical match order."""
    n=len(meta)*2
    # rated, completed, unique, recent90, recent365, idle days,
    # decayed count, decayed opponent-capped count, Simpson effective opponents,
    # weighted opponent-information, RD, opponent rating, player rating,
    # age group, play-up share not inferred from current categories.
    F=np.zeros((n,14),dtype=np.float64)
    per=collections.defaultdict(list)
    rated=collections.Counter()
    hist=collections.defaultdict(list)
    opp_counts=collections.defaultdict(collections.Counter)
    for i,m in enumerate(meta):
        day=m[3]
        for side,(pid,opp) in enumerate(((m[0],m[1]),(m[1],m[0]))):
            j=2*i+side
            h=hist[pid]
            c=opp_counts[pid]
            # Full historical completed matches: n is usually small.
            recent90=recent365=decay=info=0.0
            by_opp=collections.defaultdict(float)
            for d,o,quality in h:
                gap=max(0,day-d) if day and d else 99999
                recent90+=gap<=90
                recent365+=gap<=365
                weight=math.exp(-math.log(2)*gap/180)
                decay+=weight
                by_opp[o]+=weight
                info+=weight*quality
            unique=len(c)
            simpson=len(h)**2/sum(x*x for x in c.values()) if h else 0.0
            cap=sum(min(2.0,v) for v in by_opp.values())
            idle=max(0,day-h[-1][0]) if h and day and h[-1][0] else -1
            F[j]=(rated[pid],len(h),unique,recent90,recent365,idle,decay,cap,simpson,
                  info,t[j,1],t[j,2],t[j,0],m[5] or 0)
            if day and m[4]=="completed":
                per[pid].append(j)
        for side,(pid,opp) in enumerate(((m[0],m[1]),(m[1],m[0]))):
            j=2*i+side
            rated[pid]+=1
            if day and m[4]=="completed":
                # Bounded information proxy: close opponents with lower RD
                # supply more information; never used to change production Elo.
                q=math.log(10)/190
                g=1/math.sqrt(1+3*q*q*t[j,3]**2/math.pi**2)
                e=1/(1+10**(-g*(t[j,0]-t[j,2])/190))
                quality=4*g*g*e*(1-e)
                hist[pid].append((day,opp,quality))
                opp_counts[pid][opp]+=1
    return F,per

def match_groups(meta,F,ids):
    groups=collections.defaultdict(list)
    for i in ids:
        w,l=F[2*i],F[2*i+1]
        a,b=sorted((int(w[0]),int(l[0])))
        ca,cb=sorted((int(w[1]),int(l[1])))
        groups[("min_rated",band(a))].append(i)
        groups[("min_completed",band(ca))].append(i)
        groups[("max_rated",band(b))].append(i)
        groups[("experience_matrix",band(a,COARSE,COARSE_LABELS)+" | "+band(b,COARSE,COARSE_LABELS))].append(i)
        groups[("min_unique_opponents",band(int(min(w[2],l[2]))))].append(i)
        groups[("min_recent365",band(int(min(w[4],l[4]))))].append(i)
        groups[("min_decay_count",band(int(min(w[6],l[6]))))].append(i)
        for threshold in [5,10,15,20,25,30,40,50,60,75,100,125,150,200,250]:
            groups[("threshold_sweep",f"both >= {threshold}" if a>=threshold else f"either < {threshold}")].append(i)
    return groups

def summarize_segments(meta,F,models,out):
    rows=[]
    paired=[]
    for period,ids in [
        ("validation",[i for i,m in enumerate(meta) if m[3] and TRAIN_CUT<m[3]<=VAL_CUT and m[4]=="completed"]),
        ("locked_holdout",[i for i,m in enumerate(meta) if m[3] and VAL_CUT<m[3]<=TEST_END and m[4]=="completed"])]:
        groups=match_groups(meta,F,ids)
        groups[("all","all")]=ids
        for (typ,g),ix in groups.items():
            if len(ix)<MIN_N:
                continue
            base=ex.metric(models["production"],ix)
            for label,p in models.items():
                row=ex.metric(p,ix)
                rows.append({"period":period,"type":typ,"segment":g,"label":label,**row,
                    "delta_vs_production":row["log_loss"]-base["log_loss"]})
            if period=="locked_holdout" and typ in ("min_rated","min_completed","threshold_sweep","all"):
                for label in ("coordinate","global"):
                    paired.append({"period":period,"type":typ,"segment":g,"candidate":label,"n":len(ix),
                                   **ex.paired_ci(models["production"],models[label],ix,meta,repeats=1000)})
    ex.write_csv(out/"experience_segments.csv",rows)
    ex.write_csv(out/"experience_bootstrap.csv",paired)

def sensitivity(meta,F,t,perturbations,out):
    # Symmetric initialization perturbation measures sensitivity, not latent truth.
    # Report across two deterministic independent sign assignments.
    dist=np.mean([np.abs(a[:,0]-b[:,0])/2 for a,b in perturbations],axis=0)
    rows=[]
    for period,lo,hi in [("validation",TRAIN_CUT,VAL_CUT),("locked_holdout",VAL_CUT,TEST_END)]:
        indices=[2*i+s for i,m in enumerate(meta) if m[3] and lo<m[3]<=hi and m[4]=="completed" for s in (0,1)]
        groups=collections.defaultdict(list)
        for j in indices:
            groups[("rated_count",band(int(F[j,0])))].append(j)
            groups[("completed_count",band(int(F[j,1])))].append(j)
            groups[("recent365",band(int(F[j,4])))].append(j)
            groups[("unique_opponents",band(int(F[j,2])))].append(j)
            groups[("decayed_count",band(int(F[j,6])))].append(j)
            groups[("idle_days","first" if F[j,5]<0 else "0-30" if F[j,5]<=30 else "31-90" if F[j,5]<=90 else "91-180" if F[j,5]<=180 else "181+")].append(j)
        for (typ,g),ix in groups.items():
            if len(ix)<MIN_N: continue
            x=dist[ix]
            rows.append({"period":period,"type":typ,"segment":g,"n":len(ix),
                "mean_sensitivity":float(x.mean()),"median_sensitivity":float(np.median(x)),
                "p90_sensitivity":float(np.quantile(x,.9)),
                "share_sensitivity_le20":float(np.mean(x<=20)),
                "median_pre_rd":float(np.median(t[ix,1])),
                "median_abs_match_update":float(np.median(np.abs(t[ix,4]-t[ix,0])))})
    ex.write_csv(out/"initialization_sensitivity.csv",rows)

def windows(meta,F,t,per,params,birth,db,out):
    """Frozen anchor rating, projected using anchor-only growth and actual future
    opponents' pre-match ratings: conditional retrospective diagnostic, not a
    prediction of future opponent identity. Overlapping windows are descriptive.
    Fit on chronological training windows, select on validation, evaluate holdout."""
    mod=ex.module(params)
    exact=mod.load_birth_dates(birth)
    with sqlite3.connect(db) as con:
        known={p:y for p,y in con.execute("SELECT player_id,birth_year FROM players") if y}
    inferred={}
    for m in meta:
        if m[3] and m[5]:
            year=dt.date.fromordinal(m[3]).year
            for p in m[:2]:
                inferred[p]=max(inferred.get(p,0),year-m[5])
    birthdays={**inferred,**known}
    birthdays.update({p:d for p,d in exact.items() if known.get(p) in (None,d.year)})
    del exact
    raw=[]
    for pid,js in per.items():
        b=birthdays.get(pid)
        # Use nonoverlapping 5-match anchors for uncertainty fitting, but all
        # anchors in descriptive curves. Keep only complete windows <=90 days.
        for k in range(len(js)-4):
            anchor=js[k]
            d=meta[anchor//2][3]
            future=js[k:k+5]
            end=meta[future[-1]//2][3]
            if end-d>90 or end>TEST_END: continue
            if end<=TRAIN_CUT: split=0
            elif d>TRAIN_CUT and end<=VAL_CUT: split=1
            elif d>VAL_CUT and end<=TEST_END: split=2
            else: continue
            r=t[anchor,0]
            growth=mod.activity_factor(int(F[anchor,4]))
            # use prior completed age categories only for approximate play-up share
            past=js[max(0,k-int(params["UP_WINDOW"])):k]
            up=[]
            for j in past:
                m=meta[j//2]
                nat=mod.natural_category(b,dt.date.fromordinal(m[3]).year)
                if nat and m[5]: up.append(float(m[5]>nat))
            growth*=1+params["UP_GROWTH"]*(statistics.fmean(up) if up else 0)
            frozen=[]
            rolling=[]
            outcome=[]
            for j in future:
                fd=meta[j//2][3]
                projected=r
                if b:
                    projected+=(mod.age_offset(mod.age_at(b,fd))-mod.age_offset(mod.age_at(b,d)))*growth
                frozen.append(mod.expected(projected,t[j,2]))
                rolling.append(mod.expected(t[j,0],t[j,2]))
                outcome.append(t[j,6])
            def score(p):
                p=np.asarray(p); y=np.asarray(outcome)
                v=float(np.sum(p*(1-p)))
                z=float(np.sum(y-p)/math.sqrt(max(v,.05)))
                return z*z,float(np.sum(y-p)),v,float(np.mean(-(y*np.log(np.clip(p,1e-12,1))+(1-y)*np.log(np.clip(1-p,1e-12,1)))))
            f=score(frozen); q=score(rolling)
            raw.append((anchor,split,k%5==0,*f,*q))
    del birthdays
    arr=np.asarray(raw)
    if len(arr)==0: raise RuntimeError("No eligible convergence windows")
    anchor=arr[:,0].astype(int)
    X=F[anchor]
    split=arr[:,1].astype(int)
    rows=[]
    for s,name in [(0,"train"),(1,"validation"),(2,"locked_holdout")]:
        ix=np.flatnonzero(split==s)
        groups=collections.defaultdict(list)
        for i in ix:
            groups[("rated_count",band(int(X[i,0])))].append(i)
            groups[("completed_count",band(int(X[i,1])))].append(i)
            groups[("unique_opponents",band(int(X[i,2])))].append(i)
            groups[("recent365",band(int(X[i,4])))].append(i)
            groups[("decayed_count",band(int(X[i,6])))].append(i)
        for (typ,g),idx in groups.items():
            if len(idx)<MIN_N:continue
            a=arr[idx]
            rows.append({"period":name,"type":typ,"segment":g,"windows":len(a),
              "frozen_mean_z2":float(a[:,3].mean()),"frozen_mean_residual":float(a[:,4].mean()),
              "frozen_mean_bernoulli_variance":float(a[:,5].mean()),"frozen_log_loss":float(a[:,6].mean()),
              "rolling_mean_z2":float(a[:,7].mean()),"rolling_log_loss":float(a[:,10].mean()),
              "frozen_minus_rolling_ll":float((a[:,6]-a[:,10]).mean())})
    ex.write_csv(out/"future_performance_windows.csv",rows)
    # Compare uncertainty proxies using Gaussian quasi-likelihood for z^2.
    # Model predicts residual dispersion, not direct Elo standard deviation.
    # Common context terms use only the known anchor matchup, age category and inactivity. Future outcomes and opponents are used only to form the retrospective target.
    anchor_p=1/(1+10**(-(X[:,12]-X[:,11])/190))
    ctx=np.column_stack([anchor_p*(1-anchor_p),X[:,13],np.log1p(np.maximum(0,X[:,5])),(X[:,5]<0).astype(float)])
    features={
        "context_only":[],
        "rated_count":[0],
        "completed_count":[1],
        "unique_opponents":[2],
        "recent365":[4],
        "decayed_count_180d":[6],
        "opponent_capped_decay":[7],
        "simpson_effective_opponents":[8],
        "reliability_weighted_information":[9],
        "global_model_rd":[10],
        "count_plus_diversity_recency":[1,2,4,6,7],
        "rd_plus_effective_information":[10,1,6,7,9],
    }
    metrics=[]
    coefficients=[]
    use=arr[:,2]>0
    train=np.flatnonzero((split==0)&use)
    val=np.flatnonzero((split==1)&use)
    test=np.flatnonzero((split==2)&use)
    if min(len(train),len(val),len(test))<100:raise RuntimeError("Insufficient nonoverlapping windows")
    z2=arr[:,3]
    for label,cols in features.items():
        d=np.column_stack([ctx,np.log1p(X[:,cols])]) if cols else ctx.copy()
        mu=d[train].mean(axis=0)
        sd=np.maximum(d[train].std(axis=0),1e-6)
        d=np.column_stack([np.ones(len(d)),(d-mu)/sd])
        def predict(beta,ix):return np.exp(np.clip(d[ix]@beta,-1.4,2.5))
        def loss(beta,ix):
            v=predict(beta,ix)
            return float(np.mean(np.log(v)+z2[ix]/v))
        # Fixed regularization, no holdout hyperparameter selection.
        fit=minimize(lambda beta:loss(beta,train)+.01*np.sum(beta[1:]**2),
                     np.zeros(d.shape[1]),method="L-BFGS-B")
        if not fit.success: raise RuntimeError("Uncertainty fit failed: "+label)
        for name,ix in [("train",train),("validation",val),("locked_holdout",test)]:
            v=predict(fit.x,ix)
            metrics.append({"model":label,"period":name,"n":len(ix),"variance_score":loss(fit.x,ix),
                "mean_predicted_z2":float(v.mean()),"mean_observed_z2":float(z2[ix].mean())})
            order=ix[np.argsort(v)]
            for bucket,part in enumerate(np.array_split(order,5),1):
                coefficients.append({"model":label,"period":name,"bucket":bucket,"n":len(part),
                    "mean_predicted_z2":float(predict(fit.x,part).mean()),"mean_observed_z2":float(z2[part].mean())})
    ex.write_csv(out/"effective_information_models.csv",metrics)
    ex.write_csv(out/"effective_information_calibration.csv",coefficients)
    selected=min((x for x in metrics if x["period"]=="validation"),key=lambda x:x["variance_score"])
    return {"windows_all":len(arr),"nonoverlapping_train":len(train),"nonoverlapping_validation":len(val),
            "nonoverlapping_holdout":len(test),"selected_proxy_by_validation":selected["model"],
            "selected_proxy_validation_score":selected["variance_score"]}

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--db",type=pathlib.Path,required=True)
    ap.add_argument("--birth-dates",type=pathlib.Path,required=True)
    ap.add_argument("--out",type=pathlib.Path,required=True)
    a=ap.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    meta=ex.match_metadata(a.db,ex.module({}))
    stored,_=ex.probabilities(a.db,meta)
    with tempfile.TemporaryDirectory(prefix="elo-experience-") as root:
        db=pathlib.Path(root)/"replay.db"
        shutil.copyfile(a.db,db)
        models={}
        traces={}
        for label,params in [("production",{}),("coordinate",COORD),("global",GLOBAL)]:
            p,v,bn,t=trace_replay(db,a.birth_dates,params,meta)
            models[label]=p
            if label=="production" and max(abs(x-y) for x,y in zip(p,stored))>1e-8:
                raise RuntimeError("Production baseline parity failed")
            if label!="production" and sum(v.values()):
                raise RuntimeError("Candidate violates rating direction")
            if label=="global": traces[label]=t
            print("Canonical replay complete",label,"rated matches",len(p),flush=True)
        F,per=histories(meta,traces["global"])
        summarize_segments(meta,F,models,a.out)
        print("Experience segments and paired comparisons complete",flush=True)
        pert=[]
        for seed in [17,101]:
            pair=[]
            for delta in [100,-100]:
                _,_,_,t=trace_replay(db,a.birth_dates,GLOBAL,meta,delta,seed)
                pair.append(t)
                print("Initialization perturbation complete",seed,delta,flush=True)
            pert.append(pair)
        sensitivity(meta,F,traces["global"],pert,a.out)
        del pert
        info=windows(meta,F,traces["global"],per,GLOBAL,a.birth_dates,a.db,a.out)
        summary={"rated_matches":len(meta),"completed_matches":sum(m[4]=="completed" and bool(m[3]) for m in meta),
            "birth_date_entries":bn,"canonical_sha256":hashlib.sha256(ex.SOURCE_TEXT.encode()).hexdigest(),
            "production_parity":True,"global_parameters":GLOBAL,"bands":LABELS,
            "train_cut":"2025-06-12","validation_cut":"2026-06-12","holdout_end":"2026-12-12",
            "holdout_previously_seen":True,"minimum_reported_group_n":MIN_N,
            "initialization_perturbation":{"points":100,"sign_seeds":[17,101],
                "metric":"mean across sign assignments of half absolute difference between symmetric replays"},
            "window_diagnostics":info,
            "caveats":["Observed TTF history is not lifetime experience.",
              "Rated count includes retirements; completed count excludes them.",
              "Minimum experience is the less-experienced player; symmetric matrix separates both sides.",
              "Perturbation measures initial-prior sensitivity in the network, not true rating error.",
              "Frozen future windows condition on future opponents and their pre-match ratings; they are retrospective diagnostics, not forecasts at anchor time.",
              "Anchor age drift uses fixed past completed-match activity and play-up proxy; canonical static birth metadata/inferred years may be retrospective.",
              "Only returning players with five completed matches within 90 days enter window analysis; selection bias applies.",
              "Nonoverlap is within player; shared opponents and tournaments still induce dependence.",
              "Proxy selection uses validation only; historical holdout already seen.",
              "No definitive universal count threshold or club effect is estimated. No player-level output."]}
        (a.out/"experience_summary.json").write_text(json.dumps(summary,indent=2,allow_nan=False),encoding="utf-8")
        print("Aggregate convergence research complete",flush=True)
if __name__=="__main__":main()
