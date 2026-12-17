#!/usr/bin/env python3
"""Current club strength/depth research; two exact-date Elo replays, aggregate only.
Current directory affiliation is not historical membership. No production writes."""
from __future__ import annotations
import argparse, bisect, collections as C, datetime as dt, json, math, pathlib, shutil, sqlite3
import numpy as np
import research_elo_exact as ex
from research_player_experience import GLOBAL, trace_replay
from research_club_audit import norm

def load(root, file, key):
    return json.loads((root/file).read_text(encoding="utf-8"))[key]

def band(age):
    return "7-8" if age<9 else "9-10" if age<11 else "11-12" if age<13 else "13-14"

def peer_scores(pop, halfwidth=.5):
    """Equal-weight observed player percentiles, same gender, age at rating anchor.
    Leave self out; require >=50 peers; expand to +/-1 year only if necessary."""
    groups=C.defaultdict(list)
    for p,v in pop.items():groups[v["gender"]].append((v["age"],p,v["rating"]))
    out={}
    for group in groups.values():
        group.sort(); ages=[r[0] for r in group]
        for age,p,r in group:
            for width in (halfwidth,1.0):
                left=bisect.bisect_left(ages,age-width)
                right=bisect.bisect_right(ages,age+width)
                if right-left-1>=50:break
            if right-left-1<50:continue
            vals=np.asarray([v for _,q,v in group[left:right] if q!=p])
            pct=100*(np.sum(vals<r)+.5*np.sum(vals==r))/len(vals)
            out[p]=(float(pct),float(r-np.median(vals)),len(vals),width)
    return out

