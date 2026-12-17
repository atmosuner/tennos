#!/usr/bin/env python3
"""Club development: conditional observed rating change, not causal club effect.
No historical backfill from current roster. Exact dates used only inside Elo replay.
All outputs aggregate; no player identifiers or individual trajectories exported."""
from __future__ import annotations
import argparse, bisect, collections as C, datetime as dt, json, math, pathlib, shutil, sqlite3
import numpy as np
import research_elo_exact as ex
from research_player_experience import GLOBAL, trace_replay
from research_club_audit import norm

TRAIN=dt.date(2025,6,12).toordinal()
VAL=dt.date(2026,6,12).toordinal()
HORIZONS=(90,180,365)
MIN_CLUB=10

def read(root,name,key):
    return json.loads((root/name).read_text(encoding="utf-8"))[key]

def features(row, variant):
    # Only anchor-available covariates except explicitly descriptive volume model.
    a=row["age"]-11; r=row["rating_norm"]/200; n=math.log1p(row["career"])
    v=math.log1p(row["prior365"]); w=math.log1p(row["prior90"])
    d=row["rd"]/100; o=row["prior_opp_gap"]/200; g=row["gender"]=="Kadın"
    if variant=="age_only":return [a,a*a,float(g)]
    x=[a,a*a,r,r*r,n,n*n,v,w,d,o,float(g),row["past_trend"]/100,
       row["past_trend_missing"],row["anchor_idle"]/60,a*r,r*n,r*d,a*v]
    if variant=="realized_volume_diagnostic":
        x += [math.log1p(row["window_completed"]),row["elapsed"]/365,row["end_idle"]/60]
    return x

def fit(train,variant):
    X=np.asarray([features(r,variant) for r in train],float)
    y=np.asarray([r["adjusted_delta"] for r in train])
    # Equal total weight per player within training, despite overlapping windows.
    c=C.Counter(r["pid"] for r in train)
    w=np.asarray([1/c[r["pid"]] for r in train],float);w/=w.mean()
    mu=np.average(X,axis=0,weights=w);sd=np.sqrt(np.average((X-mu)**2,axis=0,weights=w))
    sd[sd<1e-8]=1
    Z=np.column_stack([np.ones(len(X)),(X-mu)/sd])
    penalty=np.eye(Z.shape[1])*10;penalty[0,0]=0
    beta=np.linalg.solve(Z.T@(w[:,None]*Z)+penalty,Z.T@(w*y))
    return mu,sd,beta

def predict(rows,variant,model):
    mu,sd,beta=model
    X=np.asarray([features(r,variant) for r in rows],float)
    return np.column_stack([np.ones(len(X)),(X-mu)/sd])@beta

def metrics(rows,pred):
    if not rows:return {}
    y=np.asarray([r["adjusted_delta"] for r in rows]);err=y-pred
    return {"windows":len(rows),"players":len({r["pid"] for r in rows}),
      "mae":float(np.mean(abs(err))),"rmse":float(np.sqrt(np.mean(err**2))),
      "mean_error":float(err.mean()),"mean_actual_adjusted_delta":float(y.mean()),
      "mean_predicted_adjusted_delta":float(np.mean(pred))}

