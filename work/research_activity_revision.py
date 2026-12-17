#!/usr/bin/env python3
"""Activity / evidence revision, aggregate only. Exact dates only inside Elo replay.
Confidence diagnostic is conditional on future opponent ratings, not latent skill truth.
No production changes, no current-roster backfill into training."""
from __future__ import annotations
import argparse, bisect, collections as C, datetime as dt, json, math, pathlib, shutil, sqlite3
import numpy as np
from scipy.optimize import minimize
import research_elo_exact as ex
from research_player_experience import GLOBAL, trace_replay
from research_club_strength import peer_scores, load
from research_club_audit import norm
TRAIN=dt.date(2025,6,12).toordinal()
VAL=dt.date(2026,6,12).toordinal()
H=(30,90,180,365)

def state(hist,day,rd):
    ds=[v[0] for v in hist]; n=len(ds)
    recent=[n-bisect.bisect_right(ds,day-h) for h in H]
    prior90=recent[2]-recent[1];prior180=recent[3]-recent[2]
    decay=0.;opp=C.defaultdict(float)
    for d,o in hist:
        g=day-d
        if g>1095:continue
        w=2**(-g/180);decay+=w;opp[o]+=w
    cap=sum(min(v,2.) for v in opp.values())
    div=decay**2/sum(v*v for v in opp.values()) if opp else 0.
    idle=day-ds[-1] if n else 730
    trend=math.log((recent[1]+1)/(prior90+1))
    return [n,*recent,prior90,prior180,decay,cap,div,idle,rd,trend]

def feature(x,mode):
    n,m30,m90,m180,m365,p90,p180,dec,cap,div,idle,rd,trend=x
    # RD alone already includes experience and time since last rated match.
    if mode=="constant":return []
    if mode=="rd":return [math.log(max(rd,1)/75)]
    if mode=="activity":return [math.log1p(n),math.log1p(dec),math.log1p(cap),math.log1p(idle/30)]
    if mode=="rd_activity":return [math.log(max(rd,1)/75),math.log1p(dec),math.log1p(idle/30)]
    return [math.log(max(rd,1)/75),math.log1p(n),math.log1p(m30),math.log1p(m90),math.log1p(m180),math.log1p(m365),
            math.log1p(cap),math.log1p(div),math.log1p(idle/30),trend]

def design(X,mode):
    if mode=="constant":return np.ones((len(X),1))
    return np.column_stack([np.ones(len(X)),np.asarray([feature(x,mode) for x in X])])
def fit(X,y,mode):
    Z=design(X,mode)
    # QML for squared standardized win residual, not an estimated probability
    # that rating is correct. Ridge, bounds, and calibration chosen in validation.
    def fun(b):
        eta=np.clip(Z@b,-2.3,2.3);v=np.exp(eta)
        return float(np.mean(eta+y/v)+.002*np.sum(b[1:]**2))
    b=minimize(fun,np.zeros(Z.shape[1]),method="L-BFGS-B",bounds=[(-2,2)]*Z.shape[1]).x
    return b
def predict(X,mode,b):
    return np.exp(np.clip(design(X,mode)@b,-2.3,2.3))
def qm(y,v):
    return float(np.mean(np.log(v)+y/v))
def metrics(y,v):
    return {"n":len(y),"mean_observed_squared_z":float(np.mean(y)),"mean_predicted":float(np.mean(v)),
      "quasi_log_score":qm(y,v),"mae":float(np.mean(abs(y-v)))}

