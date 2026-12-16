// Profile "Değerlendir" prompt, shared by the browser (shown under "Promptu Kopyala") and the
// worker (POST /ai/profile builds it from D1, so the browser never sends prompt text).
// Input: the dbcore `player` route result. Keep it pure: no DOM, no window.
(function (root) {
function buildAiPrompt(id,d,byYear,recentForForm){
  const r=d.rating, b=d.player;
  const name=(r&&r.name)||(b&&b.name)||('#'+id);
  const birthYear=b&&b.birth_year?b.birth_year:null;
  const currentYear=new Date().getFullYear();
  const age=birthYear?`${currentYear-birthYear} yaşında (${birthYear} doğumlu)`:'';
  const gender=b&&b.gender?b.gender:'';
  const club=r&&r.club_name?r.club_name:(b&&b.club_name)||'';
  const city=b&&b.city?b.city:'';
  const elo=r?Math.round(r.rating):null;
  const peak=r?Math.round(r.peak_rating):null;
  const firstRating=d.ratingHistory&&d.ratingHistory.length?Math.round(d.ratingHistory[0].rating_after):null;
  const wins=r?r.wins:0, losses=r?r.losses:0;
  const total=wins+losses;
  const pct=total?Math.round(wins/total*100):0;
  const ageGroup=r&&r.age_group?r.age_group:'';
  const overallRank=r?r.overall_rank:null;
  const genderRank=r&&r.gender_rank?r.gender_rank:null;
  const agRank=r&&r.age_group_rank?r.age_group_rank:null;

  // rating trend
  const ratingTrend=elo&&firstRating?(elo>firstRating?`+${elo-firstRating} artış`:`${elo-firstRating} düşüş`):'';
  const peakDiff=elo&&peak&&peak>elo?`(zirveden ${peak-elo} puan düşük)`:'';
  const hist=d.ratingHistory||[];
  const last10hist=hist.slice(-10).map(h=>Math.round(h.rating_after));
  const last5hist=hist.slice(-5).map(h=>Math.round(h.rating_after));
  const recentDelta5=last5hist.length>=2?last5hist[last5hist.length-1]-last5hist[0]:null;
  const recentDelta10=last10hist.length>=2?last10hist[last10hist.length-1]-last10hist[0]:null;
  const ratingSnapshots=hist.length>=4?[
    {label:'İlk maç',v:Math.round(hist[0].rating_after)},
    {label:'%25',v:Math.round(hist[Math.floor(hist.length*0.25)].rating_after)},
    {label:'%50',v:Math.round(hist[Math.floor(hist.length*0.50)].rating_after)},
    {label:'%75',v:Math.round(hist[Math.floor(hist.length*0.75)].rating_after)},
    {label:'Son maç',v:elo},
  ]:[];
  const ratingProgressLine=ratingSnapshots.map(s=>`${s.label}: ${s.v}`).join(' → ');
  const recentTrendLine=[
    last10hist.length>=2?`Son 10 maç: ${recentDelta10>=0?'+':''}${recentDelta10} puan (${last10hist.join(' → ')})`:'',
    last5hist.length>=2?`Son 5 maç: ${recentDelta5>=0?'+':''}${recentDelta5} puan (${last5hist.join(' → ')})`:'',
  ].filter(Boolean).join('\n  ');

  // form band: last 30, sequence string
  const formSeq=(recentForForm||[]).map(m=>{
    if(m.resultType==='walkover') return m.won?'WO↑':'WO↓';
    if(m.resultType==='retirement') return m.won?'Ret↑':'Ret↓';
    return m.won?'G':'M';
  }).join(' ');
  const last30=recentForForm||[];
  const formWins=last30.filter(m=>m.won&&m.resultType==='completed').length;
  const formLosses=last30.filter(m=>!m.won&&m.resultType==='completed').length;

  // yearly breakdown
  const yearlyLines=byYear?Object.entries(byYear).sort(([a],[b])=>a-b).map(([y,v])=>{
    const tot=v.w+v.l; const p=Math.round(v.w/tot*100);
    return `  ${y}: ${v.w}G / ${v.l}M (%${p})`;
  }).join('\n'):'  Veri yok';

  // age group distribution
  const agDist={};
  (d.recentMatches||[]).forEach(m=>{if(m.ageGroup)(agDist[m.ageGroup]=agDist[m.ageGroup]||{w:0,l:0})[m.won?'w':'l']++;});
  const agLines=Object.entries(agDist).sort(([a],[b])=>a-b).map(([ag,v])=>`  ${ag} Yaş: ${v.w}G / ${v.l}M`).join('\n')||'  Veri yok';

  // last 20 completed matches detail
  const last20=d.recentMatches.filter(m=>m.resultType==='completed').slice(0,20).map((m,i)=>{
    const res=m.won?'G':'M';
    const oppRtg=m.opponentRating?` (rakip reyting: ${m.opponentRating})`:'';
    return `  ${i+1}. ${res} · ${m.opponentName||'?'}${oppRtg} · ${m.score||'?'} · ${m.stage||'?'} · ${m.event||'?'} · ${m.date||'?'}`;
  }).join('\n');

  // walkover / retirement stats
  const woWin=d.recentMatches.filter(m=>m.resultType==='walkover'&&m.won).length;
  const woLoss=d.recentMatches.filter(m=>m.resultType==='walkover'&&!m.won).length;
  const retWin=d.recentMatches.filter(m=>m.resultType==='retirement'&&m.won).length;
  const retLoss=d.recentMatches.filter(m=>m.resultType==='retirement'&&!m.won).length;

  // opponent rating analysis (completed matches with rating data)
  const ratedMatches=d.recentMatches.filter(m=>m.resultType==='completed'&&m.opponentRating);
  const playerElo=elo||1200;
  // higher/lower rated totals + win/loss breakdown
  const higherRated=ratedMatches.filter(m=>m.opponentRating>playerElo+50);
  const lowerRated=ratedMatches.filter(m=>m.opponentRating<playerElo-50);
  const upsetWins=higherRated.filter(m=>m.won).sort((a,b)=>b.opponentRating-a.opponentRating);
  const upsetLosses=lowerRated.filter(m=>!m.won).sort((a,b)=>a.opponentRating-b.opponentRating);
  const avgOppWin=ratedMatches.filter(m=>m.won).length?Math.round(ratedMatches.filter(m=>m.won).reduce((s,m)=>s+m.opponentRating,0)/ratedMatches.filter(m=>m.won).length):null;
  const avgOppLoss=ratedMatches.filter(m=>!m.won).length?Math.round(ratedMatches.filter(m=>!m.won).reduce((s,m)=>s+m.opponentRating,0)/ratedMatches.filter(m=>!m.won).length):null;
  const bestWin=upsetWins.length?upsetWins[0]:ratedMatches.filter(m=>m.won).sort((a,b)=>b.opponentRating-a.opponentRating)[0]||null;
  const worstLoss=upsetLosses.length?upsetLosses[0]:null;
  const oppRatingLines=`  Galibiyetlerde ort. rakip reytingi: ${avgOppWin||'—'}
  Mağlubiyetlerde ort. rakip reytingi: ${avgOppLoss||'—'}
  Üst sıradaki rakiplere karşı (rakip >${playerElo+50}): toplam ${higherRated.length} maç → ${upsetWins.length}G / ${higherRated.length-upsetWins.length}M
  Alt sıradaki rakiplere karşı (rakip <${playerElo-50}): toplam ${lowerRated.length} maç → ${lowerRated.length-upsetLosses.length}G / ${upsetLosses.length}M${bestWin?`\n  En değerli galibiyet: ${bestWin.opponentName} (reyting: ${bestWin.opponentRating}) — ${bestWin.score}, ${bestWin.date}`:''}${worstLoss?`\n  En sürpriz mağlubiyet: ${worstLoss.opponentName} (reyting: ${worstLoss.opponentRating}) — ${worstLoss.score}, ${worstLoss.date}`:''}`;

  // Elo loss context: losses within last 20 completed matches (not last 20 losses)
  const last20completed=d.recentMatches.filter(m=>m.resultType==='completed').slice(0,20);
  const recentLosses20=last20completed.filter(m=>!m.won&&m.opponentRating);
  const expectedLosses=recentLosses20.filter(m=>m.opponentRating>playerElo+50);
  const unexpectedLosses=recentLosses20.filter(m=>m.opponentRating<playerElo-50);
  const eloLossContext=recentLosses20.length?
    `  Son 20 tamamlanan maçtaki mağlubiyetler (${recentLosses20.length} adet):\n`+
    `  - Beklenen (rakip >${playerElo+50}): ${expectedLosses.length} maç${expectedLosses.length?` — ${expectedLosses.map(m=>`${m.opponentName}(${m.opponentRating})`).join(', ')}`:''}\n`+
    `  - Sürpriz (rakip <${playerElo-50}): ${unexpectedLosses.length} maç${unexpectedLosses.length?` — ${unexpectedLosses.map(m=>`${m.opponentName}(${m.opponentRating})`).join(', ')}`:''}\n`+
    `  - Yakın seviye (±50): ${recentLosses20.length-expectedLosses.length-unexpectedLosses.length} maç`
    :'  Son 20 tamamlanan maçta reyting verisi olan mağlubiyet yok';

  // Score quality analysis — score is player-oriented: set.a=player, set.b=opponent
  function parseSets(scoreStr){
    if(!scoreStr) return [];
    return scoreStr.trim().split(/\s+/).map(s=>{const p=s.split('-');return p.length===2?{a:+p[0],b:+p[1]}:null;}).filter(Boolean);
  }
  const completedWithScore=d.recentMatches.filter(m=>m.resultType==='completed'&&m.score);
  const threeSetMatches=completedWithScore.filter(m=>parseSets(m.score).length>=3);
  const mtbMatches=threeSetMatches.filter(m=>{const s=parseSets(m.score);const last=s[s.length-1];return last&&Math.max(last.a,last.b)>=8;});
  const threeSetW=threeSetMatches.filter(m=>m.won).length, threeSetL=threeSetMatches.filter(m=>!m.won).length;
  const mtbW=mtbMatches.filter(m=>m.won).length, mtbL=mtbMatches.filter(m=>!m.won).length;
  // dominant: straight sets, every set won by ≥2 (set.a=player score)
  const dominantWins=completedWithScore.filter(m=>{
    if(!m.won) return false;
    const s=parseSets(m.score); if(s.length!==2) return false;
    return s.every(set=>set.a>set.b&&(set.a-set.b)>=3);
  });
  const closeWins=completedWithScore.filter(m=>{
    if(!m.won) return false;
    const s=parseSets(m.score); if(!s.length) return false;
    if(s.length>=3) return true;
    return s.some(set=>Math.abs(set.a-set.b)<=1);
  });
  const dominantLosses=completedWithScore.filter(m=>{
    if(m.won) return false;
    const s=parseSets(m.score); if(s.length!==2) return false;
    return s.every(set=>set.b>set.a&&(set.b-set.a)>=3);
  });
  const scoreQualityLines=
    `  Toplam tamamlanan (skor verisi olan): ${completedWithScore.length} maç\n`+
    `  3. set / MTB'ye giden: ${threeSetMatches.length} maç → ${threeSetW}G / ${threeSetL}M\n`+
    `  Match Tie-Break rekoru: ${mtbW}G / ${mtbL}M (toplam ${mtbMatches.length} MTB)\n`+
    `  Dominant galibiyet (düz setler, ≥2 set farkı): ${dominantWins.length}\n`+
    `  Yakın galibiyet (3. set veya ≤1 fark): ${closeWins.length}\n`+
    `  Dominant mağlubiyet (düz setler, her iki sette oyun farkı ≥3): ${dominantLosses.length}`;

  return `Sen kıdemli bir Türk junior tenis analistisin. Aşağıdaki veriye bakıp KISA, DÜRÜST, nokta-atışı bir değerlendirme yaz. Övgü, dolgu cümle, klişe yok. Aynı sayıyı/bulguyu iki kez kullanma. Yalnızca aşağıdaki veriden konuş; teknik/oyun stili (forehand, servis, agresif/defansif vb.) verisi yok, onlara girme. Veri yoksa kısaca "veri yok" de, uydurma. Toplam ~350 kelimeyi geçme.

## KİMLİK
- İsim: ${name}
- ${age}${gender?' · '+gender:''}
- Kulüp: ${club||'Bilinmiyor'}${city?' · Şehir: '+city:''}
- Yaş Grubu (en yüksek): ${ageGroup?ageGroup+' Yaş':'—'}

## ELO REYTİNG & SIRALAMA
- Güncel Elo (gerçek seviye; yaşla birlikte artar, 11 yaşındaki yeni oyuncu 1500): ${r&&r.adj_rating!=null?Math.round(r.adj_rating):(elo||'—')}${r&&r.adj_pct!=null?' · ±6 ay yaşıtlarının %'+r.adj_pct+"'inden iyi":''} ${ratingTrend?'(kariyer geneli '+ratingTrend+')':''} ${peakDiff}
- Kariyer yayı: ${ratingProgressLine||`${firstRating||'—'} → Zirve: ${peak||'—'} → Güncel: ${elo||'—'}`}
- Kısa vade trendi:
  ${recentTrendLine||'Yeterli veri yok'}
- Genel Sıralama: #${overallRank||'—'} · Cinsiyet: #${genderRank||'—'} · Yaş Grubu: #${agRank||'—'}

## KARİYER MAÇ İSTATİSTİKLERİ
- Toplam tamamlanan: ${wins}G / ${losses}M · %${pct} kazanma
- Toplam maç: ${d.totalMatches} (W.O. galip: ${woWin} · W.O. mağlup: ${woLoss} · Abandoned galip: ${retWin} · Abandoned mağlup: ${retLoss})

## YILLIK GELİŞİM
${yearlyLines}

## YAŞ GRUBUNA GÖRE DAĞILIM
${agLines}

## SON FORM (son ${last30.length} maç, kronolojik)
Sıra: ${formSeq||'—'}
Tamamlanan maçlarda: ${formWins}G / ${formLosses}M

## SON 20 TAMAMLANAN MAÇ (en yeni → eski)
Her satır: sonuç · rakip adı (maç tarihindeki reytingi) · skor · aşama · turnuva türü · tarih
${last20||'  Veri yok'}

## RAKİP REYTİNG ANALİZİ
${oppRatingLines}

## ELO KAYIP BAĞLAMI (son 20 maç mağlubiyetleri)
${eloLossContext}

## SKOR KALİTESİ ANALİZİ
${scoreQualityLines}

---
## ÖNEMLİ MANTIK NOTLARI (uy, ama tekrar etme)
- "%100 kazanma + güçlü rakip (>kendi Elo'su) yok" ise: bunun anlamı tavanın EKSİK değil, ÖLÇÜLMEMİŞ olmasıdır. "Tavan performans eksikliği" deme; "tavan henüz test edilmedi" de.
- MTB / karar seti galibiyet oranı yüksekse "mental zayıf" deme.
- Hiç anlamlı mağlubiyet yoksa istikrar zaten kanıtlı; uzun uzun övme, bir kez söyle geç.
- Skor/sonuç verisinden oyun stili çıkmaz; çıkarsama yapma.

## ÇIKTI FORMATI (tam olarak bu başlıklar, bu sıra, kısa tut)

**Hüküm**
1-2 cümle: oyuncu bugün nerede + önündeki tek en büyük fırsat.

**Seviye**
Tek etiket seç (İl düzeyi / Bölgesel güçlü / Ulusal rekabetçi / Ulusal üst düzey / Milli takım adayı) + tek cümle gerekçe (sıralama + rakip Elo bandı ile).

**3 Net Tespit**
Veriden çıkan en çarpıcı 3 bulgu. Her biri tek satır, şu formatta:
- Kanıt → Sonuç
(Sıradan/beklenen şeyleri yazma; sadece dikkat çekici olanı.)

**Sınırlayıcı & Avantaj**
- En kritik sınırlayıcı: tek cümle + sayı.
- En büyük avantaj: tek cümle + sayı.

**6 Ay – Aksiyon**
3 madde, her biri somut ve ölçülebilir (örn. "kendi Elo'sunun +100 üstü rakiplerle en az 8 maç", "1700+ rakibe karşı set kaybı oranını ölç"). Tahmin/övgü değil, eylem.

**Aileye**
2 cümle, teknik olmayan sade dil: bugün nerede + 6 ayda neye odaklanılmalı.

Kurallar: Toplam ~350 kelime. Markdown başlıklar bold. Madde madde yaz, paragraf şişirme. Aynı sayıyı birden çok bölümde tekrarlama. Güven düşükse "(güven: düşük)" ekle.`;
}

// Inputs the profile screen derives from d (same as player() in index.html).
function buildProfilePrompt(id,d){
  const all=d.recentMatches||[];
  const recentForForm=all.slice(0,30).reverse();
  const byYear={};
  all.filter(m=>m.resultType==='completed').forEach(m=>{const y=(m.date||'').split('.')[2];if(!y)return;(byYear[y]=byYear[y]||{w:0,l:0})[m.won?'w':'l']++;});
  return buildAiPrompt(id,d,byYear,recentForForm);
}
root.buildProfilePrompt = buildProfilePrompt;
})(typeof globalThis !== 'undefined' ? globalThis : this);
