#!/usr/bin/env python3
"""Club initial Elo prior: chronological debut evidence and full canonical replays.
No current roster, aliases learned from later player profiles, or exact-date export.
Historical raw tags are proxies; even strict scrape timing is not pre-match proof."""
from __future__ import annotations
import argparse, bisect, collections as C, datetime as dt, json, math, pathlib, shutil, sqlite3
import numpy as np
import research_elo_exact as ex
from research_player_experience import GLOBAL, trace_replay
from research_club_audit import norm

def read(root,name,key):
    return json.loads((root/name).read_text(encoding="utf-8"))[key]

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--root",type=pathlib.Path,required=True)
    ap.add_argument("--birth-dates",type=pathlib.Path,required=True)
    ap.add_argument("--out",type=pathlib.Path,required=True)
    a=ap.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    db=a.root/"tennos.db";mod=ex.module(GLOBAL);meta=ex.match_metadata(db,mod)
    cutoff=max(m[3] for m in meta if m[3] and m[4]=="completed")
    valcut=cutoff-183;traincut=valcut-365
    entries=read(a.root,"club_abbrev_map.json","map")
    tags=C.defaultdict(set);statuses=C.defaultdict(set)
    for e in entries:
        k=norm(e["abbrev"]);statuses[k].add(e.get("status"))
        if e.get("clubId") is not None:tags[k].add(int(e["clubId"]))
        for v in e.get("matches") or []:
            if v.get("clubId") is not None:tags[k].add(int(v["clubId"]))
    con=sqlite3.connect(f"file:{db}?mode=ro",uri=True);con.row_factory=sqlite3.Row
    clubs={r["club_id"]:r["name"] for r in con.execute("SELECT club_id,name FROM clubs")}
    unique={k:next(iter(v)) for k,v in tags.items() if k!="FERDI" and len(v)==1 and statuses[k]=={"unique"} and next(iter(v)) in clubs}
    # Reconstruct canonical ordered match ids and explicitly verify alignment.
    matches=con.execute("""SELECT m.match_id,m.tournament_id,m.match_date,m.age_group,m.gender,m.winner_id,m.loser_id,
      m.result_type,m.stage,m.start_time,m.match_code,t.scraped_at FROM matches m
      LEFT JOIN tournaments t ON t.tournament_id=m.tournament_id
      WHERE m.result_type IN ('completed','retirement') AND m.winner_id IS NOT NULL AND m.loser_id IS NOT NULL""").fetchall()
    matches.sort(key=lambda r:(mod.date_key(r["match_date"]),r["tournament_id"] or 0)+mod.day_order(r["stage"],r["start_time"],r["match_code"])+(r["match_id"],))
    if len(matches)!=len(meta):raise RuntimeError("Match alignment length mismatch")
    raw=C.defaultdict(set)
    for r in con.execute("SELECT match_id,player_id,club_abbrev FROM match_players"):
        raw[r["match_id"],r["player_id"]].add(norm(r["club_abbrev"]))
    con.close()
    debut={};counts=C.Counter();agegroups={};minimum=[];debut_sides=[];fresh_sides=[]
    for i,(m,r) in enumerate(zip(meta,matches)):
        if (r["winner_id"],r["loser_id"],r["match_date"])!=m[:3]:raise RuntimeError("Match ordering mismatch")
        day=m[3];scrape=None
        try:scrape=dt.datetime.fromisoformat(str(r["scraped_at"]).replace("Z","+00:00")).date().toordinal()
        except (ValueError,TypeError):pass
        minimum.append(min(counts[m[0]],counts[m[1]]))
        for s,pid in enumerate(m[:2]):
            if counts[pid]:continue
            opp=m[1-s];opts=raw[r["match_id"],pid]
            tag=next(iter(opts)) if len(opts)==1 else ""
            cid=unique.get(tag)
            isfresh=bool(day and scrape and 0<=scrape-day<=30)
            group=(m[6] or "unknown",m[5] or 0)
            debut[pid]={"i":i,"side":s,"day":day,"scrape":scrape,"club":cid,"fresh":isfresh,
                        "group":group,"opponent_prior":counts[opp],"completed":m[4]=="completed"}
            if cid is not None and day:
                debut_sides.append(i)
                if isfresh:fresh_sides.append(i)
        counts.update(m[:2])
    del raw,matches
    scratch=a.root/"prior_replay.db";shutil.copyfile(db,scratch)
    try:
        base,violations,bn,trace=trace_replay(scratch,a.birth_dates,GLOBAL,meta)
        # One outcome per debut, established opponent only, no same-day or future
        # evidence. Expected probabilities based on the canonical plain Elo scale.
        # Use score/Hessian sufficient statistics; one Newton step estimates local
        # intercept in Elo points. Group baseline is a separate control.
        q=math.log(10)/GLOBAL["SCALE"]
        observations=[]
        for pid,d in debut.items():
            if not d["day"] or not d["completed"] or d["opponent_prior"]<10:continue
            i=d["i"];s=d["side"];p=float(base[i] if s==0 else 1-base[i]);y=float(s==0)
            # Clamp tiny information to avoid unstable estimates. No individual
            # rows or ids leave this runner.
            observations.append((d["day"],d["scrape"],d["club"],d["fresh"],d["group"],q*(y-p),q*q*p*(1-p)))
        del trace
        # Club evidence uses only earlier debut results. Wide = retrospective raw
        # tags with 30-day embargo. Strict = fresh source and actual scrape lag.
        # Global/group baselines use same eligible evidence for matched controls.
        # Prior information per player at p=.5: q^2/4.
        unit=q*q/4
        def build_stats(policy):
            events=[]
            for day,scrape,cid,fresh,grp,g,h in observations:
                if policy=="fresh" and not fresh:continue
                available=max(day+1,scrape+1) if policy=="fresh" else day+31
                events.append((available,day,cid,grp,g,h))
            events.sort(key=lambda x:x[0])
            targets=sorted(((d["day"],pid,d) for pid,d in debut.items() if d["day"]),key=lambda x:x[0])
            G=C.defaultdict(lambda:np.zeros(3));CG=C.defaultdict(lambda:np.zeros(3));CC=C.defaultdict(lambda:np.zeros(3))
            total=np.zeros(3);out={};k=0
            for day,pid,d in targets:
                while k<len(events) and events[k][0]<=day:
                    _,od,cid,grp,g,h=events[k];v=np.asarray([g,h,1.])
                    total+=v;G[grp]+=v
                    if cid is not None:CG[cid,grp]+=v;CC[cid]+=v
                    k+=1
                # Global intercept with modest shrinkage; group adjustment nested.
                global_offset=float(np.clip(total[0]/(total[1]+50*unit),-100,100))
                group=G[d["group"]]
                group_offset=float(np.clip((group[0]+30*unit*global_offset)/(group[1]+30*unit),-100,100))
                cid=d["club"] if policy!="fresh" or d["fresh"] else None
                c=CC[cid] if cid is not None else np.zeros(3)
                cg=CG[cid,d["group"]] if cid is not None else np.zeros(3)
                # Remove broad age/category composition effect using each group's
                # pooled debut estimate. Club aggregate combines all groups.
                residual_g=0.
                for grp in G:
                    v=CG[cid,grp] if cid is not None else np.zeros(3)
                    z=G[grp]
                    # leave-club-out reference avoids self-shrinking group baseline
                    zz=z-v
                    ref=float(np.clip((zz[0]+30*unit*global_offset)/(zz[1]+30*unit),-100,100))
                    residual_g+=v[0]-v[1]*ref
                out[pid]=(cid,float(c[2]),residual_g,float(c[1]),group_offset)
            return out
        stats={p:build_stats(p) for p in ("wide","fresh")}
        # Select only on pre-holdout validation. Test is locked, already used in
        # previous Elo research and not an independent prospective evaluation.
        # Candidate offsets are frozen before each replay; learning uses baseline
        # historical outcomes, not candidate-generated ratings.
        valid=[i for i,m in enumerate(meta) if m[3] and m[4]=="completed"]
        periods={"train":[i for i in valid if meta[i][3]<=traincut],
                 "validation":[i for i in valid if traincut<meta[i][3]<=valcut],
                 "holdout":[i for i in valid if meta[i][3]>valcut]}
        eligible_matches={p:set(debut[pid]["i"] for pid,(cid,n,g,h,z) in st.items() if cid is not None and n>=5) for p,st in stats.items()}
        def offsets(policy,prior,scale,mode):
            out={}
            for pid,(cid,n,g,h,z) in stats[policy].items():
                if mode=="group_control":off=z if cid is not None and n>=5 else 0.
                elif mode=="club_plus_group":off=z+scale*g/(h+prior*unit) if cid is not None and n>=5 else 0.
                else:off=scale*g/(h+prior*unit) if cid is not None and n>=5 else 0.
                if off:out[pid]=float(np.clip(off,-100,100))
            return out
        original_module=ex.module
        original_source=ex.SOURCE_TEXT
        def replay_offset(off):
            line=ex.START_LINE
            if original_source.count(line)!=1:raise RuntimeError("Initialization patch mismatch")
            ex.SOURCE_TEXT=original_source.replace(line,line+"\n                rating[pid] += CLUB_PRIOR.get(pid, 0.0)")
            def factory(params):
                m=original_module(params);m.CLUB_PRIOR=off;return m
            ex.module=factory
            try:return ex.replay(scratch,a.birth_dates,GLOBAL,meta)
            finally:ex.module=original_module;ex.SOURCE_TEXT=original_source
        candidates=[("baseline","wide",0,0,"baseline",{})]
        for policy in ("wide","fresh"):
            for mode,prior,scale in [("group_control",25,1),("club_only",10,1),("club_only",25,1),("club_only",50,1),
                                     ("club_only",25,.5),("club_plus_group",25,1)]:
                candidates.append((f"{policy}_{mode}_{prior}_{scale}",policy,prior,scale,mode,offsets(policy,prior,scale,mode)))
        # Evaluate validation only, then retain full replays in memory for final
        # holdout summaries. Report every predeclared candidate, not test-selected.
        runs={};search=[];segments=[];boot=[];clubrows=[]
        for label,policy,prior,scale,mode,off in candidates:
            if label=="baseline":p=base;v=violations
            else:p,v,_=replay_offset(off)
            runs[label]=p
            idx=periods["validation"]
            covered=[i for i in idx if i in eligible_matches[policy]]
            newcomer=[i for i in idx if minimum[i]<5]
            score=ex.metric(p,idx);nc=ex.metric(p,newcomer);cov=ex.metric(p,covered)
            search.append({"label":label,"policy":policy,"mode":mode,"prior":prior,"scale":scale,
               "nonzero_initial_offsets":len(off),"mean_abs_offset":float(np.mean(list(map(abs,off.values())))) if off else 0.,
               "direction_violations":sum(v.values()),"validation_all_logloss":score["log_loss"],
               "validation_newcomer_logloss":nc["log_loss"],"validation_covered_logloss":cov["log_loss"],
               "validation_covered_n":len(covered),"validation_covered_baseline_logloss":ex.metric(base,covered)["log_loss"]})
            print("Evaluated",label,"validation all",round(score["log_loss"],6),flush=True)
        # Select by validation newcomer LL, require no >.001 degradation overall.
        b=search[0]
        chosen={}
        for policy in ("wide","fresh"):
            pool=[r for r in search[1:] if r["policy"]==policy and r["mode"]!="group_control" and r["direction_violations"]==0 and r["validation_all_logloss"]<=b["validation_all_logloss"]+.001]
            best=min(pool,key=lambda r:r["validation_newcomer_logloss"]) if pool else b
            chosen[policy]=best["label"] if best["validation_newcomer_logloss"]<b["validation_newcomer_logloss"] else "baseline"
        for period,ids in periods.items():
            groups={"all":ids,"first_match":[i for i in ids if minimum[i]==0],"min_0_4":[i for i in ids if minimum[i]<5],
                    "min_5_9":[i for i in ids if 5<=minimum[i]<10],"min_10_19":[i for i in ids if 10<=minimum[i]<20],
                    "both_20plus":[i for i in ids if minimum[i]>=20]}
            for policy in stats:groups[policy+"_eligible_debut"]=[i for i in ids if i in eligible_matches[policy]]
            for label,p in runs.items():
                for seg,ix in groups.items():
                    if not ix:continue
                    m=ex.metric(p,ix);bm=ex.metric(base,ix)
                    segments.append({"period":period,"label":label,"segment":seg,**m,"delta_vs_global":m["log_loss"]-bm["log_loss"]})
                    if period=="holdout" and label in set(chosen.values())-{"baseline"} and len(ix)>=30:
                        boot.append({"label":label,"segment":seg,"n":len(ix),**ex.paired_ci(base,p,ix,meta,repeats=1500)})
            if period=="holdout":
                for policy,label in chosen.items():
                    selected=next(c for c in candidates if c[0]==label)
                    off=selected[-1];by=C.defaultdict(list)
                    for pid,d in debut.items():
                        if d["i"] not in eligible_matches[policy] or d["day"]<=valcut or d["day"]>cutoff or not d["completed"]:continue
                        cid=stats[policy].get(pid,(None,))[0]
                        if cid is not None:by[cid].append((pid,d["i"]))
                    for cid,vals in by.items():
                        if len(vals)<5:continue
                        ix=sorted(set(i for _,i in vals))
                        clubrows.append({"policy":policy,"selected":label,"club_id":cid,"club_name":clubs[cid],"debut_players":len(vals),
                           "mean_initial_offset":float(np.mean([off.get(pid,0.) for pid,_ in vals])),
                           "baseline_logloss":ex.metric(base,ix)["log_loss"],"candidate_logloss":ex.metric(runs[label],ix)["log_loss"]})
        coverage=[]
        for p,st in stats.items():
            for period,ids in periods.items():
                ix=set(ids);ds=[d for d in debut.values() if d["i"] in ix]
                eligible=[pid for pid,d in debut.items() if d["i"] in ix and st.get(pid,(None,0))[0] is not None and st[pid][1]>=5]
                coverage.append({"policy":p,"period":period,"debut_players":len(ds),"eligible_debut_players":len(eligible),
                    "eligible_debut_matches":len(ix&eligible_matches[p]),"completed_debut_matches":sum(minimum[i]==0 for i in ix)})
        def csv(name,rows):ex.write_csv(a.out/name,rows or [{"status":"insufficient_sample"}])
        csv("prior_validation_search.csv",search);csv("prior_performance_segments.csv",segments);csv("prior_holdout_bootstrap.csv",boot)
        csv("prior_club_diagnostics.csv",clubrows);csv("prior_coverage.csv",coverage)
        summary={"as_of":dt.date.fromordinal(cutoff).isoformat(),"rated_matches":len(meta),"debut_players":len(debut),
            "debut_training_observations":len(observations),"fresh_debut_training_observations":sum(o[3] for o in observations),
            "validation_start":dt.date.fromordinal(traincut+1).isoformat(),"holdout_start":dt.date.fromordinal(valcut+1).isoformat(),
            "selected_by_validation":chosen,"candidate_count":len(candidates),
            "method":{"baseline":"Global Elo exact-date replay, unchanged RD and rating updates.",
              "learning":"Earlier completed debut against opponent with >=10 previous rated matches; one outcome per player. Logistic score/information approximate intercept.",
              "group_control":"Gender and first tournament age category pooled debut offset, separate control.",
              "club":"Unique raw debut club tag only; minimum 5 earlier debut observations, shrinkage 10/25/50, cap +/-100 Elo, scale 0.5/1. No current player club.",
              "wide":"Retrospective raw tags; 30-day evidence embargo.",
              "fresh":"Source scraped within 30 days after match; outcomes available after scrape, target still retrospective.",
              "selection":"Validation min prior rated count <5 logloss; all-match deterioration <=.001; no direction violations. Baseline if no improvement. No holdout selection."},
            "limitations":["Historical club tags and directory map can be retrospective; fresh scrape does not prove pre-match availability.",
              "Baseline uses existing exact-date and birth inference conventions, not a complete as-of data reconstruction.",
              "Debut is first observed rated match, not necessarily first career competition.",
              "A club prior may encode selection and geography, not coaching quality. No ongoing club bonus.",
              "Holdout reused from earlier research, not prospective proof. Sparse club data may make fresh scenario inconclusive.",
              "Only aggregate results, no player identifiers, exact dates or per-match predictions exported. No production changes."]}
        (a.out/"club_initial_prior_summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding="utf-8")
        print("Club initial prior research complete.",flush=True)
    finally:scratch.unlink(missing_ok=True)
if __name__=="__main__":main()