def main():
    p=argparse.ArgumentParser();p.add_argument("--root",type=pathlib.Path,required=True)
    p.add_argument("--birth-dates",type=pathlib.Path,required=True);p.add_argument("--out",type=pathlib.Path,required=True)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    db=a.root/"tennos.db";mod=ex.module(GLOBAL);meta=ex.match_metadata(db,mod)
    cutoff=max(m[3] for m in meta if m[3] and m[4]=="completed")
    scratch=a.root/"activity_private.db";shutil.copyfile(db,scratch)
    try:
        base,viol,bn,t=trace_replay(scratch,a.birth_dates,GLOBAL,meta)
        with sqlite3.connect(db) as con:
            known={p:y for p,y in con.execute("SELECT player_id,birth_year FROM players") if y}
            clubs={c:(name,city) for c,name,city in con.execute("SELECT club_id,name,city FROM clubs")}
        names=C.defaultdict(set)
        for c,(name,city) in clubs.items():
            names[norm(name)].add(c)
        roster={}
        for d in load(a.root,"players.json","players"):
            pid=d.get("playerId");opts=names.get(norm(d.get("clubName")),set())
            if pid is not None and len(opts)==1 and norm(d.get("clubName"))!="FERDI":
                c=next(iter(opts))
                if d.get("clubId") in (None,c):roster[int(pid)]=c
        hist=C.defaultdict(list);per=C.defaultdict(list);anchor={};F=np.zeros((2*len(meta),13))
        for i,m in enumerate(meta):
            day=m[3]
            if not day or day>cutoff:continue
            for s,(pid,opp) in enumerate(((m[0],m[1]),(m[1],m[0]))):
                j=2*i+s
                F[j]=state(hist[pid],day,t[j,1])
                anchor[pid]=(j,day,m[6])
                if m[4]=="completed":per[pid].append(j)
            if m[4]=="completed":
                hist[m[0]].append((day,m[1]));hist[m[1]].append((day,m[0]))
        # Nonoverlapping five-match windows; anchor before first upcoming match.
        # Birth year only for age drift proxy; condition on actual future opponents.
        windows=[]
        for pid,js in per.items():
            b=known.get(pid)
            if not b:continue
            for k in range(0,len(js)-4,5):
                j=js[k];d=meta[j//2][3];future=js[k:k+5];end=meta[future[-1]//2][3]
                if end-d>90:continue
                split=0 if end<=TRAIN else 1 if d>TRAIN and end<=VAL else 2 if d>VAL and end<=cutoff else -1
                if split<0:continue
                age=mod.age_at(b,d)
                if not 7<=age<15:continue
                x=F[j];growth=mod.activity_factor(int(x[4]))
                # Approximation: freeze age-growth activity at anchor, no future
                # updates or future play-up share.
                ps=[];ys=[]
                for jj in future:
                    fd=meta[jj//2][3]
                    r=t[j,0]+(mod.age_offset(mod.age_at(b,fd))-mod.age_offset(age))*growth
                    ps.append(mod.expected(r,t[jj,2]));ys.append(t[jj,6])
                ps=np.asarray(ps);ys=np.asarray(ys)
                z2=float((ys-ps).sum()**2/max(.05,np.sum(ps*(1-ps))))
                windows.append((j,split,z2))
        A=np.asarray(windows);X=F[A[:,0].astype(int)];Y=A[:,2];split=A[:,1].astype(int)
        modes=("constant","rd","activity","rd_activity","full")
        fitted={};validation=[];preds={}
        for mode in modes:
            b=fit(X[split==0],Y[split==0],mode);fitted[mode]=b;preds[mode]=predict(X,mode,b)
            for sp,label in enumerate(("train","validation","holdout")):
                ix=split==sp;validation.append({"model":mode,"period":label,**metrics(Y[ix],preds[mode][ix])})
        # Only promote additional evidence if validation beats RD by >=1% of
        # baseline magnitude; use simplest model otherwise. Constant included.
        scores={r["model"]:r["quasi_log_score"] for r in validation if r["period"]=="validation"}
        simple=min(("constant","rd"),key=lambda k:scores[k]);best=min(modes,key=lambda k:scores[k])
        selected=best if scores[simple]-scores[best]>.01*max(abs(scores[simple]),.1) else simple
        segments=[]
        for sp,label in enumerate(("validation","holdout"),1):
            groups={"all":np.ones(len(X),bool),"career_0_4":X[:,0]<5,"career_5_19":(X[:,0]>=5)&(X[:,0]<20),
                "career_20plus":X[:,0]>=20,"recent90_zero":X[:,2]==0,"recent180_zero":X[:,3]==0,
                "recent365_1_4":(X[:,4]>=1)&(X[:,4]<=4),"established_low_activity":(X[:,0]>=20)&(X[:,4]<=4),
                "idle_90plus":X[:,10]>=90,"idle_180plus":X[:,10]>=180,
                "trend_declining":X[:,12]<-math.log(2),"trend_increasing":X[:,12]>math.log(2)}
            for key,g in groups.items():
                ix=(split==sp)&g
                if ix.sum()<100:continue
                for mode in modes:segments.append({"period":label,"segment":key,"model":mode,**metrics(Y[ix],preds[mode][ix])})
        # Shadow age growth activity alternatives; identical canonical replay
        # other than the rolling activity function inputs. Count decayed rated
        # matches within 365 days, with historical-only data at match time.
        orig=ex.SOURCE_TEXT;replays={"global":base};vcounts={"global":sum(viol.values())}
        needle="n_recent = len(days) - bisect.bisect_right(days, day - 365)"
        if orig.count(needle)!=1:raise RuntimeError("Canonical activity patch mismatch")
        for half in (90,180):
            repl=f"n_recent = sum(2 ** (-(day - x) / {half}) for x in days[bisect.bisect_right(days, day - 365):])"
            ex.SOURCE_TEXT=orig.replace(needle,repl)
            try:
                pp,v,_=ex.replay(scratch,a.birth_dates,GLOBAL,meta);replays["decay_"+str(half)]=pp;vcounts["decay_"+str(half)]=sum(v.values())
            finally:ex.SOURCE_TEXT=orig
        elo=[];paired=[]
        for period,lo,hi in (("validation",TRAIN,VAL),("holdout",VAL,cutoff)):
            ix=[i for i,m in enumerate(meta) if m[3] and lo<m[3]<=hi and m[4]=="completed"]
            gs={"all":ix,"career_min_0_4":[i for i in ix if min(F[2*i,0],F[2*i+1,0])<5],
              "career_both20plus":[i for i in ix if min(F[2*i,0],F[2*i+1,0])>=20],
              "either_established_low_activity":[i for i in ix if any(F[j,0]>=20 and F[j,4]<=4 for j in (2*i,2*i+1))],
              "either_idle90plus":[i for i in ix if max(F[2*i,10],F[2*i+1,10])>=90]}
            for g,ids in gs.items():
                if len(ids)<100:continue
                for label,pp in replays.items():
                    mm=ex.metric(pp,ids);elo.append({"period":period,"segment":g,"model":label,**mm,"direction_violations":vcounts[label]})
                    if period=="holdout" and label!="global":paired.append({"segment":g,"model":label,"n":len(ids),**ex.paired_ci(base,pp,ids,meta,repeats=1000)})
        # Club snapshot: preserve old baseline population/peer anchors exactly,
        # vary only evidence weighting and roster activity eligibility.
        raw={};snap={};coverage=C.Counter()
        for pid,(j,day,g) in anchor.items():
            h=hist[pid];rd=min(GLOBAL["RD_START"],math.sqrt(t[j,5]**2+GLOBAL["RD_GROWTH"]**2*(cutoff-day)))
            x=np.asarray(state(h,cutoff,rd));b=known.get(pid)
            if not b or g not in ("Erkek","Kadın"):continue
            age=mod.age_at(b,day);age_now=mod.age_at(b,cutoff)
            if not 7<=age<15 or not 7<=age_now<15:continue
            snap[pid]=x
            if x[4]<1 or x[0]<5:continue
            raw[pid]={"age":age,"gender":g,"rating":float(t[j,4])}
        scores_peer=peer_scores(raw)
        ref=float(np.mean([v[0] for v in scores_peer.values()]))
        eligible=list(scores_peer);SX=np.asarray([snap[p] for p in eligible])
        vv=predict(SX,selected,fitted[selected])
        # Relative variance weighting only, capped [0.25, 1], normalized so
        # best observed quintile has weight 1. No absolute confidence claim.
        benchmark=float(np.quantile(vv,.2))
        learned={p:float(np.clip(benchmark/v,.25,1)) for p,v in zip(eligible,vv)}
        by=C.defaultdict(list);all_roster=C.defaultdict(list)
        for pid,c in roster.items():
            if pid in snap:all_roster[c].append(pid)
            if pid in scores_peer:by[c].append(pid)
        clubrows=[];activity_rows=[]
        for c,ps in by.items():
            if len(ps)<5:continue
            pct=np.asarray([scores_peer[p][0] for p in ps]);xx=np.asarray([snap[p] for p in ps])
            for mode in ("equal365","equal180","equal90","rd_weighted","learned_weighted","decay_weighted"):
                mask=np.ones(len(ps),bool);w=np.ones(len(ps))
                if mode=="equal180":mask=xx[:,3]>0
                elif mode=="equal90":mask=xx[:,2]>0
                elif mode=="rd_weighted":w=np.clip((GLOBAL["RD_MIN"]/xx[:,11])**2,.25,1)
                elif mode=="learned_weighted":w=np.asarray([learned[p] for p in ps])
                elif mode=="decay_weighted":w=np.clip(xx[:,7]/8,.25,1)
                n=int(mask.sum())
                if n<5:continue
                z=pct[mask];w=w[mask];mass=float(w.sum());ess=mass**2/float((w*w).sum())
                # Keep shrinkage mass distinct from Kish effective sample size.
                mean=float(np.average(z,weights=w));shrunk=(mass*mean+20*ref)/(mass+20)
                strong=z>=75;elite=z>=90
                clubrows.append({"club_id":c,"club_name":clubs[c][0],"city":clubs[c][1],"mode":mode,
                    "players":n,"evidence_mass":mass,"effective_n":ess,"mean_percentile":mean,
                    "strength_shrunk":shrunk,"strong_ratio_weighted":float(np.average(strong,weights=w)) if n>=10 else None,
                    "elite_ratio_weighted":float(np.average(elite,weights=w)) if n>=10 else None,
                    "strong_count":int(strong.sum()) if strong.sum()>=5 else None,
                    "elite_count":int(elite.sum()) if elite.sum()>=5 else None,
                    "strong_evidence_mass":float(w[strong].sum()) if strong.sum()>=5 else None,
                    "elite_evidence_mass":float(w[elite].sum()) if elite.sum()>=5 else None})
            # Activity of all observed junior club players, including low career
            # counts and inactive players; no inference about training.
            allps=all_roster[c];ax=np.asarray([snap[p] for p in allps])
            def sup(n):return int(n) if n>=5 else None
            activity_rows.append({"club_id":c,"club_name":clubs[c][0],"observed_junior_roster":len(allps),
              "eligible_strength":len(ps),"active365":sup((ax[:,4]>0).sum()),"active180":sup((ax[:,3]>0).sum()),
              "active90":sup((ax[:,2]>0).sum()),"active30":sup((ax[:,1]>0).sum()),
              "career_20plus_inactive180":sup(((ax[:,0]>=20)&(ax[:,3]==0)).sum()),
              "career_20plus_low365":sup(((ax[:,0]>=20)&(ax[:,4]<=4)).sum()),
              "median_recent90":float(np.median(ax[:,2])),"median_recent180":float(np.median(ax[:,3])),
              "median_recent365":float(np.median(ax[:,4])),"median_current_rd":float(np.median(ax[:,11])),
              "median_activity_trend":float(np.median(ax[:,12]))})
        for mode in {r["mode"] for r in clubrows}:
            rs=sorted([r for r in clubrows if r["mode"]==mode and r["players"]>=10],key=lambda r:-r["strength_shrunk"])
            for rank,r in enumerate(rs,1):r["rank"]=rank
        # Development sensitivity: current roster, fixed 180/365 day windows,
        # use only historical completed state for initial rating, and evaluate
        # residual by recent activity change, with chronological baseline fit.
        # No causal attribution and no club-specific model.
        dev=[];devrows=[]
        for h in (180,365):
            for pid,js in per.items():
                if pid not in known:continue
                days=[meta[j//2][3] for j in js]
                for end in sorted(set(list(range(cutoff,days[0],-180))+[TRAIN,VAL])):
                    start=end-h;sp=0 if end<=TRAIN else 1 if start>=TRAIN and end<=VAL else 2 if end==cutoff else -1
                    if sp<0:continue
                    i=bisect.bisect_right(days,start)-1;k=bisect.bisect_right(days,end)-1
                    if i<4 or k-i<3 or start-days[i]>60 or end-days[k]>60:continue
                    age=mod.age_at(known[pid],days[i]);age2=mod.age_at(known[pid],days[k])
                    if not 7<=age<15 or not 7<=age2<15:continue
                    j=js[i];jj=js[k];x=F[j];x2=F[jj]
                    target=float(t[jj,4]-t[j,4]-(mod.age_offset(age2)-mod.age_offset(age)))
                    f=[age,age*age,(t[j,4]-1500-mod.age_offset(age))/200,math.log1p(i+1),
                       x[11]/100,math.log1p(x[4]),float(meta[j//2][6]=="Kadın")]
                    ff=f+[math.log1p(x[1]),math.log1p(x[2]),math.log1p(x[3]),x[12],math.log1p(x[10]/30)]
                    # Retrospective-only diagnostic: realized future activity
                    # changes. Cannot be used for prediction.
                    fd=ff+[math.log1p(k-i),math.log1p(x2[2])-math.log1p(x[2]),x2[12]-x[12]]
                    dev.append((h,pid,sp,target,f,ff,fd))
        for h in (180,365):
            rr=[r for r in dev if r[0]==h]
            for mode,col in (("base",4),("anchor_activity",5),("realized_activity_diagnostic",6)):
                Xd=np.asarray([r[col] for r in rr]);yd=np.asarray([r[3] for r in rr]);sd=np.asarray([r[2] for r in rr]);tr=sd==0
                if tr.sum()<100:continue
                mu=Xd[tr].mean(axis=0);sig=Xd[tr].std(axis=0);sig[sig<1e-8]=1
                Z=np.column_stack([np.ones(len(Xd)),(Xd-mu)/sig]);pen=np.eye(Z.shape[1])*10;pen[0,0]=0
                beta=np.linalg.solve(Z[tr].T@Z[tr]+pen,Z[tr].T@yd[tr]);res=yd-Z@beta
                for sp,label in ((1,"validation"),(2,"snapshot")):
                    ix=sd==sp
                    if ix.sum():devrows.append({"horizon":h,"mode":mode,"period":label,"n":int(ix.sum()),"rmse":float(np.sqrt(np.mean(res[ix]**2))),"mean_residual":float(res[ix].mean())})
                cc=C.defaultdict(list)
                for i,r in enumerate(rr):
                    if r[2]==2 and r[1] in roster:cc[roster[r[1]]].append(i)
                for c,ii in cc.items():
                    if len(ii)>=10:
                        devrows.append({"horizon":h,"mode":mode,"period":"snapshot_club","club_id":c,"club_name":clubs[c][0],
                            "n":len(ii),"mean_residual":float(res[ii].mean()),"shrunk_residual":float(res[ii].sum()/(len(ii)+20))})
        def csv(name,rows):ex.write_csv(a.out/name,rows or [{"status":"insufficient_sample"}])
        csv("activity_evidence_validation.csv",validation);csv("activity_evidence_segments.csv",segments)
        csv("activity_elo_shadow.csv",elo);csv("activity_elo_paired.csv",paired)
        csv("club_strength_v2_sensitivity.csv",clubrows);csv("club_activity_profile.csv",activity_rows)
        csv("club_development_activity_sensitivity.csv",devrows)
        summary={"as_of":dt.date.fromordinal(cutoff).isoformat(),"rated_matches":len(meta),
          "windows":len(windows),"selected_evidence_model":selected,"selection_validation_scores":scores,
          "evidence_model_coefficients":{k:v.tolist() for k,v in fitted.items()},
          "peer_reference_players":len(scores_peer),"peer_mean":ref,"club_rows":len(clubrows),
          "method":{"activity":"Completed matches in trailing 30/90/180/365 days; disjoint preceding 90/180 days; log recent90 vs prior90; half-life180 opponent-capped and diversity.",
           "evidence":"Predict squared standardized frozen five-match win residual on nonoverlapping returning-player windows <=90 days. Quasi-log score, chronological train and validation; no club input.",
           "shadow_elo":"Replace only rated last365 count by decayed count, half-life 90/180; no threshold retuning.",
           "club":"Hold peer pool fixed, compare 365/180/90 eligibility, RD today weights, learned residual variance weights, decay count weights. Shrink by evidence mass; report Kish ESS separately.",
           "development":"Separate chronological ridge baseline with anchor-only activity and retrospective realized activity sensitivity."},
          "limitations":["Historical holdout reused; no prospective confirmation. Returning-player windows exclude players who never return.",
           "No regional tournament-opportunity or training attendance data; activity trend is descriptive, seasonal opportunity adjustment deferred.",
           "Frozen predictions condition on actual future opponents; birth-year growth approximation only, exact dates inside Elo replay.",
           "RD, activity and experience may overlap; validation tests incremental contribution, no automatic combined penalty.",
           "Weights are provisional relative information proxies, not calibrated individual probabilities or final Club Confidence Index.",
           "Current roster is not historical membership; development sensitivity is exploratory. No individual data or exact dates exported."]}
        (a.out/"activity_revision_summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding="utf-8")
        print("Activity revision complete; aggregate outputs only.",flush=True)
    finally:scratch.unlink(missing_ok=True)
if __name__=="__main__":main()