def summarize(rows,pred,seed):
    n=len(rows)
    if n<MIN_CLUB:return None
    raw=np.asarray([r["raw_delta"] for r in rows]);adjusted=np.asarray([r["adjusted_delta"] for r in rows])
    err=adjusted-pred
    rng=np.random.default_rng(seed)
    boot=err[rng.integers(0,n,(1500,n))].mean(axis=1)
    # Provisional shrinkage around zero; no tuned club factor yet.
    return {"players":n,"mean_raw_elo_change":float(raw.mean()),"median_raw_elo_change":float(np.median(raw)),
      "mean_age_adjusted_change":float(adjusted.mean()),"mean_expected_adjusted_change":float(np.mean(pred)),
      "mean_development_residual":float(err.mean()),"median_development_residual":float(np.median(err)),
      "residual_prior10":float(err.sum()/(n+10)),"residual_prior20":float(err.sum()/(n+20)),
      "residual_prior40":float(err.sum()/(n+40)),
      "conditional_low95":float(np.quantile(boot,.025)),"conditional_high95":float(np.quantile(boot,.975)),
      "share_above_expected":float(np.mean(err>0)),"share_above_expected_50":float(np.mean(err>50)),
      "median_window_matches":float(np.median([r["window_completed"] for r in rows])),
      "median_start_elo":float(np.median([r["rating"] for r in rows])),
      "median_start_career":float(np.median([r["career"] for r in rows])),
      "median_age":float(np.median([r["age"] for r in rows])),
      "median_elapsed_days":float(np.median([r["elapsed"] for r in rows]))}

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--root",type=pathlib.Path,required=True)
    ap.add_argument("--birth-dates",type=pathlib.Path,required=True)
    ap.add_argument("--out",type=pathlib.Path,required=True)
    a=ap.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    db=a.root/"tennos.db"; mod=ex.module(GLOBAL)
    meta=ex.match_metadata(db,mod)
    cutoff=max(m[3] for m in meta if m[3] and m[4]=="completed")
    directory={int(p["playerId"]):p for p in read(a.root,"players.json","players") if p.get("playerId")}
    entries=read(a.root,"club_abbrev_map.json","map")
    con=sqlite3.connect(f"file:{db}?mode=ro",uri=True);con.row_factory=sqlite3.Row
    clubs={r["club_id"]:dict(r) for r in con.execute("SELECT club_id,name,city FROM clubs")}
    known={r["player_id"]:r["birth_year"] for r in con.execute("SELECT player_id,birth_year FROM players") if r["birth_year"]}
    names=C.defaultdict(set)
    for cid,c in clubs.items():
        if norm(c["name"]):names[norm(c["name"])].add(cid)
    current={}
    for pid,d in directory.items():
        opts=names.get(norm(d.get("clubName")),set())
        if len(opts)==1:
            cid=next(iter(opts))
            if d.get("clubId") in (None,cid):current[pid]=cid
    tags=C.defaultdict(set);statuses=C.defaultdict(set)
    for e in entries:
        k=norm(e["abbrev"]);statuses[k].add(e.get("status"))
        if e.get("clubId") is not None:tags[k].add(int(e["clubId"]))
        for v in e.get("matches") or []:
            if v.get("clubId") is not None:tags[k].add(int(v["clubId"]))
    unique={k:next(iter(v)) for k,v in tags.items() if len(v)==1 and statuses[k]=={"unique"} and next(iter(v)) in clubs}
    # Strict supplementary evidence: unique raw tag and scrape timestamp within
    # 30 days after match. Same-day conflicts invalidate evidence.
    raw=C.defaultdict(set);fresh=C.defaultdict(set)
    for r in con.execute("""SELECT m.match_date,mp.player_id,mp.club_abbrev,t.scraped_at
      FROM matches m JOIN match_players mp ON m.match_id=mp.match_id
      LEFT JOIN tournaments t ON t.tournament_id=m.tournament_id
      WHERE m.result_type IN ('completed','retirement') AND m.winner_id IS NOT NULL AND m.loser_id IS NOT NULL
      AND mp.player_id IN (m.winner_id,m.loser_id)"""):
        day=mod.day_ordinal(r["match_date"])
        if not day or day>cutoff:continue
        key=(r["player_id"],day);tag=norm(r["club_abbrev"])
        raw[key].add(tag)
        try:sd=dt.datetime.fromisoformat(str(r["scraped_at"]).replace("Z","+00:00")).date().toordinal()
        except (ValueError,TypeError):continue
        if 0<=sd-day<=30:fresh[key].add(tag)
    con.close()
    scratch=a.root/"club_development_replay.db";shutil.copyfile(db,scratch)
    try:probs,violations,bn,t=trace_replay(scratch,a.birth_dates,GLOBAL,meta)
    finally:scratch.unlink(missing_ok=True)
    # Latest post-completed-match Elo state. Ratings include retirement updates
    # that occurred before that anchor. Experience counts completed matches only.
    hist=C.defaultdict(list)
    for i,m in enumerate(meta):
        if not m[3] or m[3]>cutoff or m[4]!="completed":continue
        for side,pid in enumerate(m[:2]):
            if pid not in known:continue
            j=2*i+side
            hist[pid].append((m[3],float(t[j,4]),float(t[j,5]),float(t[j,2]),m[6]))
    del t,probs
    # Chronological grid, plus exact validation/cutoff endpoints.
    first=min(m[3] for m in meta if m[3])
    ends=sorted(set([TRAIN,VAL,cutoff,cutoff-90]+list(range(cutoff,first,-90))))
    all_rows={h:[] for h in HORIZONS};coverage=C.Counter()
    for pid,hs in hist.items():
        birth=known[pid]
        if not 1900<=birth<=dt.date.fromordinal(cutoff).year:continue
        days=[v[0] for v in hs]
        for h in HORIZONS:
            for end in ends:
                start=end-h
                if end<=TRAIN:period="train"
                elif start>=TRAIN and end<=VAL:period="validation"
                elif end==cutoff:period="snapshot"
                elif h==90 and end==cutoff-90:period="previous90"
                else:continue
                ix=bisect.bisect_right(days,start)-1;iy=bisect.bisect_right(days,end)-1
                if ix<4 or iy<=ix:continue
                if start-days[ix]>60 or end-days[iy]>60 or iy-ix<3:continue
                if days[iy]-days[ix]<max(30,h-60):continue
                age=mod.age_at(birth,days[ix]);age_end=mod.age_at(birth,days[iy])
                if not 7<=age<15 or not 7<=age_end<15:continue
                gender=hs[ix][4]
                if gender not in ("Erkek","Kadın"):continue
                old=bisect.bisect_right(days,days[ix]-90)-1
                past=hs[ix][1]-hs[old][1]-(mod.age_offset(age)-mod.age_offset(mod.age_at(birth,days[old]))) if old>=0 and days[ix]-days[old]<=180 else 0.
                missing=float(old<0 or days[ix]-days[old]>180)
                j365=bisect.bisect_right(days,days[ix]-365)
                j90=bisect.bisect_right(days,days[ix]-90)
                prior=hs[j365:ix+1]
                oppgap=float(np.mean([x[3]-x[1] for x in prior]))
                raw_delta=hs[iy][1]-hs[ix][1]
                adjusted=raw_delta-(mod.age_offset(age_end)-mod.age_offset(age))
                club=current.get(pid)
                stable=False;strict=False
                # Only needed for retrospective club diagnostics; no club enters model.
                if period in ("snapshot","previous90") and club is not None:
                    observed=set(days[ix:iy+1])
                    stable=all(len(raw[pid,d])==1 and unique.get(next(iter(raw[pid,d])))==club for d in observed)
                    strict=stable and len(observed)>=3 and all(fresh[pid,d]==raw[pid,d] for d in observed)
                row={"pid":pid,"period":period,"end":end,"club":club if period in ("snapshot","previous90") else None,
                     "stable":stable,"strict":strict,"age":age,"gender":gender,"rating":hs[ix][1],
                     "rating_norm":hs[ix][1]-1500-mod.age_offset(age),"rd":hs[ix][2],"career":ix+1,
                     "prior365":ix-j365+1,"prior90":ix-j90+1,"prior_opp_gap":oppgap,
                     "past_trend":past,"past_trend_missing":missing,"anchor_idle":start-days[ix],
                     "end_idle":end-days[iy],"window_completed":iy-ix,"elapsed":days[iy]-days[ix],
                     "raw_delta":raw_delta,"adjusted_delta":adjusted}
                all_rows[h].append(row)
                coverage[h,period]+=1
    model_rows=[];club_rows=[];segment_rows=[];repeat_rows=[];calibration=[]
    variants=("age_only","anchor_adjusted","realized_volume_diagnostic")
    for h,rows in all_rows.items():
        train=[r for r in rows if r["period"]=="train"]
        if len(train)<100:raise RuntimeError("Insufficient training windows")
        for variant in variants:
            model=fit(train,variant)
            for period in ("train","validation","snapshot","previous90"):
                group=[r for r in rows if r["period"]==period]
                if not group:continue
                pred=predict(group,variant,model)
                model_rows.append({"horizon":h,"model":variant,"period":period,**metrics(group,pred)})
                if variant=="anchor_adjusted" and period in ("validation","snapshot"):
                    for typ,fn in [("age",lambda r: str(int(r["age"]))),("career",lambda r:"5-9" if r["career"]<10 else "10-19" if r["career"]<20 else "20-49" if r["career"]<50 else "50+")]:
                        buckets=C.defaultdict(list)
                        for i,r in enumerate(group):buckets[fn(r)].append(i)
                        for k,ii in buckets.items():
                            if len(ii)>=100:calibration.append({"horizon":h,"period":period,"type":typ,"segment":k,
                                **metrics([group[i] for i in ii],pred[ii])})
                if period not in ("snapshot","previous90") or variant=="age_only":continue
                for policy in ("current_roster","consistent_raw_tags","recent_scrape_supported"):
                    by=C.defaultdict(list)
                    for i,r in enumerate(group):
                        if r["club"] is None:continue
                        if policy=="consistent_raw_tags" and not r["stable"]:continue
                        if policy=="recent_scrape_supported" and not r["strict"]:continue
                        by[r["club"]].append(i)
                    # Only one observation per player at each fixed endpoint.
                    for cid,ix in by.items():
                        sub=[group[i] for i in ix]
                        s=summarize(sub,pred[ix],int(cid)+h+20261217)
                        if s is None:continue
                        item={"horizon":h,"period":period,"model":variant,"affiliation_policy":policy,
                              "club_id":cid,"club_name":clubs[cid]["name"],"city":clubs[cid]["city"],**s}
                        club_rows.append(item)
                        if h==180 and period=="snapshot" and variant=="anchor_adjusted" and policy=="current_roster":
                            for typ,fn in [("age",lambda r:"7-8" if r["age"]<9 else "9-10" if r["age"]<11 else "11-12" if r["age"]<13 else "13-14"),
                                           ("gender",lambda r:r["gender"]),("experience",lambda r:"5-19" if r["career"]<20 else "20+")]:
                                buckets=C.defaultdict(list)
                                for i in ix:buckets[fn(group[i])].append(i)
                                for label,ii in buckets.items():
                                    q=summarize([group[i] for i in ii],pred[ii],int(cid)+h+20261217)
                                    if q:segment_rows.append({"club_id":cid,"club_name":clubs[cid]["name"],"type":typ,"segment":label,**q})
        # Affiliation coverage counted without revealing individual affiliations.
        snapshot=[r for r in rows if r["period"]=="snapshot"]
        for policy,test in [("current_roster",lambda r:r["club"] is not None),("consistent_raw_tags",lambda r:r["stable"]),("recent_scrape_supported",lambda r:r["strict"])]:
            sub=[r for r in snapshot if test(r)]
            repeat_rows.append({"horizon":h,"affiliation_policy":policy,"eligible_players":len(sub),
                                "clubs_with_at_least10":sum(n>=10 for n in C.Counter(r["club"] for r in sub).values())})
    # rank only exploratory within model/horizon/policy. Not causal league table.
    groups=C.defaultdict(list)
    for r in club_rows:groups[r["horizon"],r["period"],r["model"],r["affiliation_policy"]].append(r)
    for rs in groups.values():
        rs.sort(key=lambda r:(-r["residual_prior20"],r["club_id"]))
        for rank,r in enumerate(rs,1):r["exploratory_rank"]=rank
    def csv(name,rows):ex.write_csv(a.out/name,rows or [{"status":"insufficient_sample"}])
    csv("development_model_validation.csv",model_rows)
    csv("club_development_residuals.csv",club_rows)
    csv("club_development_segments.csv",segment_rows)
    csv("development_affiliation_coverage.csv",repeat_rows)
    csv("development_calibration.csv",calibration)
    summary={"as_of":dt.date.fromordinal(cutoff).isoformat(),"rated_matches":len(meta),
      "horizons_days":HORIZONS,"window_counts":[{"horizon":h,"period":p,"windows":n} for (h,p),n in sorted(coverage.items())],
      "train_end":"2025-06-12","validation_end":"2026-06-12","minimum_club_players":MIN_CLUB,
      "method":{"target":"Last completed match post-Elo minus anchor completed match post-Elo, less canonical age offset change using birth year.",
      "model":"Ridge regression, equal total player weight in training; separate horizon models; no club feature.",
      "eligibility":"At least 5 completed matches at anchor and 3 more in window; anchor/end max 60 days stale; ages 7 to <15.",
      "main":"Anchor covariates only: age, gender, normalized initial rating, RD, experience, prior activity, prior opponent gap, prior trend.",
      "volume_diagnostic":"Includes realized match count and elapsed duration; retrospective conditioning, NOT predictive or causal.",
      "affiliation":"Current directory roster is a snapshot grouping; consistent raw tags and <=30 day scrape support are stricter diagnostics, not proven memberships.",
      "shrinkage":"Residual mean shrunk to zero with 10/20/40 pseudo-players. Conditional bootstrap intervals, exploratory.",
      "validation":"Chronological club-free baseline; final 365-day window overlaps validation. Recent 90-day comparison is descriptive. No club factor trained or deployed."},
      "limitations":["Returning-player selection: windows with insufficient matches excluded. Observed changes are not latent skill or coaching effects.",
      "Retrospective current roster can reflect transfers and selection into clubs. Even raw tags can be updated after the fact.",
      "Birth-year approximation for club features; exact birth dates only inside Elo replay.",
      "Overlapping historical windows and shared match network reduce statistical independence. Bootstrap intervals ignore these dependencies.",
      "Prior opponent gap is observed against own post-match Elo, computed only from past matches.",
      "Age adjustment uses fixed age curve, not a causal development model. Activity and rating mechanics can drive residuals.",
      "No player-level output, no new scraping, no production writes."]}
    (a.out/"club_development_summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding="utf-8")
    print("Development research complete; aggregate outputs only.",flush=True)
if __name__=="__main__":main()
