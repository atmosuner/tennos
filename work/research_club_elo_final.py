#!/usr/bin/env python3
"""Final fixed-model Elo comparison; reuse chronological debut estimator exactly.
No current roster, aliases learned from later player profiles, or exact-date export.
Historical raw tags are proxies; even strict scrape timing is not pre-match proof."""
from __future__ import annotations
import argparse, bisect, collections as C, datetime as dt, json, math, pathlib, shutil, sqlite3
import numpy as np
import research_elo_exact as ex
from research_player_experience import GLOBAL, COORD, trace_replay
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
    scratch=a.root/"final_elo_replay.db";shutil.copyfile(db,scratch)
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
        # Four frozen models. No search, no retuning or holdout-based selection.
        # The club estimator's hyperparameters are frozen from earlier validation.
        off=offsets("wide",25,1,"club_only")
        runs={"global":base};direction={"global":sum(violations.values())}
        for label,params in [("production",{}),("coordinate",COORD)]:
            p,v,_=ex.replay(scratch,a.birth_dates,params,meta)
            runs[label]=p;direction[label]=sum(v.values())
        p,v,_=replay_offset(off);runs["global_club_prior"]=p;direction["global_club_prior"]=sum(v.values())
        labels=("production","coordinate","global","global_club_prior")
        # Separate count of prior completed matches from canonical rated counts.
        # Count both participants before the match and never after it.
        nc=C.Counter();comp_min=[];comp_max=[];direct=[];strict=[];one_offset=[]
        for i,m in enumerate(meta):
            comp_min.append(min(nc[m[0]],nc[m[1]]));comp_max.append(max(nc[m[0]],nc[m[1]]))
            direct.append(any(debut[pid]["i"]==i and pid in off for pid in m[:2]))
            strict.append(any(debut[pid]["i"]==i and stats["fresh"].get(pid,(None,0))[0] is not None
                              and stats["fresh"][pid][1]>=5 for pid in m[:2]))
            one_offset.append(any(pid in off for pid in m[:2]))
            if m[4]=="completed":nc.update(m[:2])
        rows=[];pairs=[];calibration=[];temporal=[];clubdiag=[]
        comparisons=[("production","coordinate"),("production","global"),
                     ("production","global_club_prior"),("coordinate","global"),
                     ("global","global_club_prior")]
        def add_metrics(period,segment,ix,paired=False):
            if len(ix)<30:return
            for label in labels:
                mm=ex.metric(runs[label],ix)
                rows.append({"period":period,"segment":segment,"model":label,**mm,
                   "delta_vs_production":mm["log_loss"]-ex.metric(runs["production"],ix)["log_loss"]})
            if paired:
                for ref,cand in comparisons:
                    pairs.append({"period":period,"segment":segment,"reference":ref,"candidate":cand,"n":len(ix),
                                  **ex.paired_ci(runs[ref],runs[cand],ix,meta,repeats=2500)})
        for period,ids in periods.items():
            groups={"all":ids,"first_rated_match":[i for i in ids if minimum[i]==0],
                    "prior_applied_this_debut":[i for i in ids if direct[i]],
                    "fresh_eligible_debut":[i for i in ids if strict[i]],
                    "no_prior_applied_either_player":[i for i in ids if not one_offset[i]],
                    "either_player_prior_history":[i for i in ids if one_offset[i]],
                    "rated_min_0_4":[i for i in ids if minimum[i]<5],
                    "rated_min_5_9":[i for i in ids if 5<=minimum[i]<10],
                    "rated_min_10_19":[i for i in ids if 10<=minimum[i]<20],
                    "rated_both_20plus":[i for i in ids if minimum[i]>=20],
                    "rated_both_30plus":[i for i in ids if minimum[i]>=30]}
            for lo,hi,key in [(0,5,"0_4"),(5,10,"5_9"),(10,20,"10_19"),(20,30,"20_29"),(30,50,"30_49"),(50,10**9,"50plus")]:
                groups["completed_min_"+key]=[i for i in ids if lo<=comp_min[i]<hi]
            for g in ("Erkek","Kadın"):
                groups["gender_"+g]=[i for i in ids if meta[i][6]==g]
            for age in (8,9,10,12,14):
                groups["age_category_"+str(age)]=[i for i in ids if meta[i][5]==age]
            for seg,ix in groups.items():
                add_metrics(period,seg,ix,paired=period=="holdout" and seg in (
                    "all","first_rated_match","prior_applied_this_debut","rated_min_0_4","rated_min_5_9",
                    "rated_min_10_19","rated_both_20plus","rated_both_30plus","completed_min_0_4",
                    "completed_min_20_29","completed_min_30_49","completed_min_50plus",
                    "no_prior_applied_either_player","either_player_prior_history"))
            # Fixed calendar-quarter diagnostics show heterogeneity, not additional
            # independent tests. No model retuning based on these slices.
            quarters=C.defaultdict(list)
            for i in ids:
                d=dt.date.fromordinal(meta[i][3])
                quarters[f"{d.year}-Q{(d.month-1)//3+1}"].append(i)
            for k,ix in sorted(quarters.items()):
                if len(ix)<30:continue
                for label in labels:
                    temporal.append({"period":period,"quarter":k,"model":label,**ex.metric(runs[label],ix)})
            if period=="holdout":
                for label in labels:
                    buckets=C.defaultdict(list)
                    for i in ids:
                        prob=runs[label][i]
                        f=max(prob,1-prob);y=1. if prob>.5 else 0. if prob<.5 else .5
                        buckets[min(9,int((f-.5)*20))].append((f,y))
                    for k,items in sorted(buckets.items()):
                        calibration.append({"model":label,"bin_lower":.5+k*.05,"bin_upper":.55+k*.05,
                            "n":len(items),"mean_confidence":float(np.mean([x[0] for x in items])),
                            "observed_favorite_win_rate":float(np.mean([x[1] for x in items]))})
                by=C.defaultdict(list)
                for pid,d in debut.items():
                    if pid not in off or not d["day"] or not valcut<d["day"]<=cutoff or not d["completed"]:continue
                    cid=stats["wide"][pid][0]
                    if cid is not None:by[cid].append((pid,d["i"]))
                for cid,vals in by.items():
                    if len(vals)<5:continue
                    ix=sorted(set(i for _,i in vals))
                    clubdiag.append({"club_id":cid,"club_name":clubs[cid],"debut_players":len(vals),
                        "mean_offset":float(np.mean([off[pid] for pid,_ in vals])),
                        "global_logloss":ex.metric(base,ix)["log_loss"],
                        "global_club_prior_logloss":ex.metric(runs["global_club_prior"],ix)["log_loss"]})
        # Predeclared conservative evidence gate, not an automatic deployment rule.
        # Previously examined holdout cannot count as a new confirmation.
        def paired_row(ref,cand,seg):
            return next((r for r in pairs if r["reference"]==ref and r["candidate"]==cand and r["segment"]==seg),None)
        overall=paired_row("global","global_club_prior","all")
        early=paired_row("global","global_club_prior","rated_min_0_4")
        target=paired_row("global","global_club_prior","prior_applied_this_debut")
        established=paired_row("global","global_club_prior","rated_both_20plus")
        def upper_lt(r,limit):return bool(r and r["upper95"]<limit)
        gate={"all_upper95_below_zero":upper_lt(overall,0),
              "newcomer_upper95_below_zero":upper_lt(early,0),
              "direct_target_upper95_below_zero":upper_lt(target,0),
              "established_upper95_below_0_001":upper_lt(established,.001),
              "zero_direction_violations":direction["global_club_prior"]==0,
              "prospective_asof_validation_available":False}
        def csv(name,data):ex.write_csv(a.out/name,data or [{"status":"insufficient_sample"}])
        csv("final_elo_metrics.csv",rows);csv("final_elo_paired_bootstrap.csv",pairs)
        csv("final_elo_calendar_quarters.csv",temporal);csv("final_elo_calibration.csv",calibration)
        csv("final_club_prior_diagnostics.csv",clubdiag)
        summary={"as_of":dt.date.fromordinal(cutoff).isoformat(),"rated_matches":len(meta),
            "completed_match_counts":{k:len(v) for k,v in periods.items()},
            "validation_start":dt.date.fromordinal(traincut+1).isoformat(),"holdout_start":dt.date.fromordinal(valcut+1).isoformat(),
            "models":list(labels),"global_parameters":GLOBAL,"coordinate_parameters":COORD,
            "club_prior_parameters":{"policy":"wide","shrinkage":25,"weight":1,"max_abs_offset":100,"min_prior_debuts":5},
            "nonzero_prior_players":len(off),"direction_violations":direction,
            "direct_prior_matches_holdout":sum(direct[i] for i in periods["holdout"]),
            "fresh_eligible_matches_holdout":sum(strict[i] for i in periods["holdout"]),
            "club_prior_gate":gate,"club_prior_all_gates_pass":all(gate.values()),
            "method":"Four fixed exact-date canonical replays on identical snapshot. Earlier validation-selected parameters frozen. Paired weekly block bootstrap, 2500 draws. Completed and rated experience reported separately.",
            "limitations":["Holdout already used in earlier research; not independent prospective evidence.",
               "Historical raw club tags and current abbreviation directory may reflect retrospective changes.",
               "Exact dates only inside canonical Elo replay; no player-level data exported.",
               "Birth-year inference follows existing canonical conventions, not fully reconstructed historical as-of data.",
               "Weekly blocks approximate dependence; shared player networks and multiple subgroup tests limit inference.",
               "No parameter retuning, no automatic production deployment. Club prior gate is a conservative research decision aid, not proof."]}
        (a.out/"final_elo_summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding="utf-8")
        print("Final four-model comparison complete; aggregates only.",flush=True)
    finally:scratch.unlink(missing_ok=True)
if __name__=="__main__":main()