def summarize(players, pop, scores, prior_mean, prior_elite, prior_n, seed, bootstrap=True):
    """Player-weighted metrics; equal player influence, not match volume.
    CI is conditional resampling of observed players, not a posterior for latent skill."""
    ids=[p for p in players if p in scores]
    n=len(ids)
    if n<5:return None
    vals=np.asarray([scores[p][0] for p in ids]); residual=np.asarray([scores[p][1] for p in ids])
    elite=vals>=90; strong=vals>=75
    shrink=lambda x,k:float((n*x+k*prior_mean)/(n+k))
    mean=float(vals.mean())
    # Report shrunk mean and conditional resampling uncertainty. Fixed peer reference.
    boot=np.random.default_rng(seed).choice(vals,size=(1000,n),replace=True).mean(axis=1)
    boot=(n*boot+prior_n*prior_mean)/(n+prior_n)
    out={"eligible_players":n,"mean_peer_percentile":mean,"median_peer_percentile":float(np.median(vals)),
         "strength_shrunk":shrink(mean,prior_n),"strength_prior10":shrink(mean,10),
         "strength_prior40":shrink(mean,40),
         "conditional_bootstrap_low95":float(np.quantile(boot,.025)),
         "conditional_bootstrap_high95":float(np.quantile(boot,.975)),
         "mean_age_peer_elo_residual":float(residual.mean()),
         "median_age_peer_elo_residual":float(np.median(residual)),
         "median_raw_elo_at_last_rated_match":float(np.median([pop[p]["rating"] for p in ids])),
         "median_completed_career":float(np.median([pop[p]["completed"] for p in ids])),
         "median_completed_last365":float(np.median([pop[p]["recent365"] for p in ids])),
         "median_rd_at_last_rated_match":float(np.median([pop[p]["rd"] for p in ids])),
         "median_days_since_last_rated":float(np.median([pop[p]["idle"] for p in ids])),
         "elite_ratio":float(elite.mean()),"elite_ratio_shrunk":float((elite.sum()+prior_n*prior_elite)/(n+prior_n)),
         "strong_ratio":float(strong.mean()),"lower_quartile_percentile":float(np.quantile(vals,.25)),
         "upper_quartile_percentile":float(np.quantile(vals,.75))}
    # Suppress small cell counts and extreme order statistics. Ratios are aggregate
    # only and are omitted for small eligible samples.
    out["elite_count"]=int(elite.sum()) if elite.sum()>=5 else None
    out["strong_count"]=int(strong.sum()) if strong.sum()>=5 else None
    if n<10:
        for k in ("elite_ratio","elite_ratio_shrunk","strong_ratio"):out[k]=None
    return out

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--root",type=pathlib.Path,required=True)
    ap.add_argument("--birth-dates",type=pathlib.Path,required=True)
    ap.add_argument("--out",type=pathlib.Path,required=True)
    a=ap.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    db=a.root/"tennos.db"
    base=ex.module({})
    meta=ex.match_metadata(db,base)
    cutoff=max(m[3] for m in meta if m[3] and m[4]=="completed")
    completed=C.Counter();recent365=C.Counter();recent180=C.Counter()
    anchor={};last_completed={}
    for i,m in enumerate(meta):
        if not m[3] or m[3]>cutoff:continue
        for side,pid in enumerate(m[:2]):
            anchor[pid]=(2*i+side,m[3])
            if m[4]=="completed":
                completed[pid]+=1;last_completed[pid]=m[3]
                if m[3]>cutoff-365:recent365[pid]+=1
                if m[3]>cutoff-180:recent180[pid]+=1
    active=set(recent365)
    directory={int(p["playerId"]):p for p in load(a.root,"players.json","players") if p.get("playerId")}
    overrides=load(a.root,"player_club_overrides.json","overrides")
    entries=load(a.root,"club_abbrev_map.json","map")
    con=sqlite3.connect(f"file:{db}?mode=ro",uri=True);con.row_factory=sqlite3.Row
    clubs={r["club_id"]:dict(r) for r in con.execute("SELECT club_id,name,city,abbrev FROM clubs")}
    players={r["player_id"]:dict(r) for r in con.execute("SELECT player_id,birth_year,gender FROM players")}
    names=C.defaultdict(set)
    for cid,c in clubs.items():
        if norm(c["name"]):names[norm(c["name"])].add(cid)
    candidates=C.defaultdict(set);statuses=C.defaultdict(set)
    for e in entries:
        k=norm(e["abbrev"]);statuses[k].add(e.get("status"))
        if e.get("clubId") is not None:candidates[k].add(int(e["clubId"]))
        for v in e.get("matches") or []:
            if v.get("clubId") is not None:candidates[k].add(int(v["clubId"]))
    # Strict primary roster: source player directory, uniquely matched full name.
    # Alternate roster adds only latest unique raw tag or cached profile corroborated
    # by a candidate set and same tag. Never use it to override explicit directory.
    latest=C.defaultdict(lambda:(0,set()))
    for r in con.execute("""SELECT m.match_date,mp.player_id,mp.club_abbrev
      FROM matches m JOIN match_players mp ON m.match_id=mp.match_id
      WHERE m.result_type IN ('completed','retirement') AND m.winner_id IS NOT NULL AND m.loser_id IS NOT NULL
      AND mp.player_id IN (m.winner_id,m.loser_id)"""):
        pid=r["player_id"]
        if pid not in active:continue
        day=base.day_ordinal(r["match_date"]) or 0
        if not day or day>cutoff:continue
        tag=norm(r["club_abbrev"])
        if day>latest[pid][0]:latest[pid]=(day,{tag})
        elif day==latest[pid][0]:latest[pid][1].add(tag)
    primary=C.defaultdict(set);expanded=C.defaultdict(set);source=C.Counter();primary_by_pid={}
    for pid in active:
        d=directory.get(pid,{})
        name=norm(d.get("clubName"))
        ids=names.get(name,set())
        if name=="FERDI":source["directory_independent"]+=1;continue
        if len(ids)==1:
            cid=next(iter(ids))
            if d.get("clubId") in (None,cid):
                primary[cid].add(pid);expanded[cid].add(pid);primary_by_pid[pid]=cid
                source["directory_unique_name"]+=1;continue
        if name:
            source["directory_nonempty_unresolved"]+=1;continue
        day,tags=latest[pid]
        if day<=cutoff-365 or len(tags)!=1:
            source["no_reliable_latest_tag"]+=1;continue
        k=next(iter(tags))
        if k=="FERDI":source["latest_independent"]+=1;continue
        opts=candidates[k]&clubs.keys()
        if len(opts)==1 and statuses[k]=={"unique"}:
            cid=next(iter(opts));expanded[cid].add(pid);source["fallback_latest_unique_tag"]+=1;continue
        ov=overrides.get(str(pid),{})
        cid=ov.get("clubId")
        if cid in opts and norm(ov.get("abbrev"))==k:
            expanded[cid].add(pid);source["fallback_cached_profile"]+=1;continue
        source["unresolved"]+=1
    con.close()
    exact=base.load_birth_dates(a.birth_dates)
    if not exact:raise RuntimeError("Exact dates unavailable")
    # Primary age reference only exact dates or directory-known birth year,
    # not future-inferred birth years. Exact dates must agree with directory.
    known={}
    for p in active:
        y=players.get(p,{}).get("birth_year")
        if p in exact and (y is None or y==exact[p].year):known[p]=(exact[p],"exact")
        elif y and 1900<=y<=dt.date.fromordinal(cutoff).year:known[p]=(int(y),"year")
    del exact
    # Match-level gender from latest dated match is fallback only.
    raw={}
    eligibility=C.Counter()
    for pid in active:
        if pid not in anchor or pid not in known:eligibility["unknown_birth"]+=1;continue
        j,day=anchor[pid]
        b,bsource=known[pid];age=base.age_at(b,day);age_now=base.age_at(b,cutoff)
        gender=players.get(pid,{}).get("gender") or meta[j//2][6]
        if gender not in ("Erkek","Kadın"):eligibility["unknown_gender"]+=1;continue
        if not 7<=age<15 or not 7<=age_now<15:
            eligibility["outside_junior_age_range"]+=1;continue
        raw[pid]={"age":age,"age_now":age_now,"gender":gender,"birth_source":bsource,
                  "anchor":j,"idle":cutoff-day,"completed":completed[pid],
                  "recent365":recent365[pid],"recent180":recent180[pid]}
        eligibility["junior_known_age_gender"]+=1
    del known
    all_rows=[];segments=[];robust=[];population_stats=[];model_probs={}
    scratch=a.root/"club_strength_replay.db"
    shutil.copyfile(db,scratch)
    try:
        for model,params in [("global",GLOBAL),("production",{})]:
            probs,violations,bn,t=trace_replay(scratch,a.birth_dates,params,meta)
            valid=[i for i,m in enumerate(meta) if m[3] and cutoff-183<m[3]<=cutoff and m[4]=="completed"]
            model_probs[model]={"last183":ex.metric(probs,valid),"direction_violations":sum(violations.values())}
            model_pop={p:{**v,"rating":float(t[v["anchor"],4]),"rd":float(t[v["anchor"],5])} for p,v in raw.items()}
            del t,probs
            scenarios=[("main",5,365,False,primary),("min10",10,365,False,primary),
                       ("min20",20,365,False,primary),("recent180",5,180,False,primary),
                       ("exact_only",5,365,True,primary),("expanded_roster",5,365,False,expanded)]
            if model=="production":scenarios=scenarios[:1]
            for scenario,min_matches,days,exact_only,roster in scenarios:
                pop={p:v for p,v in model_pop.items() if v["completed"]>=min_matches and
                     (days==365 or v["recent180"]>0) and (not exact_only or v["birth_source"]=="exact")}
                scores=peer_scores(pop)
                if not scores:raise RuntimeError("Insufficient peer pool")
                ref=float(np.mean([v[0] for v in scores.values()]))
                elite=float(np.mean([v[0]>=90 for v in scores.values()]))
                population_stats.append({"model":model,"scenario":scenario,"peer_players":len(pop),"scored_players":len(scores),
                                         "peer_mean_percentile":ref,"peer_elite_rate":elite,
                                         "expanded_age_window_players":sum(v[3]>.5 for v in scores.values()),
                                         "exact_date_scored_players":sum(pop[p]["birth_source"]=="exact" for p in scores)})
                for cid,ps in roster.items():
                    if len(ps)<5:continue
                    s=summarize(ps,pop,scores,ref,elite,20,int(cid)+20261217)
                    if not s:continue
                    row={"model":model,"scenario":scenario,"club_id":cid,"club_name":clubs[cid]["name"],"city":clubs[cid]["city"],
                         "active_directory_or_fallback_players":len(ps),"scored_fraction":s["eligible_players"]/len(ps),**s}
                    row["ranking_eligible"]=s["eligible_players"]>=10
                    all_rows.append(row)
                    if scenario=="main" and model=="global":
                        for dimension,split in [("age",lambda v:band(v["age_now"])),("gender",lambda v:v["gender"])]:
                            groups=C.defaultdict(set)
                            for pid in ps:
                                if pid in scores:groups[split(pop[pid])].add(pid)
                            for label,sub in groups.items():
                                if len(sub)<5:continue
                                q=summarize(sub,pop,scores,ref,elite,20,int(cid)+20261217)
                                segments.append({"club_id":cid,"club_name":clubs[cid]["name"],"dimension":dimension,"segment":label,**q})
                        # Potential peer depth within current roster, not training attendance.
                        peers=[]
                        for pid in ps:
                            if pid not in scores:continue
                            peers.append(sum(q!=pid and q in scores and pop[q]["gender"]==pop[pid]["gender"]
                                             and abs(pop[q]["age_now"]-pop[pid]["age_now"])<=1
                                             and scores[q][0]>=75 for q in ps))
                        row["median_potential_strong_same_gender_age_peers"]=float(np.median(peers))
    finally:
        scratch.unlink(missing_ok=True)
    # Separate size from strength, depth from proportions; never synthesize a
    # weighted overall ranking or an education-quality score.
    for model,scenario in {(r["model"],r["scenario"]) for r in all_rows}:
        rs=[r for r in all_rows if r["model"]==model and r["scenario"]==scenario and r["ranking_eligible"]]
        rs.sort(key=lambda r:(-r["strength_shrunk"],r["club_id"]))
        for rank,r in enumerate(rs,1):r["strength_rank"]=rank
    main_rows=[r for r in all_rows if r["model"]=="global" and r["scenario"]=="main"]
    main_rows.sort(key=lambda r:(not r["ranking_eligible"],-r["strength_shrunk"]))
    for r in main_rows:
        cid=r["club_id"]
        comparison={"club_id":cid,"club_name":r["club_name"],"main_strength":r["strength_shrunk"],
                    "main_rank":r.get("strength_rank"),"main_n":r["eligible_players"]}
        for s in all_rows:
            if s["club_id"]!=cid:continue
            k=s["model"]+"_"+s["scenario"]
            comparison[k+"_strength"]=s["strength_shrunk"]
            comparison[k+"_rank"]=s.get("strength_rank")
            comparison[k+"_n"]=s["eligible_players"]
        robust.append(comparison)
    ex.write_csv(a.out/"club_strength_depth.csv",main_rows)
    ex.write_csv(a.out/"club_strength_sensitivity.csv",all_rows)
    ex.write_csv(a.out/"club_strength_robustness.csv",robust)
    ex.write_csv(a.out/"club_age_gender_segments.csv",segments)
    ex.write_csv(a.out/"club_peer_population.csv",population_stats)
    summary={"as_of":dt.date.fromordinal(cutoff).isoformat(),"rated_matches":len(meta),
       "active_completed365_players":len(active),"roster_source_counts":dict(source),
       "primary_roster_clubs":len(primary),"expanded_roster_clubs":len(expanded),
       "eligibility_counts":dict(eligibility),"main_reported_clubs":len(main_rows),
       "main_ranked_clubs":sum(r["ranking_eligible"] for r in main_rows),
       "elo_diagnostics":model_probs,"global_parameters":GLOBAL,
       "method":{"primary":"Directory full name uniquely resolved to club ID; excludes independent/unresolved from club rosters, not peer pool.",
       "activity":"At least one completed match in last 365 days at snapshot's latest completed date.",
       "age":"Exact or directory birth year, ages 7 to <15 both at last rated match and snapshot date.",
       "rating":"Last dated rated match post-update Elo, no future age-drift extrapolation.",
       "peer_reference":"Same gender, +/-0.5 years around age at last rating, min 50 other eligible players; fallback +/-1 year.",
       "main_experience":"At least five completed career matches. Each player receives equal weight.",
       "strength":"Mean peer percentile shrunk toward observed global mean with 20 pseudo-players (heuristic).",
       "depth":"Count and proportion of observed players >=75th and >=90th age/gender peer percentile; lower quartile and potential peer depth separately.",
       "publication":"At least 5 eligible players per club/segment for aggregates; rank at >=10; suppress counts <5.",
       "sensitivity":"10/20 career matches, 180-day activity, exact birth only, expanded roster, production replay; no optimization on holdout."},
       "limitations":["Snapshot directory may be stale; not historical membership or verified training attendance.",
       "Peer population represents observed TTF competition only; no comparison to all tennis players.",
       "Current last-match ratings have unequal freshness; percentile normalizes age, not all selection or activity effects.",
       "Bootstrap intervals condition on fixed ratings and reference pool; ignore rating estimation and network dependence; exploratory, not formal rank significance.",
       "Shrinkage prior strength and ranking threshold are provisional design choices; sensitivity reported.",
       "Small club counts are suppressed; depth counts are observed sample counts not complete roster estimates.",
       "Global Elo remains experimental; no claim of prospective performance or causal club development.",
       "No player IDs, names, birth dates or individual rows exported."]}
    (a.out/"club_strength_summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding="utf-8")
    print("Club strength and depth research complete; aggregate club outputs only.",flush=True)
if __name__=="__main__":main()
