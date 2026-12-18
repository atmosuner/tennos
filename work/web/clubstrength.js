// Kulüp Gücü: renders the club_strength payload written by build_ratings.py (Combined Elo).
// The payload holds only aggregates that club_intelligence.py already suppressed, so the
// browser filters, sorts and pages it without touching player rows. Kulüpler only: the home
// page and player profiles never read it.
(function(root){
  const primary='learned_weighted';
  const modes={learned_weighted:'Kanıt ağırlıklı',equal365:'Eşit · 365 gün',equal180:'Eşit · 180 gün',
    equal90:'Eşit · 90 gün',rd_weighted:'Reyting belirsizliği',decay_weighted:'Yakın maç ağırlığı'};
  const labels={high:'Yüksek',moderate:'Orta',limited:'Sınırlı',insufficient:'Yetersiz',moderate_descriptive:'Orta · betimsel'};
  const reasons={sample:'oyuncu sayısı',effectiveN:'etkin örneklem',coverage:'kapsama',width:'aralık genişliği',spread:'yöntem farkı'};
  const choices=['7-8','9-10','11-12','13-14','Kadın','Erkek','5-19','20+'];
  const grades={high:1,moderate:2,moderate_descriptive:2,limited:3};
  const PAGE=30;
  const escape=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const fmt=(v,d=1)=>v==null?'—':v.toLocaleString('tr-TR',{maximumFractionDigits:d});
  const pct=v=>v==null?'—':'%'+fmt(v*100);
  const day=s=>s?s.split('-').reverse().join('.'):'—';
  const qs=o=>{const s=Object.entries(o).filter(([,v])=>v!==''&&v!=null).map(([k,v])=>k+'='+encodeURIComponent(v)).join('&');return s?'?'+s:'';};
  const note=text=>`<p class="ki-note">${text}</p>`;
  const stamp=d=>`<span class="ki-note">Birleşik Elo · ${escape(d.ratingModelVersion)} · ${day(d.asOf)}${Date.now()-Date.parse(d.asOf)>7*864e5?' · Veriler bir haftadan eski':''}</span>`;
  const tabs=active=>`<nav class="ki-tabs" aria-label="Kulüpler">${[['#/clubs','Kulüp dizini','dir'],['#/clubs/strength','Kulüp gücü','strength']]
    .map(([h,t,k])=>`<a href="${h}"${k===active?' aria-current="page"':''}>${t}</a>`).join('')}</nav>`;
  const unavailable='Yeterli veri yok. Küçük gruplar gizlenir.';
  const definitions=`<details><summary>Nasıl hesaplanıyor?</summary>
    <p>Oyuncunun son reytingli maçından sonraki Elo’su, aynı cinsiyetten ve o maçtaki yaşına yakın en az 50 oyuncuyla karşılaştırılır. Yaş aralığı önce ±6 ay, gerekirse ±1 yıldır. Oyuncunun kendisi hariç tutulur. Eşit puanlar yarım sayılır.</p>
    <p>Son 365 günde en az bir, kariyerinde en az beş tamamlanmış maçı olan oyuncular değerlendirilir. Bağımsız oyuncular da ülke genelindeki karşılaştırma grubundadır. Kulüp için güncel dizinde tek bir ad eşleşmesi gerekir. Geçmiş üyelik bilinmiyor.</p>
    <p>Ham ortalamada her oyuncunun payı eşittir. Ağırlıklı ortalamada reyting belirsizliği daha düşük oyuncuların payı artar. Düzeltilmiş güç, toplam ağırlığa ülke ortalamasında 20 birim daha ekler. Küçük gruplarda sonuç ortalamaya daha çok yaklaşır.</p>
    <p>Güven, örneklemi ve sonuçların yönteme duyarlılığını özetler. Resmî sıralama veya antrenman kalitesi çıkarılamaz. Çizgiyle gösterilen değerler eksik ya da gizlidir.</p></details>`;

  let cache=null;
  async function load(api){
    if(!cache) cache=api('/club_strength').then(d=>{if(!d||!Array.isArray(d.clubs))throw new Error('club strength');return d;})
      .catch(e=>{cache=null;throw e;});
    return cache;
  }

  const cell=(label,value)=>`<div>${label}<strong>${value}</strong></div>`;
  function row(label,r,showInterval=false){
    if(!r?.n) return `<li><b>${escape(label)}</b> · Gizli veya veri yok</li>`;
    return `<li><b>${escape(label)}</b> · ${r.n} oyuncu · Ham ${fmt(r.rawMean)} · Ağırlıklı ${fmt(r.weightedMean)} · Düzeltilmiş ${fmt(r.weightedShrunk)}
      ${showInterval&&r.interval?' · Ortalama aralığı '+r.interval.map(x=>fmt(x)).join('–'):''}
      · Güçlü ${fmt(r.strong?.count)} · Seçkin ${fmt(r.elite?.count)}</li>`;
  }
  function detail(c,meta){
    const m=c?.modes?.[primary];
    if(!m?.n) return `<section class="card ki"><h2>Kulüp gücü</h2>${note(unavailable)}</section>`;
    const r=m.roster||{}, f=m.confidence||{reasons:[]};
    const depth=(label,v)=>`<p><b>${label}</b> · ${v?.count==null?'Gizli':`${v.count} / ${m.n} oyuncu (${pct(v.ratio)}) · ${fmt(v.mass)} / ${fmt(m.evidenceMass)} kanıt birimi (${pct(v.weightedRatio)})`}</p>`;
    return `<section class="card ki"><h2>Gözlemlenen rekabetçi kulüp gücü</h2>${stamp(meta)}
      <div class="ki-grid">${cell('Düzeltilmiş güç',fmt(m.weightedShrunk))}${cell('Sıra',m.rank?'#'+m.rank:'Sıra yok')}
        ${cell('Uygun oyuncu',m.n)}${cell('Güven',labels[f.grade]||'—')}</div>
      <p>Ham ortalama <b>${fmt(m.rawMean)}</b> · Eşit ağırlıkla düzeltilmiş ${fmt(m.rawShrunk)}</p>
      ${m.interval?`<p>Ağırlıklı ortalama <b>${fmt(m.weightedMean)}</b> · Koşullu %95 aralık ${m.interval.map(x=>fmt(x)).join('–')}</p>
      ${note('Aralık, mevcut oyunculardan yeniden örnekleme yapıldığında ağırlıklı ortalamanın değişimini gösterir. Rakip ağını ve reyting hatasını kapsamaz.')}`:''}
      <h3>Gözlemlenen kadro</h3><p>${fmt(r.observed)} genç → ${fmt(r.active365)} aktif → ${m.n} uygun · Kapsama ${pct(r.coverage)}</p>
      ${note([30,90,180].map(h=>h+' günde '+fmt(r['active'+h])+' aktif').join(' · '))}
      ${depth('Güçlü · 75. yüzdelik ve üstü',m.strong)}${depth('Seçkin · 90. yüzdelik ve üstü',m.elite)}
      ${m.potential?note('Aynı cinsiyette, en çok bir yaş farklı olası güçlü akran ortancası '+fmt(m.potential.median)+' · Kanıt ağırlığı '+fmt(m.potential.mass)+'. Antrenman grupları bilinmiyor.'):''}
      <details><summary>Yaş, cinsiyet ve deneyim</summary>${note('Yaş, veri tarihinde hesaplanır. 20+ en az 20 tamamlanmış maç demektir. Sıra yalnız genel kadro içindir.')}
      <ul>${choices.map(k=>row(k+(k==='5-19'||k==='20+'?' maç':''),c.segments?.[k],true)).join('')}</ul></details>
      <details><summary>Güven ve yöntemler</summary>
      <p>Toplam kanıt ağırlığı ${fmt(m.evidenceMass)} · Etkin örneklem ${fmt(m.effectiveN)} · Ortanca belirsizlik ${fmt(f.medianRD)}</p>
      <p>Aynı kadroda yöntem farkı ${fmt(f.spread)} · Daha yakın dönem kadrosunda en büyük değişim ${fmt(f.recentShift)} · Son 90 günde aktif payı ${pct(f.recent90Fraction)}</p>
      <p>Karşılaştırılabilir son kulüp kodu ${fmt(f.comparable)} · Uyum ${pct(f.agreement)}. Kaynak mevcut dizindir.</p>
      <p>Daha sıkı ölçütlerle ${labels[f.stricter]||'—'} · Daha esnek ölçütlerle ${labels[f.looser]||'—'} ${f.reasons?.length?'· Sınırlayan etkenler '+f.reasons.map(k=>reasons[k]||k).join(', '):''}</p>
      ${note('Yüksek güven için en az 25 oyuncu, 20 etkin örneklem, %80 kapsama, en çok 20 puan aralık ve 5 puan yöntem farkı gerekir. Orta için eşikler 15, 12, %65, 30 ve 10 puandır.')}
      <ul>${Object.keys(modes).map(k=>row(modes[k],c.modes[k])).join('')}</ul></details>
      ${definitions}</section>`;
  }

  // Same filters and order as the feature-branch /intelligence list, done in the browser.
  function select(data,q){
    const seg=choices.includes(q.segment)?q.segment:'';
    let sort=q.sort||'strength';
    if(seg&&['rank','active','confidence'].includes(sort)) sort='strength';
    const key={strength:v=>-v.weightedShrunk,raw:v=>-v.rawMean,weighted:v=>-v.weightedMean,eligible:v=>-v.n,
      rank:(v,m)=>m.rank,active:(v,m)=>-m.roster?.active365,confidence:(v,m)=>grades[m.confidence?.grade]??4}[sort];
    const rows=data.clubs.map(c=>({c,m:c.modes?.[primary]||{},v:seg?c.segments?.[seg]:c.modes?.[primary]}))
      .filter(x=>x.v?.n&&(!q.city||x.c.city===q.city)&&(q.boutique!=='1'||(x.m.n>=10&&x.m.roster?.active365<=35)));
    const val=x=>{const k=key(x.v,x.m);return k==null||Number.isNaN(k)?Infinity:k;};
    rows.sort((a,b)=>val(a)-val(b)||a.c.clubId-b.c.clubId);
    return {rows,sort,segment:seg};
  }
  function listHtml(data,q){
    const opts=(pairs,v)=>pairs.map(([key,name])=>`<option value="${escape(key)}"${key===v?' selected':''}>${escape(name)}</option>`).join('');
    const {rows,sort,segment}=select(data,q);
    const offset=Math.min(Math.max(0,+q.offset||0),Math.max(0,rows.length-1));
    const sorts=[['strength','Düzeltilmiş güç'],['raw','Ham ortalama'],['weighted','Ağırlıklı ortalama'],['eligible','Uygun oyuncu']];
    if(!segment) sorts.push(['rank','Sıra'],['active','Aktif oyuncu'],['confidence','Güven']);
    const cities=[...new Set(data.clubs.map(c=>c.city).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'tr'));
    const page=rows.slice(offset,offset+PAGE);
    return `<div class="ki">${tabs('strength')}<h1>Gözlemlenen rekabetçi kulüp gücü</h1>
      ${stamp(data)} · ${fmt(data.peerCount)} oyunculuk karşılaştırma grubu
      ${note('En az 10 uygun oyuncu varsa sıra gösterilir. Güven, gözlemin ne kadar sağlam olduğunu anlatır.')}
      <form id="ki-filters" class="ki-grid">
        <label>Şehir<select name="city">${opts([['','Tümü'],...cities.map(k=>[k,k])],q.city||'')}</select></label>
        <label>Grup<select name="segment">${opts([['','Tüm kadro'],...choices.map((k,i)=>[k,k+(i<4?' yaş':i>5?' maç':'')])],segment)}</select></label>
        <label>Sıralama<select name="sort">${opts(sorts,sort)}</select></label>
        <label>Kadro<select name="boutique">${opts([['','Tümü'],['1','Kompakt']],q.boutique||'')}</select></label>
      </form>
      ${q.boutique==='1'?note('Keşif filtresi · En az 10 uygun ve son 365 günde en çok 35 aktif oyuncu. Küçük gruplarda düzeltmenin payı artar.'):''}
      ${definitions}
      <div class="ki-actions"><b aria-live="polite">${rows.length} kulüp</b><button type="button" id="ki-clear">Seçimi temizle</button><button type="button" id="ki-compare" disabled>Karşılaştır · 2–4 kulüp</button></div>
      <div class="ki-results">${page.map(({c,m,v})=>`<article class="ki-row">
          <label><input type="checkbox" value="${c.clubId}" aria-label="${escape(c.name)} karşılaştır">${!segment&&m.rank?'#'+m.rank:''}</label>
          <div><a href="#/club/${c.clubId}">${escape(c.name)}</a>${note([c.city,v.n+' uygun',m.roster?fmt(m.roster.active365)+' aktif · '+pct(m.roster.coverage)+' kapsama':'',m.confidence?'Güven '+(labels[m.confidence.grade]||'—'):''].filter(Boolean).map(escape).join(' · '))}</div>
          <div>Düzeltilmiş<b>${fmt(v.weightedShrunk)}</b></div>
          <div>Ham<b>${fmt(v.rawMean)}</b></div><div>Ağırlıklı<b>${fmt(v.weightedMean)}</b></div>
          <div>Güçlü / Seçkin<b>${pct(v.strong?.ratio)} / ${pct(v.elite?.ratio)}</b></div></article>`).join('')||note('Bu filtrelerle gösterilebilir kulüp yok.')}</div>
      <div class="ki-actions">${offset?`<button type="button" data-offset="${Math.max(0,offset-PAGE)}">Önceki</button>`:''}
      ${offset+PAGE<rows.length?`<button type="button" data-offset="${offset+PAGE}">Sonraki</button>`:''}</div></div>`;
  }

  const selected=new Set();
  async function list(q,api,container){
    container.innerHTML='<p role="status">Kulüpler yükleniyor…</p>';
    const hash=location.hash;
    try{
      const data=await load(api);
      if(location.hash!==hash)return;
      container.innerHTML=listHtml(data,q);
      const form=container.querySelector('form'), button=container.querySelector('#ki-compare');
      const change=offset=>{
        const next=Object.fromEntries(new FormData(form));
        if(next.segment&&['rank','confidence','active'].includes(next.sort))next.sort='strength';
        location.hash='#/clubs/strength'+qs({...next,offset:+offset||''});
      };
      form.onchange=()=>change(0);
      for(const b of container.querySelectorAll('[data-offset]')) b.onclick=()=>change(b.dataset.offset);
      const boxes=[...container.querySelectorAll('input[type=checkbox]')];
      function refresh(){
        button.disabled=selected.size<2;
        button.textContent='Karşılaştır · '+selected.size+' / 4 kulüp'+(selected.size<2?' (en az 2)':'');
        for(const box of boxes){
          box.checked=selected.has(box.value);
          box.disabled=!box.checked&&selected.size>=4;
        }
      }
      for(const box of boxes)box.onchange=()=>{if(box.checked)selected.add(box.value);else selected.delete(box.value);refresh();};
      container.querySelector('#ki-clear').onclick=()=>{selected.clear();refresh();};
      refresh();
      button.onclick=()=>{location.hash='#/clubs/strength/compare'+qs({ids:[...selected].join(',')});};
    }catch(e){container.innerHTML=tabs('strength')+'<p role="alert">Kulüp gücü yüklenemedi. <a href="#/clubs">Dizine dön</a></p>';}
  }
  async function compare(q,api,container){
    container.innerHTML='<p role="status">Karşılaştırma yükleniyor…</p>';
    const hash=location.hash, back='<a href="#/clubs/strength">← Kulüp seçimine dön</a>';
    try{
      const d=await load(api);
      if(location.hash!==hash)return;
      const ids=[...new Set((q.ids||'').split(',').map(Number))];
      const found=ids.map(id=>d.clubs.find(c=>c.clubId===id)).filter(Boolean);
      if(ids.length<2||ids.length>4||found.length!==ids.length){container.innerHTML=back+note('Listeden 2–4 kulüp seçin.');return;}
      container.innerHTML='<div class="ki">'+back+'<h1>Kulüp karşılaştırması</h1>'+note('Tüm kadrolar · Aynı ulusal karşılaştırma grubu')+
        '<div class="ki-compare">'+found.map(c=>`<article><h2>${escape(c.name)}</h2>${detail(c,d)}</article>`).join('')+'</div></div>';
    }catch(e){container.innerHTML=back+'<p role="alert">Kulüp gücü yüklenemedi.</p>';}
  }
  // Club profile card; nothing when the club has no published aggregate.
  async function card(id,api){
    try{
      const d=await load(api), c=d.clubs.find(x=>x.clubId===+id);
      return c?detail(c,d):'';
    }catch(e){return '';}
  }
  root.KxClubStrength={list,compare,card,tabs,detail,select};
})(globalThis);
