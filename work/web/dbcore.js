// Detail-data endpoints (everything that reads matches / player_rating_history /
// klasman_puan), shared by the browser and the Cloudflare worker:
//   - index.html runs them on sql.js (fallback, when the worker is unreachable)
//   - work/cloudflare-worker.js runs them on D1 (/db/* routes, the normal path)
// One copy of the logic, so both always return the same JSON. serve.py mirrors it in
// Python for local testing — keep them in sync (CLAUDE.md).
//
// db.all(sql, params) -> Promise<row objects>. D1 allows 50 queries per request on the
// free plan, so every endpoint here uses a handful of set-based queries (json_each for
// id lists), never one query per match/player.
(function (root) {
function makeDbCore(db) {
  const Q = (sql, p) => db.all(sql, p || []);
  const one = async (sql, p) => (await Q(sql, p))[0] || null;
  const J = a => JSON.stringify(a);
  async function snapshot(){
    if(!await one("SELECT 1 FROM sqlite_master WHERE name='rating_model'")) return null;
    const row=await one("SELECT payload FROM rating_model WHERE id=1");
    const meta=row&&JSON.parse(row.payload);
    if(meta?.ratingModelVersion!=='elo-combined-1'||meta.configHash!=='d44bba88960b80a530933e1fb202aff2d95924cd97c8cf846811219834b3db4e')
      throw new Error('incompatible snapshot');
    return meta;
  }
  // id -> name for a batch of player ids (missing player -> '#id', like the old nameOf)
  async function namesOf(ids) {
    const u = [...new Set(ids.filter(x => x != null))], m = new Map();
    if (u.length) for (const r of await Q('SELECT player_id,name FROM players WHERE player_id IN (SELECT value FROM json_each(?))', [J(u)])) m.set(r.player_id, r.name);
    return id => id == null ? null : (m.has(id) ? m.get(id) : '#' + id);
  }

  // A match's sets come packed in matches.sets_json (build_db.pack_sets):
  // [[p1_games,p2_games,p1_tiebreak,p2_tiebreak,isMatchTiebreak],...] in p1/p2 order, so
  // rendering a score never queries a sets table (the web DBs don't ship one).
  function setsOf(sj){
    return sj?JSON.parse(sj).map(([a,b,ta,tb,mt])=>({p1_games:a,p2_games:b,p1_tiebreak:ta,p2_tiebreak:tb,set_type:mt?'matchTiebreak':null})):[];
  }
  function buildScore(sj, firstIsViewer){
    const sets=setsOf(sj);
    const parts=[];
    for(const s of sets){
      let a=firstIsViewer?s.p1_games:s.p2_games, b=firstIsViewer?s.p2_games:s.p1_games;
      let ta=firstIsViewer?s.p1_tiebreak:s.p2_tiebreak, tb=firstIsViewer?s.p2_tiebreak:s.p1_tiebreak;
      if(a==null&&b==null) continue;
      let pc=`${a==null?'-':a}-${b==null?'-':b}`;
      if(ta!=null||tb!=null) pc+=`(${ta==null?0:ta}-${tb==null?0:tb})`;
      parts.push(pc);
    }
    return parts.join(' ');
  }
  function buildSetCols(sj,firstIsViewer){
    const sets=setsOf(sj);
    const out=[];
    for(const s of sets){
      const w=firstIsViewer?s.p1_games:s.p2_games, l=firstIsViewer?s.p2_games:s.p1_games;
      const tw=firstIsViewer?s.p1_tiebreak:s.p2_tiebreak, tl=firstIsViewer?s.p2_tiebreak:s.p1_tiebreak;
      if(w==null&&l==null) continue;
      out.push({w,l,tw,tl});
    }
    return out;
  }
  function buildSetScore(sj,firstIsWinner){
    const sets=setsOf(sj);
    let w=0,l=0;
    for(const s of sets){
      const wg=firstIsWinner?s.p1_games:s.p2_games,lg=firstIsWinner?s.p2_games:s.p1_games;
      if(wg==null&&lg==null)continue;
      if((wg||0)>(lg||0))w++;else if((lg||0)>(wg||0))l++;
    }
    return w+l>0?`${w}-${l}`:'';
  }
  const dkey=s=>{const m=/(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{4})/.exec(s||'');return m?(+m[3])*1e4+(+m[2])*100+(+m[1]):0;};
  // order of matches within one day = build_ratings.day_order (stage, start time, match number);
  // compares rows that carry match_date, tournament_id, stage, start_time, match_code
  const DAY_STAGE={'Eleme':0,'Haftasonu Grup':0,'Ana Tablo':1,'Final':1,'Teselli':2};
  const dayOrder=r=>{const t=/^\s*0?(\d{1,2})[:.](\d{2})/.exec(r.start_time||''),c=/^M(\d+)/.exec(r.match_code||'');
    return [dkey(r.match_date),r.tournament_id||0,DAY_STAGE[r.stage||'']??1,t?(+t[1])*60+(+t[2]):9999,c?+c[1]:9999];};
  const chrono=(x,y)=>{const a=dayOrder(x),b=dayOrder(y);for(let i=0;i<a.length;i++)if(a[i]!==b[i])return a[i]-b[i];return 0;};


  async function playerMatches(pid){
    const rows=await Q(`SELECT m.match_id,m.match_date,m.event,m.age_group,m.stage,m.match_code,m.start_time,m.winner_id,m.loser_id,m.p1_id,m.tournament_id,m.result_type,m.sets_json,m.winner_rating,m.loser_rating,t.name tname,t.city
      FROM matches m LEFT JOIN tournaments t ON t.tournament_id=m.tournament_id
      WHERE (m.winner_id=? OR m.loser_id=?) AND m.winner_id IS NOT NULL AND m.loser_id IS NOT NULL`,[pid,pid]);
    rows.sort((x,y)=>chrono(y,x));  // newest first, same-day matches in playing order
    const nameOf=await namesOf(rows.map(r=>r.winner_id===pid?r.loser_id:r.winner_id));
    return rows.map(r=>{const won=r.winner_id===pid, opp=won?r.loser_id:r.winner_id;
      // Elo going into the match day, precomputed per match by build_ratings (write_match_ratings)
      const oppR=won?r.loser_rating:r.winner_rating, viewR=won?r.winner_rating:r.loser_rating;
      return {matchId:r.match_id,date:r.match_date,event:r.event,ageGroup:r.age_group,stage:r.stage,matchCode:r.match_code,won,
        resultType:r.result_type,opponentId:opp,opponentName:nameOf(opp),opponentRating:oppR??null,
        viewerRating:viewR??null,
        score:buildScore(r.sets_json,r.p1_id===pid),tournamentId:r.tournament_id,tournamentName:r.tname,city:r.city};});
  }
  // completed matches of pid (for common opponents), in matches' rowid order
  function completedOf(pid){
    return Q(`SELECT m.rowid rid,m.match_id,m.match_date,m.event,m.stage,m.winner_id,m.loser_id,m.p1_id,m.tournament_id,m.sets_json,t.name tname
      FROM matches m LEFT JOIN tournaments t ON t.tournament_id=m.tournament_id
      WHERE m.result_type='completed' AND m.winner_id IS NOT NULL AND m.loser_id IS NOT NULL AND (m.winner_id=? OR m.loser_id=?)`,[pid,pid]);
  }

  // ---------- Matchup model (Analiz screen) ----------
  // 1:1 port of serve.py's matchup_model() — keep MU constants and steps identical.
  // Elo win probability + log-odds corrections built from Elo residuals
  // (actual - expected), read from player_rating_history's rating_before/expected
  // columns (build_ratings.py). SCALE must equal build_ratings.SCALE.
  const MU={START:1500,SCALE:190,PROV:30,HALF:180,FORM_N:10,ADJ_CAP:0.8,TOTAL_CAP:0.8,
    W:{h2h:[0.3,1.5],common:[0.4,3],club:[0,3],form:[0.4,4]},
    GEXP:[0.14, 0.243, 0.287, 0.326, 0.362, 0.386, 0.414, 0.439, 0.462, 0.491, 0.509, 0.538, 0.561, 0.586, 0.614, 0.638, 0.674, 0.713, 0.757, 0.86],SHARE_C:1.77};  // = serve.py MU_GEXP / MU_SHARE_C (score-aware residuals)
  function muDay(d){const m=/^(\d{2})\.(\d{2})\.(\d{4})/.exec(d||'');return m?Math.round(Date.UTC(+m[3],+m[2]-1,+m[1])/864e5):null;}
  function muRow(r){const e=Math.min(Math.max(r.expected,0.02),0.98);
      const sres=r.game_share!=null?MU.SHARE_C*(r.game_share-MU.GEXP[Math.min(19,Math.max(0,Math.floor(r.expected*20)))]):r.won-r.expected;
      return {day:muDay(r.match_date),completed:r.completed,expected:r.expected,share:r.game_share,opp:r.opponent_id,won:r.won,resid:r.won-r.expected,sres,before:r.rating_before,after:r.rating_after,
        oppR:r.rating_before+MU.SCALE*Math.log10(1/e-1)};
  }
  // = serve.py MU_AGE / mu_age_offset / mu_rating_now (days here are epoch days).
  const MU_AGE={ref:11,young:120,old:96,brk:12.5,act_nsat:8,act_fmin:0.85,act_fmax:1.5};
  // build_ratings.py constants the Elo report needs (tier + score-margin multipliers).
  const ELO_RPT={RETIRE:0.5,SCALE:190,MOV_BETA:0.4,MOV_MEAN:0.53,GAMMA:0.05,BASE:1.3,SCORE_ALPHA:0.5,SCORE_GAMMA:1.25,SCORE_FLOOR:0.2,W:{super:1,k1:0.68,k2:0.5,hs:0.22},
    SUPER:['MTB','Milli Takım Belirleme','Türkiye Şampiyonası','Super kategori','Süper Kategori']};
  function muRatingNow(h,by,today,config){
    const c=config||{...MU_AGE,initial:1,min_factor:MU_AGE.act_fmin,max_factor:MU_AGE.act_fmax,saturation:MU_AGE.act_nsat};
    function offset(day){
      const age=(day-Date.UTC(by,6,1)/864e5)/365.25;
      return c.young*(Math.min(age,c.brk)-c.ref)+c.old*Math.max(age-c.brk,0);
    }
    if(!h.length) return MU.START+(by?c.initial*offset(today):0);
    const l=h[h.length-1]; if(!(by&&l.day)) return l.after;
    const recent=h.filter(x=>x.day&&x.day>today-365&&x.day<=today);
    const factor=n=>c.min_factor+(c.max_factor-c.min_factor)*Math.min(1,n/c.saturation);
    let f=factor(recent.length);
    if(c.half_life){
      const n=h.filter(x=>x.day&&x.completed).length;
      const x=Math.max(0,Math.min(1,(n-c.adapt_start)/(c.adapt_end-c.adapt_start)));
      const mass=recent.reduce((a,r)=>a+2**(-(today-r.day)/c.half_life),0);
      f+=x*x*(3-2*x)*(factor(mass)-f);
    }
    return l.after+(offset(today)-offset(l.day))*f;
  }
  // Mirrors estimated_elo.features, correction and forecast. The build ships
  // the exact frozen coefficients with the ratings in both databases.
  function correction(h,today,rating,f){
    const dated=h.filter(r=>r.day), done=dated.filter(r=>r.completed);
    if(!done.length)return null;
    const idle=today-dated[dated.length-1].day;
    if(idle<0||idle>f.activeDays)return null;
    let results=0,margin=0,trend=0,under=0,favorite=0;
    done.slice(-f.limit).reverse().forEach((r,i)=>{
      const p=r.expected, e=r.won-p;
      results+=e; trend+=(i<5?e:-e);
      if(p<.5)under+=e;
      if(p>=.9)favorite+=e;
      if(r.share!=null){
        const a=p**(MU.SCALE/400), b=(1-p)**(MU.SCALE/400);
        margin+=r.share-a/(a+b);
      }
    });
    const x=[(rating-1800)/400,Math.log1p(idle/30),Math.log1p(done.length/10),
             results/2,margin,trend/2,under,favorite];
    const delta=x.reduce((v,z,i)=>v+f.weights[i]*(z-f.center[i]),0)/(Math.LN10/MU.SCALE);
    return Math.max(-f.cap,Math.min(f.cap,delta));
  }
  function forecast(ra,rb,da,db,f){
    function calibrated(a,b,t){
      const raw=1/(1+10**((b-a)/MU.SCALE));
      const p=Math.min(1-1e-9,Math.max(1e-9,+raw.toFixed(4)));
      return 1/(1+Math.exp(-t*Math.log(p/(1-p))));
    }
    return {p:calibrated(ra+(da??0),rb+(db??0),f.pairedT),pElo:calibrated(ra,rb,f.coreT),
      combined:true,eligible:Number(da!=null)+Number(db!=null),adj:{h2h:0,club:0,common:0,form:0},shrink:1};
  }
  function muShrunk(items,n0){if(!items.length)return 0;let sw=0,s=0;for(const[w,r]of items){sw+=w;s+=w*r;}return s/(sw+n0);}
  function muSummary(h,today){const last=h.slice(-MU.FORM_N),n=last.length,lst=h[h.length-1];
    return {rating:h.length?Math.round(lst.after):null,matches:h.length,
      inactiveDays:h.length&&lst.day?today-lst.day:null,
      formW:last.filter(r=>r.won).length,formL:last.filter(r=>!r.won).length,
      formOppAvg:n?Math.round(last.reduce((s,r)=>s+r.oppR,0)/n):null,
      formResid:n?Math.round(last.reduce((s,r)=>s+r.resid,0)/n*1000)/1000:null};}
  function matchupModel(ha,hb,a,b,clubA,clubB,clubOf,today,byA,byB,config){
    const w=r=>r.day?Math.pow(0.5,(today-r.day)/MU.HALF):0.5, wr=r=>[w(r),r.resid], ws=r=>[w(r),r.sres];
    const ra=muRatingNow(ha,byA,today,config), rb=muRatingNow(hb,byB,today,config);
    const base=(ra-rb)*Math.LN10/MU.SCALE, f={};
    const h2h=ha.filter(r=>r.opp===b);
    f.h2h=muShrunk(h2h.map(ws),MU.W.h2h[1]);
    const ob=new Set(hb.map(r=>r.opp)), common=new Set(ha.map(r=>r.opp).filter(o=>ob.has(o)&&o!==a&&o!==b));
    const cma=ha.filter(r=>common.has(r.opp)), cmb=hb.filter(r=>common.has(r.opp));
    f.common=muShrunk(cma.map(ws),MU.W.common[1])-muShrunk(cmb.map(ws),MU.W.common[1]);
    const ca=ha.filter(r=>clubB&&r.opp!==b&&clubOf.get(r.opp)===clubB), cb=hb.filter(r=>clubA&&r.opp!==a&&clubOf.get(r.opp)===clubA);
    f.club=muShrunk(ca.map(wr),MU.W.club[1])-muShrunk(cb.map(wr),MU.W.club[1]);
    f.form=muShrunk(ha.slice(-MU.FORM_N).map(r=>[1,r.sres]),MU.W.form[1])-muShrunk(hb.slice(-MU.FORM_N).map(r=>[1,r.sres]),MU.W.form[1]);
    const adj={}; let tot=0;
    for(const k in f){adj[k]=Math.max(-MU.ADJ_CAP,Math.min(MU.ADJ_CAP,MU.W[k][0]*4*f[k]));tot+=adj[k];}
    tot=Math.max(-MU.TOTAL_CAP,Math.min(MU.TOTAL_CAP,tot));
    let shrink=1,conf=2;
    for(const h of [ha,hb]){const n=h.length,lst=h[n-1],idle=n&&lst.day?today-lst.day:9999;
      if(n<10){conf=Math.min(conf,0);} else if(n<MU.PROV){conf=Math.min(conf,1);}
      if(idle>180){shrink*=0.95;conf=Math.min(conf,1);}}  // = serve.py (Dec 2026 backtest: few-match shrink hurt)
    const sig=x=>1/(1+Math.exp(-x)), r4=x=>Math.round(x*1e4)/1e4, r3=x=>Math.round(x*1e3)/1e3;
    const hw=h2h.filter(r=>r.won).length;
    return {p:r4(sig((base+tot)*shrink)),pElo:r4(sig(base)),adj:Object.fromEntries(Object.entries(adj).map(([k,v])=>[k,r3(v)])),
      shrink:r3(shrink),confidence:['düşük','orta','yüksek'][conf],h2hW:hw,h2hL:h2h.length-hw,commonCount:common.size,
      commonAW:cma.filter(r=>r.won).length,commonAL:cma.filter(r=>!r.won).length,commonBW:cmb.filter(r=>r.won).length,commonBL:cmb.filter(r=>!r.won).length,...muCommonList(cma,cmb),
      clubW:ca.filter(r=>r.won).length,clubL:ca.filter(r=>!r.won).length,clubBW:cb.filter(r=>r.won).length,clubBL:cb.filter(r=>!r.won).length};
  }
  function muCommonList(cma,cmb){
    const cl=new Map(), g=o=>{if(!cl.has(o))cl.set(o,[0,0,0,0]);return cl.get(o);};
    for(const r of cma) g(r.opp)[r.won?0:1]++;
    for(const r of cmb) g(r.opp)[r.won?2:3]++;
    let ab=0,bb=0; const rows=[];
    for(const [o,[aw,al,bw,bl]] of cl){const ra=aw/(aw+al), rb=bw/(bw+bl), better=ra>rb?'a':rb>ra?'b':'';
      if(better==='a')ab++; if(better==='b')bb++; rows.push({opp:o,aW:aw,aL:al,bW:bw,bL:bl,better});}
    rows.sort((x,y)=>(y.aW+y.aL+y.bW+y.bL)-(x.aW+x.aL+x.bW+x.bL)||x.opp-y.opp);
    return {commonList:rows,commonABetter:ab,commonBBetter:bb};
  }
  // Rating histories of many players in one query: Map pid -> muRow[] (chronological).
  async function muHistories(ids,adaptive){
    const m=new Map(ids.map(i=>[i,[]]));
    for(const r of await Q('SELECT player_id,match_date,rating_before,rating_after,opponent_id,won,expected,game_share'+(adaptive?', completed':'')+' FROM player_rating_history WHERE player_id IN (SELECT value FROM json_each(?)) ORDER BY player_id,rowid',[J([...new Set(ids)])]))
      m.get(r.player_id).push(muRow(r));
    return m;
  }
  // Club of each player in the given histories' opponents (+ extra ids): the club correction
  // only asks "was this opponent from club X", so look up just those players, not the whole table.
  async function muClubMap(hists,extra){
    const ids=[...new Set([...extra,...hists.flatMap(h=>h.map(r=>r.opp))])].filter(x=>x!=null);
    const m=new Map();
    for(const r of await Q('SELECT player_id,club_id FROM players WHERE player_id IN (SELECT value FROM json_each(?))',[J(ids)])) m.set(r.player_id,r.club_id);
    return m;
  }

  // Main-draw final of each event: the highest-numbered "Ana Tablo" match (M31 in a 32 draw,
  // M63 in 64 ...), counted only when that number fits a full draw (2^k - 1) and it has been
  // played. The data has no "Final" stage for cup tournaments; weekend tournaments' "Final"
  // stage is the final day's group round (one per group), so they have no champion.
  async function finalsOf(tid){
    return Q(`SELECT m.event,m.winner_id,m.loser_id FROM matches m WHERE m.tournament_id=? AND m.stage='Ana Tablo' AND m.winner_id IS NOT NULL AND m.match_code GLOB 'M[0-9]*' AND CAST(substr(m.match_code,2) AS INT) IN (3,7,15,31,63,127) AND CAST(substr(m.match_code,2) AS INT)=(SELECT max(CAST(substr(x.match_code,2) AS INT)) FROM matches x WHERE x.tournament_id=m.tournament_id AND x.event=m.event AND x.stage='Ana Tablo' AND x.match_code GLOB 'M[0-9]*')`,[tid]);
  }

  return {
    async player(id){
      id=+id; const rating=await one('SELECT * FROM player_ratings WHERE player_id=?',[id]);
      const base=await one('SELECT * FROM players WHERE player_id=?',[id]);
      if(!rating&&!base) return {error:'player not found'};
      const matches=await playerMatches(id);
      const stages={},opp={};
      for(const m of matches){const st=m.stage||'—';(stages[st]=stages[st]||{w:0,l:0})[m.won?'w':'l']++;
        const o=opp[m.opponentId]=opp[m.opponentId]||{name:m.opponentName,w:0,l:0};o[m.won?'w':'l']++;}
      const top=Object.entries(opp).map(([k,v])=>({playerId:+k,...v,total:v.w+v.l})).sort((a,b)=>b.total-a.total).slice(0,8);
      const ratingHistory=await Q('SELECT match_date,rating_before,rating_after FROM player_rating_history WHERE player_id=? ORDER BY rowid',[id]);
      const klasmanHistory=await Q('SELECT year,week,type,puan FROM klasman_puan WHERE player_id=? ORDER BY year,week',[id]);
      const lastFinals=matches.length&&matches[0].tournamentId?(await finalsOf(matches[0].tournamentId)).map(r=>({event:r.event,winnerId:r.winner_id,loserId:r.loser_id})):[];
      return {player:base,rating,recentMatches:matches,totalMatches:matches.length,lastFinals,stageRecord:stages,topOpponents:top,ratingHistory,klasmanHistory};
    },
    // Elo report: every rated match with the factors build_ratings.py applied (tier and
    // score-margin multipliers recomputed here; K = Δ / ((won−exp)·tier·margin), so it is the
    // K actually used). Mirrored by serve.py api_elo_report — keep ELO_RPT == build_ratings.
    // Elo raporu "En iyilerin yolu": today's 20 best players aged 14 (birth year y−14, gender g,
    // ranked, by adj_rating) and their Elo (last rating_after) at each calendar age 8–14
    // (calendar age = year − birth year). Ages with < 5 of them are left out. y comes from the
    // client so no MAX() scan runs on D1. Mirrored by serve.py api_age_bench.
    async age_bench(q){
      const y=+q.y||new Date().getFullYear(), g=q.g||'', by=y-14;
      const top=await Q(`SELECT player_id FROM player_ratings WHERE gender=? AND birth_year=? AND age_group_rank IS NOT NULL
        ORDER BY coalesce(adj_rating,rating) DESC, player_id LIMIT 20`,[g,by]);
      const ids=top.map(r=>r.player_id), last={};
      if(ids.length) for(const r of await Q(`SELECT player_id,match_date,rating_after FROM player_rating_history
          WHERE player_id IN (SELECT value FROM json_each(?)) ORDER BY rowid`,[J(ids)])){
        const a=+String(r.match_date).slice(6,10)-by; (last[r.player_id]=last[r.player_id]||{})[a]=r.rating_after;}
      const R=x=>Math.round(x), ages=[];
      for(let a=8;a<=14;a++){
        const v=ids.map(i=>last[i]&&last[i][a]).filter(x=>x!=null).sort((p,q)=>p-q), n=v.length;
        if(n<5) continue;
        const qt=f=>v[Math.floor((n-1)*f)];
        ages.push({age:a,n,min:R(v[0]),p25:R(qt(.25)),median:R(n%2?v[n>>1]:(v[n/2-1]+v[n/2])/2),p75:R(qt(.75)),max:R(v[n-1])});
      }
      return {cohort:by,gender:g,n:ids.length,ages};
    },
    async elo_report(id){
      id=+id; const pr=await one('SELECT * FROM player_ratings WHERE player_id=?',[id]);
      if(!pr) return {error:'no rating'};
      const meta=await snapshot(), c=meta?.config;
      const R=c?{...ELO_RPT,RETIRE:c.retirement,MOV_BETA:c.beta,SCORE_ALPHA:c.alpha,SCORE_FLOOR:c.floor}:ELO_RPT;
      const H=await Q('SELECT match_date,rating_before,rating_after,opponent_id,won,expected'+(meta?', clipped, base_k':'')+' FROM player_rating_history WHERE player_id=? ORDER BY rowid',[id]);
      const M=await Q(`SELECT m.match_id,m.match_date,m.winner_id,m.loser_id,m.p1_id,m.stage,m.age_group,m.tournament_id,m.sets_json,m.start_time,m.match_code,m.result_type,t.name tname,t.category
        FROM matches m LEFT JOIN tournaments t ON t.tournament_id=m.tournament_id
        WHERE m.result_type IN ('completed','retirement') AND (m.winner_id=? OR m.loser_id=?)${meta?' AND coalesce(m.is_double,0)=0':''}`,[id,id]);
      const nameOf=await namesOf(H.map(h=>h.opponent_id));
      const byKey={};
      M.sort((a,b)=>chrono(a,b)||(a.match_id<b.match_id?-1:a.match_id>b.match_id?1:0));
      for(const m of M){const o=m.winner_id===id?m.loser_id:m.winner_id;(byKey[m.match_date+'|'+o]=byKey[m.match_date+'|'+o]||[]).push(m);}
      let prev=null;
      const rows=H.map(h=>{
        const c=byKey[h.match_date+'|'+h.opponent_id]||[];
        const i=Math.max(0,c.findIndex(m=>(m.winner_id===id)===!!h.won));
        const m=c.splice(i,1)[0]||null;
        const e=Math.min(Math.max(h.expected,1e-9),1-1e-9);
        const tier=!m?'hs':R.SUPER.includes(m.category)?'super':m.category==='Kategori 1'?'k1':m.category==='Kategori 2'?'k2':'hs';
        const tierMult=R.BASE*Math.pow(R.W[tier]/R.W.hs,R.GAMMA);
        let share=null;
        if(m){let a=0,b=0;
          for(const s of setsOf(m.sets_json)){
            if(s.p1_games==null||s.p2_games==null) continue;
            if(s.set_type==='matchTiebreak'){if(s.p1_games>s.p2_games)a++;else b++;} else {a+=s.p1_games;b+=s.p2_games;}}
          if(a+b>0) share=m.p1_id===m.winner_id?a/(a+b):b/(a+b);}  // winner's game share, as in build_ratings
        const retired=!!(m&&m.result_type==='retirement'), retMult=retired?R.RETIRE:1;  // retirement: half step
        const marginMult=share==null?1:Math.max(meta?.config.margin_floor??-Infinity,(1-R.MOV_BETA)+R.MOV_BETA*(2*share-1)/R.MOV_MEAN);
        const delta=h.rating_after-h.rating_before, won=h.won?1:0;
        const mscore=share==null?won:(1-R.SCORE_ALPHA)*won+R.SCORE_ALPHA*Math.min(1,Math.max(0,0.5+R.SCORE_GAMMA*((won?share:1-share)-0.5)));
        const res=mscore-h.expected, floor=R.SCORE_FLOOR*(won-h.expected), clipped=meta?!!h.clipped:won?res<floor:res>floor;  // build_ratings' floor binds
        const dk=clipped?floor:res, k=meta?h.base_k:Math.abs(dk)>0.004?delta/(dk*tierMult*marginMult*retMult):null;
        const row={date:h.match_date,won:!!h.won,expected:h.expected,before:h.rating_before,after:h.rating_after,delta,
          drift:prev==null?0:h.rating_before-prev,opponentId:h.opponent_id,opponentName:nameOf(h.opponent_id),
          opponentRating:h.rating_before+R.SCALE*Math.log10(1/e-1),
          tournamentId:m&&m.tournament_id,tournamentName:m&&m.tname,category:m&&m.category,tier,stage:m&&m.stage,ageGroup:m&&m.age_group,
          score:m?buildScore(m.sets_json,m.p1_id===id):'',share,tierMult,marginMult,k,matchScore:mscore,clipped,retired};
        prev=h.rating_after; return row;
      });
      const cohort=pr.birth_year?await Q(`SELECT player_id FROM player_ratings WHERE birth_year=? AND gender IS ? ORDER BY rating DESC`,[pr.birth_year,pr.gender]):[];
      const cut=new Date((meta?Date.parse(meta.asOf):Date.now())-182*864e5);
      const ck=meta?+cut.toISOString().slice(0,10).replaceAll("-",""):cut.getFullYear()*1e4+(cut.getMonth()+1)*100+cut.getDate();
      const active=pr.birth_year?await Q(`SELECT player_id FROM player_ratings WHERE birth_year=? AND gender IS ?
        AND CAST(SUBSTR(last_match_date,7,4)||SUBSTR(last_match_date,4,2)||SUBSTR(last_match_date,1,2) AS INTEGER)>=? ORDER BY rating DESC`,[pr.birth_year,pr.gender,ck]):[];
      return {snapshot:meta,rating:pr,rows,
        cohort:{rank:cohort.findIndex(r=>r.player_id===id)+1,total:cohort.length,
                activeRank:active.findIndex(r=>r.player_id===id)+1,activeTotal:active.length}};
    },
    async h2h(a,b){a=+a;b=+b;
      const rows=await Q(`SELECT m.match_id,m.match_date,m.event,m.stage,m.age_group,m.winner_id,m.loser_id,m.p1_id,m.tournament_id,m.sets_json,m.start_time,m.match_code,t.name tname
        FROM matches m LEFT JOIN tournaments t ON t.tournament_id=m.tournament_id
        WHERE m.result_type='completed' AND ((m.winner_id=? AND m.loser_id=?) OR (m.winner_id=? AND m.loser_id=?))`,[a,b,b,a]);
      rows.sort((x,y)=>chrono(y,x));  // newest first, as playerMatches
      const nameOf=await namesOf([a,b]);
      const wa=rows.filter(r=>r.winner_id===a).length;
      return {a:{playerId:a,name:nameOf(a),wins:wa},b:{playerId:b,name:nameOf(b),wins:rows.length-wa},total:rows.length,
        matches:rows.map(r=>({date:r.match_date,event:r.event,stage:r.stage,ageGroup:r.age_group,winnerId:r.winner_id,aWon:r.winner_id===a,
          tournamentId:r.tournament_id,tournamentName:r.tname,score:buildScore(r.sets_json,r.p1_id===a),sets:buildSetCols(r.sets_json,r.p1_id===r.winner_id)}))};
    },
    async common(a,b){a=+a;b=+b;
      const [ma,mb]=[await completedOf(a),await completedOf(b)];
      const rec=(pid,rows)=>{const r={};for(const m of rows){const won=m.winner_id===pid,o=won?m.loser_id:m.winner_id;(r[o]=r[o]||{w:0,l:0})[won?'w':'l']++;}return r;};
      const ra=rec(a,ma),rb=rec(b,mb);
      const ids=Object.keys(ra).map(Number).filter(x=>x in rb&&x!==a&&x!==b);
      // matches of p vs o: p's wins first, then o's wins, each in rowid order (the order the
      // old per-pair OR query returned them in)
      const between=(p,rows,o)=>{const won=rows.filter(m=>m.winner_id===p&&m.loser_id===o),lost=rows.filter(m=>m.winner_id===o&&m.loser_id===p);
        return [...won,...lost].map(r=>({date:r.match_date,event:r.event,stage:r.stage,won:r.winner_id===p,
          tournamentId:r.tournament_id,tournamentName:r.tname,score:buildScore(r.sets_json,r.p1_id===p)}));};
      ma.sort((x,y)=>x.rid-y.rid); mb.sort((x,y)=>x.rid-y.rid);
      const nameOf=await namesOf([a,b,...ids]);
      let as={w:0,l:0},bs={w:0,l:0},ab=0,bb=0,ev=0;
      const common=ids.map(o=>{const aw=ra[o].w,al=ra[o].l,bw=rb[o].w,bl=rb[o].l;
        as.w+=aw;as.l+=al;bs.w+=bw;bs.l+=bl;const arr=aw+al?aw/(aw+al):0,br=bw+bl?bw/(bw+bl):0;
        if(arr>br)ab++;else if(br>arr)bb++;else ev++;
        return {opponentId:o,name:nameOf(o),aW:aw,aL:al,bW:bw,bL:bl,total:aw+al+bw+bl,aMatches:between(a,ma,o),bMatches:between(b,mb,o)};
      }).sort((x,y)=>y.total-x.total);
      return {a:{playerId:a,name:nameOf(a)},b:{playerId:b,name:nameOf(b)},commonCount:ids.length,
        aVsCommon:as,bVsCommon:bs,aBetter:ab,bBetter:bb,even:ev,common};
    },
    async tournament(id){id=+id;
      const t=await one('SELECT * FROM tournaments WHERE tournament_id=?',[id]); if(!t) return {error:'tournament not found'};
      const club=t.club_id?await one('SELECT name,city FROM clubs WHERE club_id=?',[t.club_id]):null;
      const cats=await Q(`SELECT event,age_group,gender,count(*) n,sum(CASE WHEN result_type='completed' THEN 1 ELSE 0 END) completed
        FROM matches WHERE tournament_id=? AND event<>'' GROUP BY event ORDER BY n DESC`,[id]);
      const champs={},finals={};
      for(const r of await finalsOf(id)){champs[r.event]=r.winner_id;finals[r.event]=r.loser_id;}
      const mrows=await Q('SELECT match_id,event,stage,gender,day_name,match_date,court,start_time,match_code,result_type,winner_id,loser_id,p1_id,sets_json,winner_rating,loser_rating FROM matches WHERE tournament_id=?',[id]);
      const nameOf=await namesOf([...mrows.flatMap(r=>[r.winner_id,r.loser_id]),...Object.values(champs),...Object.values(finals)]);
      const matches=[];
      for(const r of mrows){ if(r.winner_id==null||r.loser_id==null) continue;
        matches.push({event:r.event,stage:r.stage,gender:r.gender,dayName:r.day_name,date:r.match_date,court:r.court,startTime:r.start_time,matchCode:r.match_code,resultType:r.result_type,
          winnerId:r.winner_id,winnerName:nameOf(r.winner_id),loserId:r.loser_id,loserName:nameOf(r.loser_id),
          winnerRating:r.winner_rating??null,loserRating:r.loser_rating??null,
          score:buildScore(r.sets_json,r.p1_id===r.winner_id),sets:buildSetCols(r.sets_json,r.p1_id===r.winner_id)});}
      for(const c of cats){const cid=champs[c.event],fid=finals[c.event];c.championId=cid||null;c.championName=cid?nameOf(cid):null;c.finalistId=fid||null;c.finalistName=fid?nameOf(fid):null;}
      return {tournament:t,club,categories:cats,matches};
    },
    async club_opponents(q){
      const pid=+q.player,cid=+q.club_id;
      if(!pid||!cid) return {opponents:[]};
      const rows=await Q(`SELECT m.match_id,m.match_date,m.event,m.stage,m.winner_id,m.loser_id,m.p1_id,
        m.tournament_id,m.sets_json,t.name tournament_name,
        opp.player_id opp_id,opp.name opp_name
        FROM matches m
        LEFT JOIN tournaments t ON t.tournament_id=m.tournament_id
        JOIN players opp ON opp.player_id=CASE WHEN m.winner_id=? THEN m.loser_id ELSE m.winner_id END
        WHERE (m.winner_id=? OR m.loser_id=?) AND m.winner_id IS NOT NULL AND m.loser_id IS NOT NULL
          AND opp.club_id=?
        ORDER BY SUBSTR(REPLACE(m.match_date,' ',''),7,4)||SUBSTR(REPLACE(m.match_date,' ',''),4,2)||SUBSTR(REPLACE(m.match_date,' ',''),1,2) DESC`,
        [pid,pid,pid,cid]);
      const byOpp={};
      for(const r of rows){
        const d=byOpp[r.opp_id]||(byOpp[r.opp_id]={oppId:r.opp_id,oppName:r.opp_name,w:0,l:0,matches:[]});
        const won=r.winner_id===pid;
        if(won)d.w++;else d.l++;
        d.matches.push({date:r.match_date,event:r.event,stage:r.stage,won,
          score:buildScore(r.sets_json,r.p1_id===pid),
          tournamentId:r.tournament_id,tournamentName:r.tournament_name});
      }
      return {opponents:Object.values(byOpp).sort((x,y)=>(y.w+y.l)-(x.w+x.l))};
    },
    async club_vs_club(q){
      const ca=+q.club_a,cb=+q.club_b,lim=Math.min(+(q.limit||150),400);
      if(!ca||!cb) return {matches:[],aWins:0,bWins:0,total:0,byGender:{}};
      const rows=await Q(`SELECT m.match_id,m.match_date,m.event,m.stage,m.age_group,m.winner_id,m.loser_id,
        m.p1_id,m.tournament_id,m.sets_json,t.name tournament_name,
        pw.name winner_name,pw.club_id winner_club,
        pl.name loser_name,pl.club_id loser_club,
        pr.gender match_gender
        FROM matches m
        LEFT JOIN tournaments t ON t.tournament_id=m.tournament_id
        JOIN players pw ON pw.player_id=m.winner_id
        JOIN players pl ON pl.player_id=m.loser_id
        LEFT JOIN player_ratings pr ON pr.player_id=m.winner_id
        WHERE m.winner_id IS NOT NULL AND m.loser_id IS NOT NULL
          AND ((pw.club_id=? AND pl.club_id=?) OR (pw.club_id=? AND pl.club_id=?))
        ORDER BY SUBSTR(REPLACE(m.match_date,' ',''),7,4)||SUBSTR(REPLACE(m.match_date,' ',''),4,2)||SUBSTR(REPLACE(m.match_date,' ',''),1,2) DESC
        LIMIT ?`,[ca,cb,cb,ca,lim]);
      let aWins=0,bWins=0;
      const byGender={};
      for(const r of rows){
        const aw=r.winner_club===ca;
        if(aw)aWins++;else bWins++;
        const g=r.match_gender||'Diğer';
        if(!byGender[g])byGender[g]={aWins:0,bWins:0,total:0};
        byGender[g].total++;
        if(aw)byGender[g].aWins++;else byGender[g].bWins++;
      }
      const matches=rows.map(({sets_json:sj,...r})=>({...r,score:buildSetScore(sj,r.winner_id===r.p1_id),fullScore:buildScore(sj,r.winner_id===r.p1_id),sets:buildSetCols(sj,r.winner_id===r.p1_id)}));
      return {matches,aWins,bWins,total:matches.length,byGender};
    },
    // /matchup?p=ID&opps=1,2,3 — mirrors serve.py api_matchup. The UI calls it in
    // chunks so it can show progress; sorting is left to the caller.
    async matchup(q){
      const pid=+q.p, opps=(q.opps||'').split(',').filter(x=>/^\d+$/.test(x)).map(Number).filter(x=>x!==pid);
      // asof=YYYY-MM-DD (= serve.py): only matches before that day, ratings aged to it
      // t=TID (= serve.py): also cut at that tournament's first match (eleme starts days
      // before ikort's start date)
      let asof=q.asof||'';
      if(q.t){const f=(await Q("SELECT MIN(substr(match_date,7,4)||'-'||substr(match_date,4,2)||'-'||substr(match_date,1,2)) f FROM matches WHERE tournament_id=?",[+q.t]))[0];
        if(f&&f.f&&(!asof||f.f<asof)) asof=f.f;}
      const am=/^(\d{4})-(\d{2})-(\d{2})$/.exec(asof);
      const meta=await snapshot(), config=meta?.config;
      const today=am?Math.round(Date.UTC(+am[1],+am[2]-1,+am[3])/864e5):meta?Date.parse(meta.asOf)/864e5:Math.floor(Date.now()/864e5);
      const ids=[pid,...opps], info={};
      const H=await muHistories(ids,!!meta);
      const hist=x=>{const h=H.get(x);return am?h.filter(r=>r.day&&r.day<today):h;};
      for(const r of await Q(`SELECT p.player_id,p.name,p.club_id,p.birth_year,cl.abbrev club_abbrev,cl.name club_name FROM players p
          LEFT JOIN clubs cl ON cl.club_id=p.club_id WHERE p.player_id IN (SELECT value FROM json_each(?))`,[J(ids)])) info[r.player_id]=r;
      const ha=hist(pid), me=info[pid]||{player_id:pid};
      const hbs=new Map(opps.map(o=>[o,hist(o)])), clubOf=await muClubMap([ha,...hbs.values()],ids);
      const projected=new Map();
      if(meta&&!am) for(const r of await Q(`SELECT player_id,coalesce(adj_rating,rating) elo FROM player_ratings
          WHERE player_id IN (SELECT value FROM json_each(?))`,[J(ids)])) projected.set(r.player_id,r.elo);
      const rating=(x,h)=>projected.get(x)??muRatingNow(h,info[x]?.birth_year,today,config);
      const ra=rating(pid,ha), da=meta?correction(ha,today,ra,meta.forecast):null;
      const out=opps.map(o=>{const hb=hbs.get(o),oi=info[o]||{},rb=rating(o,hb);
        return {playerId:o,name:oi.name||null,clubId:oi.club_id||null,clubAbbrev:oi.club_abbrev||null,...muSummary(hb,today),
          ratingNow:Math.round(rb),...matchupModel(ha,hb,pid,o,me.club_id,oi.club_id,clubOf,today,me.birth_year,oi.birth_year,config),
          ...(meta?forecast(ra,rb,da,correction(hb,today,rb,meta.forecast),meta.forecast):{})};});
      const cids=[...new Set(out.flatMap(r=>r.commonList.map(c=>c.opp)))], names={};
      if(cids.length) for(const r of await Q('SELECT player_id,name FROM players WHERE player_id IN (SELECT value FROM json_each(?))',[J(cids)])) names[r.player_id]=r.name;
      for(const r of out) for(const c of r.commonList) c.name=names[c.opp]??null;
      out.sort((x,y)=>x.p-y.p);
      return {snapshot:meta,player:{...me,...muSummary(ha,today),ratingNow:Math.round(ra),asof:am?asof:null},opponents:out};
    },
  };
}
// path + query -> endpoint call (same routing for browser and worker)
async function dbCoreCall(core, parts, q) {
  const r = parts[0];
  if (r === 'player') return core.player(parts[1]);
  if (r === 'elo_report') return core.elo_report(parts[1]);
  if (r === 'h2h') return core.h2h(parts[1], parts[2]);
  if (r === 'common') return core.common(parts[1], parts[2]);
  if (r === 'tournament') return core.tournament(parts[1]);
  if (r === 'club_opponents') return core.club_opponents(q);
  if (r === 'club_vs_club') return core.club_vs_club(q);
  if (r === 'matchup') return core.matchup(q);
  if (r === 'age_bench') return core.age_bench(q);
  return undefined;
}
const DB_CORE_ROUTES = ['player', 'elo_report', 'h2h', 'common', 'tournament', 'club_opponents', 'club_vs_club', 'matchup', 'age_bench'];
root.makeDbCore = makeDbCore; root.dbCoreCall = dbCoreCall; root.DB_CORE_ROUTES = DB_CORE_ROUTES;
})(typeof globalThis !== 'undefined' ? globalThis : this);
