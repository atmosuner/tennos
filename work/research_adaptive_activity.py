#!/usr/bin/env python3
"""Experience-adaptive activity Elo: isolated chronological full replays.
Only activity factor input changes. No club prior, new scraping or production writes.
Exact dates remain inside canonical replay; all outputs aggregate."""
from __future__ import annotations
import argparse,bisect,collections as C,datetime as dt,json,math,pathlib,shutil
import numpy as np
import research_elo_exact as ex
from research_player_experience import GLOBAL,COORD

def ramp(n,lo,hi):
    x=max(0.,min(1.,(n-lo)/(hi-lo)))
    return x*x*(3-2*x)

def adaptive_factor(days,completed,day,half,lo,hi,policy):
    # Historical rated matches retain canonical semantics; completed match count
    # controls the smooth transition. No future outcomes.
    recent=days[bisect.bisect_right(days,day-365):]
    n=len(recent)
    old=.85+.85*min(1.,n/4)
    if policy=="baseline":return old
    decay=sum(2**(-(day-d)/half) for d in recent)
    new=.85+.85*min(1.,decay/4)
    if policy=="pure":w=1.
    else:
        w=ramp(len(completed),lo,hi)
        if policy=="low_activity":
            # Smoothly fade out adaptation from 4 to 8 recent completed matches.
            nc=len(completed)-bisect.bisect_right(completed,day-365)
            w*=1-ramp(nc,4,8)
    return old+w*(new-old)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--root",type=pathlib.Path,required=True)
    ap.add_argument("--birth-dates",type=pathlib.Path,required=True)
    ap.add_argument("--out",type=pathlib.Path,required=True)
    a=ap.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    db=a.root/"tennos.db";mod=ex.module(GLOBAL);meta=ex.match_metadata(db,mod)
    cutoff=max(m[3] for m in meta if m[3] and m[4]=="completed")
    valcut=cutoff-183;traincut=valcut-365
    periods={"validation":[],"holdout":[]}
    features=[]
    rated=C.defaultdict(list);completed=C.defaultdict(list);last_rated={}
    for i,m in enumerate(meta):
        day=m[3];n=[];recent=[];idle=[]
        for pid in m[:2]:
            ds=completed[pid];n.append(len(ds))
            recent.append(len(ds)-bisect.bisect_right(ds,day-365) if day else 0)
            idle.append(day-last_rated[pid] if day and pid in last_rated else 0)
        features.append((min(n),max(n),any(x>=20 and y<=4 for x,y in zip(n,recent)),
                         any(x>=20 and y<=4 and z>=90 for x,y,z in zip(n,recent,idle)),max(idle)))
        if day and day<=cutoff:
            for pid in m[:2]:
                rated[pid].append(day);last_rated[pid]=day
                if m[4]=="completed":completed[pid].append(day)
            if m[4]=="completed":
                if traincut<day<=valcut:periods["validation"].append(i)
                elif valcut<day:periods["holdout"].append(i)
    del rated,completed,last_rated
    groups={}
    for period,ix in periods.items():
        g={"all":ix,"beginner_0_4":[i for i in ix if features[i][0]<5],
           "developing_5_9":[i for i in ix if 5<=features[i][0]<10],
           "intermediate_10_19":[i for i in ix if 10<=features[i][0]<20],
           "established_20_29":[i for i in ix if 20<=features[i][0]<30],
           "experienced_30_49":[i for i in ix if 30<=features[i][0]<50],
           "highly_experienced_50plus":[i for i in ix if features[i][0]>=50],
           "both20plus":[i for i in ix if features[i][0]>=20],
           "established_low_activity":[i for i in ix if features[i][2]],
           "established_low_activity_idle90":[i for i in ix if features[i][3]],
           "either_idle90plus":[i for i in ix if features[i][4]>=90],
           "either_idle180plus":[i for i in ix if features[i][4]>=180],
           "other_than_target":[i for i in ix if not features[i][2]]}
        for ag in (8,9,10,12,14):
            g["age_"+str(ag)]=[i for i in ix if meta[i][5]==ag]
        for gender in ("Erkek","Kadın"):
            g["gender_"+gender]=[i for i in ix if meta[i][6]==gender]
        groups[period]=g
    source=ex.SOURCE_TEXT;original_module=ex.module
    # Patch research module in memory. Display age projection uses identical
    # factor so final DB is internally consistent with the shadow replay.
    declaration="    match_days: dict[int, list[int]] = defaultdict(list)"
    update="                match_days[pid].append(day)"
    drift="* activity_factor(n_recent) * (1.0 + UP_GROWTH * up_share)"
    display="f = activity_factor(len(days) - bisect.bisect_right(days, today - 365))"
    for marker in (declaration,update,drift,display):
        if source.count(marker)!=1:raise RuntimeError("Canonical source changed; review patch")
    def replay(db,policy,half,lo,hi):
        src=source.replace(declaration,declaration+"\n    completed_days: dict[int, list[int]] = defaultdict(list)")
        src=src.replace(update,update+"\n                if not retired:\n                    completed_days[pid].append(day)")
        src=src.replace(drift,"* ADAPTIVE(days, completed_days[pid], day) * (1.0 + UP_GROWTH * up_share)")
        src=src.replace(display,"f = ADAPTIVE(days, completed_days[pid], today)")
        ex.SOURCE_TEXT=src
        def factory(params):
            m=original_module(params)
            m.ADAPTIVE=lambda ds,cs,d:adaptive_factor(ds,cs,d,half,lo,hi,policy)
            return m
        ex.module=factory
        try:return ex.replay(db,a.birth_dates,GLOBAL,meta)
        finally:ex.module=original_module;ex.SOURCE_TEXT=source
    scratch=a.root/"adaptive_activity_private.db";shutil.copyfile(db,scratch)
    try:
        base,bv,_=ex.replay(scratch,a.birth_dates,GLOBAL,meta)
        # Predeclared candidate grid, no test-based search. Pure controls reproduce
        # the preceding study. All thresholds are completed matches.
        specs=[("global","baseline",0,0,0)]
        for half in (90,180):
            specs.append((f"pure_{half}","pure",half,0,0))
            for lo,hi in ((5,20),(10,30),(20,50)):
                for policy in ("experience","low_activity"):
                    specs.append((f"{policy}_{half}_{lo}_{hi}",policy,half,lo,hi))
        runs={"global":base};search=[];directions={"global":sum(bv.values())}
        val=groups["validation"]
        base_scores={g:ex.metric(base,ix)["log_loss"] for g,ix in val.items() if ix}
        for label,policy,half,lo,hi in specs:
            if label!="global":
                pp,v,_=replay(scratch,policy,half,lo,hi);runs[label]=pp;directions[label]=sum(v.values())
            pp=runs[label]
            row={"model":label,"policy":policy,"half_life":half,"ramp_start":lo,"ramp_end":hi,"direction_violations":directions[label]}
            for g in ("all","beginner_0_4","both20plus","established_low_activity","other_than_target"):
                metric=ex.metric(pp,val[g])["log_loss"]
                row["val_"+g]=metric
                row["val_delta_"+g]=metric-base_scores[g]
            # Strict target benefit and broad guardrails. Thresholds are
            # practical noninferiority margins, not statistical proof.
            row["passes_validation"]=bool(policy in ("experience","low_activity") and directions[label]==0
                and row["val_delta_all"]<=0 and row["val_delta_beginner_0_4"]<=.0005
                and row["val_delta_other_than_target"]<=.0005 and row["val_delta_established_low_activity"]<=-.005)
            search.append(row)
            print("Validation",label,round(row["val_all"],6),round(row["val_delta_established_low_activity"],6),flush=True)
        passed=[r for r in search if r["passes_validation"]]
        selected=min(passed,key=lambda r:(r["val_all"],r["val_established_low_activity"]))["model"] if passed else "global"
        # Also retain best targeted validation candidate even if it fails guardrails.
        diagnostic=min([r for r in search if r["policy"] in ("experience","low_activity")],
                       key=lambda r:r["val_established_low_activity"])["model"]
        metrics=[];paired=[];quarters=[]
        for period,gg in groups.items():
            for g,ix in gg.items():
                if len(ix)<30:continue
                ref=ex.metric(base,ix)
                for label,pp in runs.items():
                    m=ex.metric(pp,ix)
                    metrics.append({"period":period,"segment":g,"model":label,**m,
                        "delta_vs_global":m["log_loss"]-ref["log_loss"]})
                    if label in {selected,diagnostic,"pure_90","pure_180"}-{"global"}:
                        paired.append({"period":period,"segment":g,"model":label,"n":len(ix),
                            **ex.paired_ci(base,pp,ix,meta,repeats=2500)})
            q=C.defaultdict(list)
            for i in gg["all"]:
                d=dt.date.fromordinal(meta[i][3]);q[f"{d.year}-Q{(d.month-1)//3+1}"].append(i)
            for quarter,ix in sorted(q.items()):
                for label in sorted({"global",selected,diagnostic}):
                    quarters.append({"period":period,"quarter":quarter,"model":label,**ex.metric(runs[label],ix)})
        # Explicitly separate the same historical holdout from genuine future
        # validation. No claim of production readiness.
        def get(seg):
            return next((r for r in paired if r["period"]=="holdout" and r["segment"]==seg and r["model"]==selected),None)
        overall=get("all");begin=get("beginner_0_4");target=get("established_low_activity");other=get("other_than_target")
        gate={"nonbaseline_validation_selection":selected!="global",
              "overall_upper95_below_zero":bool(overall and overall["upper95"]<0),
              "beginner_upper95_le_0_0005":bool(begin and begin["upper95"]<=.0005),
              "target_upper95_below_zero":bool(target and target["upper95"]<0),
              "other_upper95_le_0_0005":bool(other and other["upper95"]<=.0005),
              "zero_direction_violations":directions[selected]==0,
              "independent_prospective_validation":False}
        ex.write_csv(a.out/"adaptive_validation_search.csv",search)
        ex.write_csv(a.out/"adaptive_performance.csv",metrics)
        ex.write_csv(a.out/"adaptive_paired_bootstrap.csv",paired)
        ex.write_csv(a.out/"adaptive_quarters.csv",quarters)
        # Human-readable shape diagnostics using synthetic histories only.
        shapes=[]
        for label,policy,half,lo,hi in specs:
            if label not in {"global",selected,diagnostic,"pure_90","pure_180"}:continue
            for n in (4,10,20,30,50,100):
                for offsets in ([7,14,21,28],[150,180,210,240],[1,3,5,7,10,14,21,28,35,42,49,56]):
                    if len(offsets)>n:continue
                    day=10000;ds=sorted([day-500-j for j in range(n-len(offsets))]+[day-x for x in offsets])
                    shapes.append({"model":label,"career_completed":n,"recent365":len(offsets),
                                   "latest_match_days_ago":min(offsets),"activity_factor":adaptive_factor(ds,ds,day,half,lo,hi,policy)})
        ex.write_csv(a.out/"adaptive_synthetic_profiles.csv",shapes)
        summary={"as_of":dt.date.fromordinal(cutoff).isoformat(),"rated_matches":len(meta),
            "completed_evaluation_matches":{p:len(ix) for p,ix in periods.items()},
            "validation_start":dt.date.fromordinal(traincut+1).isoformat(),"holdout_start":dt.date.fromordinal(valcut+1).isoformat(),
            "candidate_count":len(specs),"adaptive_candidate_count":len(specs)-3,
            "selected_on_validation":selected,"target_diagnostic_on_validation":diagnostic,
            "passing_validation_candidates":len(passed),"holdout_gate":gate,"global_parameters":GLOBAL,
            "method":{"baseline":"Frozen Global parameters. Same canonical replay and exact dates.",
                      "adaptive":"Blend old and decayed age-growth factors, smoothstep completed-career ramp. Low activity variant fades adaptation out between 4 and 8 recent completed matches.",
                      "decay":"Rated match history within 365 days; half-life 90 or 180; keep saturation 4 and growth range .85 to 1.7.",
                      "selection":"Validation overall LL <= global, beginner and non-target delta <= .0005, target delta <= -.005, no direction violations. Choose lowest overall validation LL; otherwise global.",
                      "evaluation":"Full replays; paired weekly block bootstrap 2500 repeats; no holdout-based tuning."},
            "limitations":["Previously seen holdout, exploratory not prospective confirmation. Target subgroup was discovered in prior analysis.",
               "Global age-growth uses end-of-gap activity for whole interval; this experiment changes factor only, does not integrate drift over elapsed days.",
               "Completed-match counts use dated records; canonical rated counts include retirements. Exact birth dates only inside Elo replay.",
               "Small target subgroup, shared player and opponent network, multiple candidate comparisons.",
               "No activity penalty for rating itself, no change to career experience, RD or club priors. No production changes or player-level output."]}
        (a.out/"adaptive_activity_summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding="utf-8")
        print("Adaptive activity comparison complete; aggregate outputs only.",flush=True)
    finally:scratch.unlink(missing_ok=True)
if __name__=="__main__":main()
