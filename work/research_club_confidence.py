#!/usr/bin/env python3
"""Final adaptive-Elo club metrics and confidence diagnostics, aggregate only. Exact dates only inside Elo replay.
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
from research_adaptive_activity import adaptive_factor
import research_club_development as development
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

def adaptive_trace(db,birth,params,meta):
    # Identical to the validation-selected experience_90_10_30 replay.
    src=ex.SOURCE_TEXT;factory0=ex.module
    decl="    match_days: dict[int, list[int]] = defaultdict(list)"
    upd="                match_days[pid].append(day)"
    drift="* activity_factor(n_recent) * (1.0 + UP_GROWTH * up_share)"
    display="f = activity_factor(len(days) - bisect.bisect_right(days, today - 365))"
    for marker in (decl,upd,drift,display):
        if src.count(marker)!=1:raise RuntimeError("Canonical source changed")
    ex.SOURCE_TEXT=src.replace(decl,decl+"\n    completed_days: dict[int, list[int]] = defaultdict(list)").replace(upd,upd+"\n                if not retired:\n                    completed_days[pid].append(day)").replace(drift,"* ADAPTIVE(days, completed_days[pid], day) * (1.0 + UP_GROWTH * up_share)").replace(display,"f = ADAPTIVE(days, completed_days[pid], today)")
    def factory(p):
        m=factory0(p)
        m.ADAPTIVE=lambda ds,cs,d:adaptive_factor(ds,cs,d,90,10,30,"experience")
        return m
    ex.module=factory
    try:return trace_replay(db,birth,params,meta)
    finally:ex.module=factory0;ex.SOURCE_TEXT=src

def interval(z,w,seed):
    # Fixed reference pool; resample observed players, not individual matches.
    # This is a sampling sensitivity interval, NOT a latent skill credible interval.
    rng=np.random.default_rng(seed)
    ix=rng.integers(0,len(z),(1500,len(z)))
    values=(z[ix]*w[ix]).sum(axis=1)/w[ix].sum(axis=1)
    return tuple(map(float,np.quantile(values,[.025,.975])))

def grade(n,ess,coverage,width,stability):
    # Transparent provisional evidence grade, not a calibrated probability.
    # Never use strength level as an input. Width refers to unshrunk mean.
    if n<10 or coverage<.5 or ess<8:return "insufficient"
    if n>=25 and ess>=20 and coverage>=.8 and width<=20 and stability<=5:return "high"
    if n>=15 and ess>=12 and coverage>=.65 and width<=30 and stability<=10:return "moderate"
    return "limited"

def main():
    p=argparse.ArgumentParser();p.add_argument("--root",type=pathlib.Path,required=True)
    p.add_argument("--birth-dates",type=pathlib.Path,required=True);p.add_argument("--out",type=pathlib.Path,required=True)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    db=a.root/"tennos.db";mod=ex.module(GLOBAL);meta=ex.match_metadata(db,mod)
    cutoff=max(m[3] for m in meta if m[3] and m[4]=="completed")
    scratch=a.root/"activity_private.db";shutil.copyfile(db,scratch)
    try:
        base,viol,bn,t=adaptive_trace(scratch,a.birth_dates,GLOBAL,meta)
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
        # Current directory roster is the primary source. Raw match tags are
        # corroboration only: ambiguous/unknown are not counted as disagreement.
        entries=load(a.root,"club_abbrev_map.json","map")
        candidates=C.defaultdict(set);statuses=C.defaultdict(set)
        for e in entries:
            k=norm(e["abbrev"]);statuses[k].add(e.get("status"))
            if e.get("clubId") is not None:candidates[k].add(int(e["clubId"]))
            for v in e.get("matches") or []:
                if v.get("clubId") is not None:candidates[k].add(int(v["clubId"]))
        unique={k:next(iter(v)) for k,v in candidates.items() if k!="FERDI" and len(v)==1 and statuses[k]=={"unique"} and next(iter(v)) in clubs}
        latest={}
        with sqlite3.connect(db) as con:
            for pid,md,tag in con.execute("""SELECT mp.player_id,m.match_date,mp.club_abbrev
              FROM matches m JOIN match_players mp ON mp.match_id=m.match_id
              WHERE m.result_type IN ('completed','retirement') AND mp.player_id IN (m.winner_id,m.loser_id)"""):
                if pid not in roster:continue
                day=mod.day_ordinal(md)
                if not day or day>cutoff:continue
                old=latest.get(pid)
                if old is None or day>old[0]:latest[pid]=(day,{norm(tag)})
                elif day==old[0]:old[1].add(norm(tag))
        hist=C.defaultdict(list);rated_hist=C.defaultdict(list);per=C.defaultdict(list);anchor={};F=np.zeros((2*len(meta),13));growth_at=np.zeros(2*len(meta))
        for i,m in enumerate(meta):
            day=m[3]
            if not day or day>cutoff:continue
            for s,(pid,opp) in enumerate(((m[0],m[1]),(m[1],m[0]))):
                j=2*i+s
                F[j]=state(hist[pid],day,t[j,1])
                growth_at[j]=adaptive_factor(rated_hist[pid],[v[0] for v in hist[pid]],day,90,10,30,"experience")
                anchor[pid]=(j,day,m[6])
                if m[4]=="completed":per[pid].append(j)
            for pid in m[:2]:rated_hist[pid].append(day)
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
                x=F[j]
                # Approximate frozen drift at anchor from actual rated/completed history,
                # with exact dates excluded from all non-replay analysis.
                growth=growth_at[j]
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
        # Parity check against the frozen winning replay on the original snapshot.
        hold=[i for i,m in enumerate(meta) if m[3] and VAL<m[3]<=cutoff and m[4]=="completed"]
        replay_metrics=ex.metric(base,hold)
        if sum(viol.values()):raise RuntimeError("Adaptive rating direction violation")
        if cutoff==dt.date(2026,12,12).toordinal() and (len(meta)!=300117 or abs(replay_metrics["log_loss"]-.384748)>.000002):
            raise RuntimeError("Frozen adaptive replay parity mismatch")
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
        clubrows=[];activity_rows=[];confidence=[];segment_rows=[]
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
            # Confidence refers to the weighted 365-day competitive roster,
            # not the entire membership or coaching quality.
            allps=all_roster[c];ax=np.asarray([snap[p] for p in allps])
            nactive=int((ax[:,4]>0).sum());cov=len(ps)/max(nactive,1)
            w=np.asarray([learned[p] for p in ps])
            mass=float(w.sum());ess=mass**2/float((w*w).sum())
            low,high=interval(pct,w,int(c)+20261217)
            rows_c=[r for r in clubrows if r["club_id"]==c]
            main=next(r for r in rows_c if r["mode"]=="learned_weighted")
            # Compare unshrunk means: shrinkage could artificially hide instability.
            same_roster=[r["mean_percentile"] for r in rows_c if r["mode"] in ("equal365","rd_weighted","learned_weighted","decay_weighted")]
            stability=max(same_roster)-min(same_roster)
            recent_shift=[abs(r["mean_percentile"]-main["mean_percentile"]) for r in rows_c if r["mode"] in ("equal180","equal90")]
            gr=grade(len(ps),ess,cov,high-low,stability)
            comparable=agree=0
            for p in ps:
                d,tags=latest.get(p,(0,set()))
                if len(tags)!=1:continue
                tag=next(iter(tags));cid=unique.get(tag)
                if cid is not None or tag=="FERDI":
                    comparable+=1;agree+=int(cid==c)
            # No individual names, dates or rows; small cell suppression.
            # Potential peer group is not evidence of actual training partners.
            potential=[];potential_weighted=[]
            for p in ps:
                age_p=mod.age_at(known[p],cutoff);gender_p=raw[p]["gender"]
                peers=[q for q in ps if q!=p and raw[q]["gender"]==gender_p
                       and abs(mod.age_at(known[q],cutoff)-age_p)<=1
                       and scores_peer[q][0]>=75]
                potential.append(len(peers));potential_weighted.append(sum(learned[q] for q in peers))
            main["median_potential_strong_same_gender_age_peers"]=float(np.median(potential))
            main["median_potential_strong_peer_evidence_mass"]=float(np.median(potential_weighted))
            confidence.append({"club_id":c,"club_name":clubs[c][0],"eligible_players":len(ps),
              "observed_active365":nactive,"active_roster_coverage":cov,"evidence_mass":mass,"effective_n":ess,
              "mean_weight":float(w.mean()),"conditional_mean_low95":low,"conditional_mean_high95":high,
              "conditional_interval_width":high-low,"same_roster_method_spread":stability,
              "recent_roster_max_shift":max(recent_shift) if recent_shift else None,
              "recent90_fraction_scored":float(np.mean(xx[:,2]>0)),
              "median_current_rd":float(np.median(xx[:,11])),
              "grade_provisional":gr,"grade_stricter":grade(len(ps),ess,cov,max(0,high-low)*1.25,stability*1.25),
              "grade_looser":grade(len(ps),ess,cov,(high-low)*.8,stability*.8),
              "affiliation_evidence":"directory_unique_name_not_verified_membership",
              "raw_tag_comparable_players":comparable if comparable>=5 else None,
              "raw_tag_agreement_rate":agree/comparable if comparable>=10 else None})
            # Age/gender/experience segment metrics use the same national peer
            # reference and weighting; no player rows.
            for dim,fn in (("age",lambda p:"7-8" if mod.age_at(known[p],cutoff)<9 else "9-10" if mod.age_at(known[p],cutoff)<11 else "11-12" if mod.age_at(known[p],cutoff)<13 else "13-14"),
                           ("gender",lambda p:raw[p]["gender"]),("experience",lambda p:"5-19" if snap[p][0]<20 else "20+")):
                sg=C.defaultdict(list)
                for k,p in enumerate(ps):sg[fn(p)].append(k)
                for key,ii in sg.items():
                    if len(ii)<5:continue
                    z=pct[ii];ww=w[ii];mm=float(ww.sum());lo2,hi2=interval(z,ww,int(c)+len(ii)+20261217)
                    segment_rows.append({"club_id":c,"club_name":clubs[c][0],"dimension":dim,"segment":key,
                      "players":len(ii),"raw_mean":float(z.mean()),"weighted_mean":float(np.average(z,weights=ww)),
                      "weighted_strength_shrunk":float((np.sum(z*ww)+20*ref)/(mm+20)),
                      "effective_n":mm**2/float(np.sum(ww**2)),
                      "conditional_low95":lo2,"conditional_high95":hi2,
                      "weighted_strong_ratio":float(np.average(z>=75,weights=ww)) if len(ii)>=10 else None,
                      "weighted_elite_ratio":float(np.average(z>=90,weights=ww)) if len(ii)>=10 else None})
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
        csv("club_strength_confidence.csv",confidence);csv("club_strength_segments_adaptive.csv",segment_rows)
        # Descriptive holdout calibration by predicted evidence-variance quintile.
        # Cutpoints fixed on training windows, not holdout.
        cuts=np.quantile(preds[selected][split==0],[.2,.4,.6,.8])
        cal=[]
        bins=np.searchsorted(cuts,preds[selected],side="right")
        for sp,label in enumerate(("train","validation","holdout")):
            for k in range(5):
                ix=(split==sp)&(bins==k)
                if ix.sum()>=100:cal.append({"period":label,"variance_band":k+1,**metrics(Y[ix],preds[selected][ix])})
        csv("player_evidence_calibration.csv",cal)
        csv("club_strength_v2_sensitivity.csv",clubrows);csv("club_activity_profile.csv",activity_rows)
        csv("club_development_activity_sensitivity.csv",devrows)
        summary={"as_of":dt.date.fromordinal(cutoff).isoformat(),"rated_matches":len(meta),
          "windows":len(windows),"adaptive_holdout":replay_metrics,"adaptive_model":"experience_90_10_30","selected_evidence_model":selected,"selection_validation_scores":scores,
          "evidence_model_coefficients":{k:v.tolist() for k,v in fitted.items()},
          "peer_reference_players":len(scores_peer),"peer_mean":ref,"club_rows":len(clubrows),"confidence_grade_counts":dict(C.Counter(r["grade_provisional"] for r in confidence)),
          "method":{"activity":"Completed matches in trailing 30/90/180/365 days; disjoint preceding 90/180 days; log recent90 vs prior90; half-life180 opponent-capped and diversity.",
           "evidence":"Predict squared standardized frozen five-match win residual on nonoverlapping returning-player windows <=90 days. Quasi-log score, chronological train and validation; no club input.",
           "adaptive_elo":"Frozen experience_90_10_30 replay; parity checked against prior holdout; no tuning.",
           "confidence":"Provisional categorical grade from observed active-roster coverage, Kish effective n, unshrunk conditional bootstrap width and same-roster method spread; recent activity, evidence mass, and raw tag corroboration reported separately.",
           "club":"Hold peer pool fixed, compare 365/180/90 eligibility, RD today weights, learned residual variance weights, decay count weights. Shrink by evidence mass; report Kish ESS separately.",
           "development":"Separate chronological ridge baseline with anchor-only activity and retrospective realized activity sensitivity."},
          "limitations":["Historical holdout reused; no prospective confirmation. Returning-player windows exclude players who never return.",
           "No regional tournament-opportunity or training attendance data; activity trend is descriptive, seasonal opportunity adjustment deferred.",
           "Frozen predictions condition on actual future opponents; birth-year growth approximation only, exact dates inside Elo replay.",
           "RD, activity and experience may overlap; validation tests incremental contribution, no automatic combined penalty.",
           "Weights are provisional relative information proxies; confidence grades are heuristic, not calibrated probabilities. Conditional intervals ignore network dependence, rating estimation and uncertainty in peer reference.",
           "Current roster is not historical membership; development sensitivity is exploratory. No individual data or exact dates exported."]}
        (a.out/"club_confidence_summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding="utf-8")
        print("Activity revision complete; aggregate outputs only.",flush=True)
    finally:scratch.unlink(missing_ok=True)
if __name__=="__main__":
    main()
    # Re-run the original development study under the identical adaptive Elo
    # replay, preserving its affiliation-policy and model comparisons.
    development.trace_replay=adaptive_trace
    development.main()
    import csv as csvmod
    import sys
    out=pathlib.Path(sys.argv[sys.argv.index("--out")+1])
    with (out/"club_development_residuals.csv").open(encoding="utf-8") as f:
        dd=list(csvmod.DictReader(f))
    index={(r["club_id"],r["horizon"],r["affiliation_policy"]):r for r in dd
        if r.get("period")=="snapshot" and r.get("model")=="anchor_adjusted"}
    result=[]
    for (cid,h,policy),r in index.items():
        if policy!="current_roster":continue
        n=int(r["players"]);stable=index.get((cid,h,"consistent_raw_tags"))
        strict=index.get((cid,h,"recent_scrape_supported"))
        # Missing strict/stable rows mean fewer than 10 observations, NOT zero.
        sn=int(stable["players"]) if stable else None
        tn=int(strict["players"]) if strict else None
        width=float(r["conditional_high95"])-float(r["conditional_low95"])
        stability=abs(float(r["mean_development_residual"])-float(stable["mean_development_residual"])) if stable else None
        g="limited"
        if n>=20 and tn is not None and tn/n>=.65 and width<=80 and stability is not None and stability<=25:g="moderate_descriptive"
        if n<10:g="insufficient"
        result.append({"club_id":cid,"club_name":r["club_name"],"horizon":h,"current_roster_players":n,
          "consistent_tag_players":sn,"recent_scrape_supported_players":tn,
          "strict_coverage_if_reportable":tn/n if tn is not None else None,
          "mean_development_residual":r["mean_development_residual"],"conditional_width95":width,
          "tag_policy_shift":stability,"development_confidence":g,
          "causal_attribution_supported":False})
    ex.write_csv(out/"club_development_confidence.csv",result or [{"status":"insufficient_sample"}])

