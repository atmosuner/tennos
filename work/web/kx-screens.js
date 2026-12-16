// Kortex screens (design/kortex boards). Each screen renders into #app from live routes.
(function () {
  'use strict';
  const K = window.KX, M = window.KxM, esc = K.esc, api = p => window.dbApi(p);
  const app = () => document.getElementById('app');
  const set = h => { app().innerHTML = h; };
  const ymd = d => { const t = M.dayToDate(d); return t.getUTCFullYear() * 1e4 + (t.getUTCMonth() + 1) * 100 + t.getUTCDate(); };
  let seq = 0;                                   // stale-render guard: a newer route wins
  const live = s => s === seq;

  // ---------- shared pieces ----------
  // tournaments (core db): name, city, surface, dates — cached once per session
  let TL = null;
  async function tourList() {
    if (!TL) TL = api('/tournaments?include_ongoing=1&limit=700').then(r => r.tournaments || []).catch(() => []);
    return TL;
  }
  async function tinfo(tid) { return (await tourList()).find(t => +t.tournament_id === +tid) || null; }
  const SURF = { 'Sert': 'sert zemin', 'Toprak': 'toprak zemin', 'Çim': 'çim zemin', 'Hard': 'sert zemin', 'Clay': 'toprak zemin' };
  function rangeTxt(days) {
    if (!days.length) return '';
    const a = M.dayToDate(Math.min(...days)), b = M.dayToDate(Math.max(...days));
    if (+a === +b) return `${a.getUTCDate()} ${M.MON_LONG[a.getUTCMonth()]}`;
    return a.getUTCMonth() === b.getUTCMonth() ? `${a.getUTCDate()}–${b.getUTCDate()} ${M.MON_LONG[b.getUTCMonth()]}`
      : `${a.getUTCDate()} ${M.MON_LONG[a.getUTCMonth()]} – ${b.getUTCDate()} ${M.MON_LONG[b.getUTCMonth()]}`;
  }
  const tTitle = n => String(n || '').replace(/\s*Turnuvası\s*$/i, '');
  // klasman tile data: last list row of the player's own list type
  // 12/14 yaş lists first (own age group preferred); younger players (8–10 yaş) only have the
  // İ-KORT genel klasman list. tag/short/tagl are the labels; src says where the rank comes from.
  function klasmanOf(d) {
    const H = d.p.klasmanHistory || [];
    const rows = H.filter(r => r.type === 'KLASMAN_12' || r.type === 'KLASMAN_14');
    let last;
    if (rows.length) {
      const want = d.ag >= 13 ? 'KLASMAN_14' : 'KLASMAN_12';
      const own = rows.filter(r => r.type === want), L = own.length ? own : rows;
      last = L[L.length - 1];
    } else {
      const g = H.filter(r => r.type === 'KLASMAN_GENEL');
      if (!g.length) return null;
      last = g[g.length - 1];
    }
    const genel = last.type === 'KLASMAN_GENEL', ag = genel ? null : last.type === 'KLASMAN_14' ? 14 : 12;
    return { type: last.type, ag, genel, year: last.year, week: last.week, puan: last.puan,
      short: genel ? '' : String(ag), tag: genel ? '' : ag + ' YAŞ', tagl: genel ? '' : ag + ' yaş',
      src: genel ? 'İ-KORT sırası' : 'hesaplanan, resmi değil' };
  }
  // the snapshot shown as "Son ziyaretinizden beri": data day of the previous visit
  function visitWindow(id, d) {
    const v = K.store.visit(id);                 // {prev, cur, pct, adj}
    const day = d.today;
    let prev = v ? v.prev : null, snap = v ? v.snapPrev : null;
    if (!v || v.cur !== day) {                   // a new data day since the last visit: roll forward
      prev = v ? v.cur : null; snap = v ? v.snapCur : null;
      if (K.store.ok) K.store.putVisit(id, { prev, cur: day, snapPrev: snap, snapCur: { pct: d.r.adj_pct, adj: d.adj } });
    }
    return { prev, snap };
  }
  const header = (eyebrow, title, sub, actions) => `<header class="page-hd"><div class="t">${eyebrow ? `<div class="eyebrow">${eyebrow}</div>` : ''}<h1 class="h1">${title}</h1>${sub ? `<div class="sub">${sub}</div>` : ''}</div>${actions ? `<div style="display:flex;gap:10px;flex-wrap:wrap">${actions}</div>` : ''}</header>`;
  const ABL = ["'dan", "'tan", "'tan", "'tan", "'tan", "'dan", "'den", "'dan", "'den", "'den", "'tan", "'dan"];
  const fromDay = d => { const t = M.dayToDate(d); return `${t.getUTCDate()} ${M.MON[t.getUTCMonth()]}${ABL[t.getUTCMonth()]}`; };
  const dataEyebrow = () => `İ-KORT VERİSİ ${M.dlong(K.today()).toLocaleUpperCase('tr')}`;

  // ---------- Oyuncum (F-101 · F-103 · F-104) ----------
  async function home() {
    const s = ++seq;
    const id = window.KXcur || K.store.mine;
    if (!id) return ilk();
    const f = K.store.get(id);
    set(`<div class="d-only" style="display:flex;flex-direction:column;gap:20px">${header('OYUNCUM', esc(f ? f.name : ''), '')}${K.skelTiles(4)}${K.skelCard(5)}</div>
      <div class="m-only" style="flex-direction:column;gap:16px">${K.skelCard(3)}${K.skelTiles(3)}</div>`);
    let d;
    try { d = await K.player(id); } catch (e) { if (live(s)) set(K.errBox('Oyuncu verisi alınamadı. Bağlantınızı kontrol edin.', 'route()')); return; }
    if (!live(s)) return;
    window.KXcur = null;
    const W3 = M.windowStats(d.G, 3, d.today, d.adj), W6 = M.windowStats(d.G, 6, d.today, d.adj), W12 = M.windowStats(d.G, 12, d.today, d.adj);
    const fm = M.form(d.G, 10), rd = d.r.rating_rd;
    const active = d.G.length && d.today - d.G[d.G.length - 1].d <= 180;
    const mine = +id === +K.store.mine, role = f ? f.role : 'other';
    const peak = Math.max(d.r.peak_rating || 0, d.adj || 0);
    const kl = klasmanOf(d);
    const vw = visitWindow(id, d);
    const lastT = d.G.length ? d.G[d.G.length - 1].tid : null;
    const since = vw.prev != null ? M.sinceVisit(d.G, vw.prev, d.adj) : null;
    const showGames = since && since.n ? since.games : d.G.filter(g => g.tid === lastT);
    const sinceLbl = since ? `${fromDay(vw.prev)} beri` : 'İlk ziyaret · son turnuva';
    const dg = since && since.n ? since : (() => { const S = showGames, w = S.filter(g => g.won).length; return { n: S.length, w, l: S.length - w, elo: S.length ? d.adj - S[0].rb : 0, upsets: S.filter(g => g.upset).length }; })();
    const pctConf = K.confOf(d.r.matches, rd, active);
    const pct = d.r.adj_pct, pctN = d.r.adj_n;
    const series = M.monthlySeries(d.G, d.today, d.adj);
    const ser = series.map(p => ({ v: p.v, label: `${M.MON[p.m]} ${p.y}` }));
    const xl = K.seriesXL(series);
    const d12 = W12.delta;
    const yorumElo = d12 == null ? 'Son 12 ayda maç yok.' :
      `Elo yaşla birlikte yılda ~120 artar; 12 ayda ${M.sgn(d12)}${d12 > 240 ? `, bunun yaklaşık ${['', 'bir', 'iki', 'üç', 'dört', 'beş'][Math.min(5, Math.round(d12 / 120))] || Math.round(d12 / 120)} katı` : d12 > 120 ? ', bunun biraz üstünde' : d12 >= 60 ? ', yaş artışına yakın' : ', yaş artışının altında'}.`;
    const peers = api(`/peers?id=${id}&today=${ymd(d.today)}`).catch(() => null);
    const CAP = 8, recent = showGames.slice().reverse();
    const more = recent.length > CAP ? `<a href="#/player/${id}/maclar" style="font-size:13px;font-weight:600;display:block;padding-top:10px">Tüm ${recent.length} maç →</a>` : '';
    const sinceRows = recent.slice(0, CAP).map(g => K.matchRow(g, { pid: id })).join('') + more;
    const story = digestStory(recent);
    const ti = lastT ? await tinfo(lastT) : null;
    if (!live(s)) return;
    const tg = d.G.filter(g => g.tid === lastT);
    const tLine = lastT ? [tTitle(tg[0] && tg[0].tname), M.titleTR(tg[0] && tg[0].city), rangeTxt(tg.map(g => g.d)), ti && SURF[ti.surface] ? SURF[ti.surface] : ''].filter(Boolean).join(' · ') : '';
    const upTxt = dg.upsets ? `${dg.upsets} sürpriz galibiyet` : 'sürpriz galibiyet yok';
    const pctTxt = pct != null ? `±6 ay içinde doğmuş ${M.intTR(pctN)} oyuncunun ${M.pctAbl(pct)} iyi.` : 'Yaşıt karşılaştırması için yeterli veri yok.';
    const deltaTxt = (w, m) => w.delta == null ? `Son ${m} ayda maç yok.` : `Son ${m} ayda ${M.intTR(Math.abs(w.delta))} puan ${w.delta >= 0 ? 'arttı' : 'azaldı'} (${w.n} maç). Kariyer zirvesi ${M.intTR(peak)}.`;
    const arrow = v => v == null ? '' : `<span style="font-size:18px" class="${v >= 0 ? 'pos' : 'neg'}">${v >= 0 ? '▲' : '▼'} ${M.intTR(Math.abs(v))}</span>`;
    const snapNote = vw.snap && vw.snap.pct != null && pct != null ? `Yaşına göre seviye ${M.pctTR(vw.snap.pct)} → ${M.pctTR(pct)}.` : 'Yaşına göre seviye değişimi için önceki anlık görüntü yok.';
    const klTile = kl ? K.tile({ label: `RESMİ KLASMAN${kl.tag ? ' · ' + kl.tag : ''}`, value: M.intTR(kl.puan), unit: 'puan', meaning: `<span id="kxKr">Sıra <b class="num">…</b></span> <span class="calc">${kl.src}</span>` })
      : K.tile({ label: 'RESMİ KLASMAN', value: '<span class="kxKv">—</span>', none: true, meaning: '<span class="kxKm">İ-KORT\'tan alınıyor…</span>' });
    const per = home.per || '3';
    const P = { 3: W3, 6: W6, 12: W12 }[per];
    const gelisimM = gelisimCard(P, +per, rd, id);

    set(`
<div class="d-only" style="display:flex;flex-direction:column;gap:20px">
  ${header(`OYUNCUM · ${dataEyebrow()}`, esc(d.name), `${esc(d.club)} · ${d.by || ''} · ${d.ag ? d.ag + ' yaş ' : ''}${d.gender === 'Kadın' ? 'kızlar' : 'erkekler'} · kariyer ${d.r.matches || 0} maç`,
    `<a class="btn2" href="#/player/${id}">Profil</a><a class="btn2" href="#/player/${id}/performans">Performans</a><a class="btn" href="#/compare?a=${id}">${mine ? 'Takım arkadaşıyla karşılaştır' : 'Karşılaştır'}</a>`)}
  ${!mine ? `<div class="inset" style="display:flex;align-items:center;gap:12px;flex-wrap:wrap"><span style="flex:1">${esc(d.name)} · ${role === 'team' ? 'takım arkadaşı' : 'takipte'} — özet görünümü.</span>${K.store.mine ? `<button class="btn2 sm" onclick="KX.pick(${K.store.mine})">Benim oyuncuma dön</button>` : ''}</div>` : ''}
  <section aria-label="Durum" class="grid-auto">
    ${K.tile({ label: 'YAŞINA GÖRE SEVİYE', confc: pctConf, dark: true, value: M.pctTR(pct), meaning: `<div class="bar lime" style="margin:0 0 10px"><i style="width:${pct || 0}%"></i></div>${pctTxt}` })}
    ${K.tile({ label: 'ELO', confc: K.confOf(W3.n, rd, active), value: `${M.intTR(d.adj)} ${arrow(W3.delta)}`, meaning: deltaTxt(W3, 3) })}
    ${klTile}
    ${K.tile({ label: 'FORM · SON 10 MAÇ', confc: K.confOf(fm.n, rd, active), value: `${fm.w}G ${fm.l}M`, meaning: `${K.formRow(fm.list)}<div style="margin-top:8px">Beklenenin <b>${M.decTR(Math.abs(fm.xa))}</b> galibiyet ${fm.xa >= 0 ? 'üstünde' : 'altında'}.</div>` })}
  </section>
  <div class="cols">
    <div class="c-main">
      <section class="card p24" style="gap:16px">
        <div class="hd"><h2 class="h2 lg">Son ziyaretinizden beri</h2><span class="small muted" style="font-size:13px">${sinceLbl}</span></div>
        <div class="inset" style="display:flex;gap:24px;flex-wrap:wrap">
          <div><div class="kpi" style="font-size:24px">${dg.n} maç</div><div class="small muted">${dg.w}G ${dg.l}M</div></div>
          <div><div class="kpi ${K.deltaCls(Math.round(dg.elo))}" style="font-size:24px">${M.sgn(dg.elo)}</div><div class="small muted">Elo</div></div>
          <div><div class="kpi" style="font-size:24px">${dg.upsets}</div><div class="small muted">sürpriz galibiyet</div></div>
          <div class="note" style="flex:1 1 200px;align-self:center">Kariyer zirvesi: ${M.intTR(peak)} Elo. ${snapNote}</div>
        </div>
        ${tLine ? `<div style="font-size:13px;font-weight:600;color:var(--muted)">${esc(tLine)}</div>` : ''}
        <div>${sinceRows || '<p class="muted">Bu dönemde maç yok.</p>'}</div>
        ${story ? `<div class="note">${story}</div>` : ''}
      </section>
      <section class="card p24">
        <div class="hd"><h2 class="h2 lg">Elo yükseliyor mu?</h2><a href="#/player/${id}/performans" style="font-size:13px;font-weight:600">Ayrıntılı performans →</a></div>
        ${K.lineChart(ser, { xlabels: xl, aria: `Elo 12 ayda ${M.intTR(series[0].v)}'den ${M.intTR(d.adj)}'e` })}
        ${K.yorum(yorumElo)}
      </section>
    </div>
    <div class="c-side">
      <section class="card p24" style="gap:14px">
        <div class="hd"><h2 class="h2">Gelişim · 3 ay</h2><span class="conf ${K.confOf(W3.n, rd, active).key}">${K.confOf(W3.n, rd, active).label} · n=${W3.n}</span></div>
        <div class="kv"><span>Elo değişimi</span><b class="num ${K.deltaCls(W3.delta)}">${M.sgn(W3.delta)}</b></div>
        <div class="kv"><span>Beklenen vs gerçek</span><b class="num">${W3.n >= 5 ? M.sgn(W3.xa, 1) + ' galibiyet' : 'Yetersiz veri'}</b></div>
        <div class="kv"><span>Kendinden güçlülere</span><b class="num">${W3.bands.g[0]}–${W3.bands.g[1]} (${W3.bands.g[0] + W3.bands.g[1]})</b></div>
        <div class="kv"><span>Ortalama rakip Elo</span><b class="num">${M.intTR(W3.oppavg)}</b></div>
        <a href="#/player/${id}/performans" style="font-size:13px;font-weight:600">3 / 6 / 12 ay gelişimi →</a>
      </section>
      ${nextTournament(lastT)}
      <section class="card p24" style="gap:10px" id="kxPeers">
        <div class="hd" style="align-items:center"><h2 class="h2">Seviyemdekiler</h2><span class="faz">FAZ 2</span></div>
        <div class="loadline">Yükleniyor…</div>
      </section>
    </div>
  </div>
</div>

<div class="m-only" style="flex-direction:column;gap:16px;margin:-16px -16px 0">
  <header style="background:var(--rail);color:#F4F5F0;padding:20px 20px 24px;display:flex;flex-direction:column;gap:16px">
    <div style="display:flex;align-items:center;justify-content:space-between"><span style="font-family:var(--f-disp);font-weight:700;font-size:16px;letter-spacing:.14em">KORTEX</span>
      <a href="#/yardim" aria-label="Yardım" style="width:44px;height:44px;display:flex;align-items:center;justify-content:center;color:#D5DCE5">${K.icon('help', 20)}</a></div>
    <button aria-label="Oyuncu değiştir" aria-haspopup="dialog" onclick="KX.switcher()" style="display:flex;align-items:center;gap:12px;padding:0;background:transparent;border:0;color:#F4F5F0;text-align:left;cursor:pointer;min-height:44px">
      ${K.av(d.name, mine, 'lg')}<span style="flex:1;min-width:0"><span style="display:block;font-family:var(--f-disp);font-weight:700;font-size:24px;line-height:1.1">${esc(d.name)}</span>
      <span style="display:block;font-size:13px;color:#9AA7B8">${esc(d.club)} · ${d.by || ''} · ${mine ? 'Benim oyuncum' : role === 'team' ? 'Takım arkadaşı' : 'Takipte'}</span></span>
      <span style="color:#9AA7B8">${K.icon('down')}</span></button>
    <div style="display:flex;flex-direction:column;gap:8px;padding:16px;border-radius:14px;background:#18263A">
      <div style="display:flex;justify-content:space-between;font-size:11px;font-weight:600;color:#9AA7B8"><span>YAŞINA GÖRE SEVİYE</span><span style="color:var(--lime)">${pctConf.label}</span></div>
      <div style="display:flex;align-items:baseline;gap:10px"><span class="num" style="font-family:var(--f-disp);font-weight:600;font-size:44px;line-height:1">${M.pctTR(pct)}</span>
        <span style="font-size:13px;line-height:1.35;color:#D5DCE5">${pct != null ? `yaşıtlarının ${M.pctAbl(pct)} iyi` : 'yetersiz veri'}</span></div>
      <div class="bar lime"><i style="width:${pct || 0}%"></i></div>
    </div>
  </header>
  <div style="padding:0 16px;display:flex;flex-direction:column;gap:16px">
    ${!mine && K.store.mine ? `<div class="inset" style="display:flex;align-items:center;gap:10px"><span style="flex:1;font-size:13px">Özet görünümü</span><button class="btn2 sm" onclick="KX.pick(${K.store.mine})">Benim oyuncuma dön</button></div>` : ''}
    <div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px">
      <a class="tile" href="#/player/${id}" style="padding:12px;gap:4px"><span class="lbl">ELO</span><span class="kpi" style="font-size:22px">${M.intTR(d.adj)}</span><span class="small ${K.deltaCls(W3.delta)}" style="font-weight:600">${W3.delta == null ? '—' : (W3.delta >= 0 ? '▲ ' : '▼ ') + M.intTR(Math.abs(W3.delta)) + ' · 3 ay'}</span></a>
      <div class="tile" style="padding:12px;gap:4px"><span class="lbl">${kl && kl.short ? 'KLASMAN · ' + kl.short : 'KLASMAN'}</span><span class="kpi" style="font-size:22px">${kl ? M.intTR(kl.puan) + ' puan' : '<span class="kxKv">—</span>'}</span><span class="small muted" id="kxKrM">${kl ? '# … · ' + (kl.genel ? 'İ-KORT' : 'hesaplanan') : '<span class="kxKm">İ-KORT…</span>'}</span></div>
      <div class="tile" style="padding:12px;gap:4px"><span class="lbl">FORM · 10</span><span class="kpi" style="font-size:22px">${fm.w}G ${fm.l}M</span><span class="small ${fm.xa >= 0 ? 'pos' : 'neg'}" style="font-weight:600">${M.sgn(fm.xa, 1)} beklenen</span></div>
    </div>
    <section class="card" style="gap:10px">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px"><div><h2 class="h2" style="font-size:18px">Son ziyaretinizden beri</h2>
        <div class="small t2">${dg.n} maç · ${dg.w}G ${dg.l}M · <b class="${K.deltaCls(Math.round(dg.elo))}">${M.sgn(dg.elo)} Elo</b> · ${dg.upsets} sürpriz</div></div>
        <button class="btn-danger" style="color:var(--link);height:32px;font-size:13px" onclick="KXS.toggleDigest()" id="kxDigBtn">${home.digest === false ? 'Göster' : 'Gizle'}</button></div>
      <div id="kxDig" ${home.digest === false ? 'hidden' : ''}>
        ${tLine ? `<div style="font-size:12px;font-weight:600;color:var(--muted)">${esc(tLine.split(' · ').slice(0, 3).join(' · '))}</div>` : ''}
        ${recent.slice(0, CAP).map(g => K.matchRow(g, { pid: id, scoreInSub: true })).join('')}${more}
        ${story ? `<div class="small t2" style="padding-top:8px;line-height:1.45">${story}</div>` : ''}
        ${since && since.n ? '' : '<div class="small muted" style="padding-top:8px">İlk ziyaretiniz: son turnuva gösteriliyor.</div>'}
      </div>
    </section>
    <section class="card" style="gap:12px" id="kxGelM">${gelisimM}</section>
    ${nextTournament(lastT, true)}
    <div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px">
      <a class="btn" href="#/compare?a=${id}" style="height:48px;border-radius:12px;white-space:normal;text-align:center;line-height:1.2">${mine ? 'Takım arkadaşıyla karşılaştır' : 'Karşılaştır'}</a>
      <a class="btn2" href="#/player/${id}" style="height:48px;border-radius:12px">Profil</a>
    </div>
  </div>
</div>`);
    fillKlasmanRank(d, kl);
    peers.then(P => {
      const el = document.getElementById('kxPeers'); if (!el || !live(s)) return;
      if (!P || P.error) { el.innerHTML = `<div class="hd"><h2 class="h2">Seviyemdekiler</h2><span class="faz">FAZ 2</span></div><p class="muted small">Seviye listesi için Elo gerekli.</p>`; return; }
      el.innerHTML = `<div class="hd" style="align-items:center"><h2 class="h2">Seviyemdekiler</h2><span class="faz">FAZ 2</span></div>
        <div class="small muted">Elo ±75 · doğum yılı ±1 · son 365 gün aktif · ${M.intTR(P.total)} oyuncu</div>
        ${P.peers.slice(0, 3).map(p => `<a class="prow" href="#/player/${p.id}" style="color:inherit;text-decoration:none"><span><b>${esc(M.titleTR(p.name))}</b> <span class="muted">${p.by}</span></span><span class="num" style="font-weight:600">${M.intTR(p.adj)}</span></a>`).join('')}
        <a href="#/seviye/${id}" style="font-size:13px;font-weight:600">İlk 50 →</a>`;
    });
  }
  home.per = '3';
  // one-line observed summary of a match list (facts only: opponent Elo gap at match start)
  function digestStory(G) {
    if (!G.length) return '';
    const st = {};
    G.forEach(g => { const k = M.stageTR(g.stage) || 'Maç'; (st[k] = st[k] || []).push(g); });
    const parts = Object.entries(st).map(([k, L]) => {
      const up = L.filter(g => g.upset), w = L.filter(g => g.won).length;
      const gaps = up.map(g => Math.round(g.orb - g.myrb));
      const loss = L.filter(g => !g.won && g.orb != null).sort((a, b) => b.orb - a.orb)[0];
      let t = `${k}: ${w}G ${L.length - w}M`;
      if (up.length) t += `, maç başında kendinden ${Math.min(...gaps) === Math.max(...gaps) ? Math.max(...gaps) : Math.min(...gaps) + '–' + Math.max(...gaps)} puan güçlü ${up.length} rakibi yendi`;
      if (loss && !up.length && L.length - w === 1) t += `, ${M.intTR(loss.orb)} Elo'lu rakibe kaybetti`;
      return t;
    });
    return parts.slice(0, 3).join('; ') + '.';
  }
  function gelisimCard(P, months, rd, id) {
    const c = K.confOf(P.n, rd);
    const b = P.bands;
    const note = P.delta == null ? 'Bu dönemde maç yok.' :
      `Yaş artışı ${months} ayda ~${M.drift(months)} Elo getirir; ${M.sgn(P.delta)} ${P.delta > M.drift(months) * 1.5 ? 'bunun belirgin şekilde üstünde. ' + (P.n < 30 ? 'Gelişim olabilir; örneklem orta büyüklükte.' : 'Rekabet seviyesi yükselmiş olabilir.') : P.delta >= M.drift(months) * .5 ? 'yaş artışına yakın.' : 'yaş artışının altında; rakip seviyesi ve maç sayısıyla birlikte okuyun.'}`;
    return `<div class="hd" style="align-items:center"><h2 class="h2" style="font-size:18px">Gelişim</h2><span class="conf ${c.key}">${c.label} · n=${P.n}</span></div>
      ${K.seg([['3', '3 ay'], ['6', '6 ay'], ['12', '12 ay']], String(months), 'KXS.setPer', 'full')}
      <div style="display:flex;align-items:baseline;gap:10px"><span class="kpi ${K.deltaCls(P.delta)}" style="font-size:40px">${M.sgn(P.delta)}</span><span class="small t2" style="font-size:13px">Elo · ${P.n} maç · ${P.w}G ${P.l}M</span></div>
      <div class="inset" style="display:flex;justify-content:space-between;font-size:14px;padding:12px"><span class="t2">Beklenen vs gerçek</span><b class="num">${P.n >= 5 ? M.sgn(P.xa, 1) + ' galibiyet' : 'Yetersiz veri'}</b></div>
      <div class="lbl" style="font-size:12px">RAKİP SEVİYESİNE GÖRE (maç başındaki Elo, ±80)</div>
      ${K.bandRow('Kendinden güçlü', b.g[0], b.g[1])}${K.bandRow('Denk', b.d[0], b.d[1])}${K.bandRow('Zayıf', b.z[0], b.z[1])}
      <div style="border-top:1px solid var(--hair);padding-top:12px">${K.yorum(note)}</div>
      <a href="#/player/${id}/performans" style="font-size:14px;font-weight:600;min-height:44px;display:flex;align-items:center">Ayrıntılı performans ve gelişim →</a>`;
  }
  async function setPer(k) {
    home.per = k;
    const id = window.KXcur || K.store.mine; const d = await K.player(id);
    const el = document.getElementById('kxGelM');
    if (el) el.innerHTML = gelisimCard(M.windowStats(d.G, +k, d.today, d.adj), +k, d.r.rating_rd, id);
  }
  function toggleDigest() {
    home.digest = home.digest === false;
    const el = document.getElementById('kxDig'), b = document.getElementById('kxDigBtn');
    if (el) el.hidden = home.digest === false; if (b) b.textContent = home.digest === false ? 'Göster' : 'Gizle';
  }
  // F-301 is gated on a verified upcoming-tournament source: today's real state is empty
  function nextTournament(lastT, mobile) {
    return `<section class="card dash" style="${mobile ? 'padding:16px;gap:8px' : 'padding:24px;gap:10px'}">
      <div class="hd" style="align-items:center"><h2 class="h2" ${mobile ? 'style="font-size:18px"' : ''}>Sıradaki turnuva</h2><span class="faz">FAZ 3</span></div>
      <p style="margin:0;font-size:14px;line-height:1.5;color:var(--text2)">${mobile ? 'Veritabanında şu an açık turnuva yok; güncel kaynak doğrulanınca burada görünür.' : 'Veritabanında şu an açık turnuva yok (güncel kayıtların hepsi iptal). Kaynak doğrulanınca uygun turnuvalar burada listelenecek.'}</p>
      ${lastT ? `<a href="#/tournament/${lastT}" style="font-size:${mobile ? 14 : 13}px;font-weight:600;${mobile ? 'min-height:44px;display:flex;align-items:center' : ''}">${mobile ? 'Son turnuvanın analizini aç →' : 'Son turnuvanın analizi →'}</a>` : ''}
    </section>`;
  }

  // ---------- İlk ziyaret (empty dashboard: live search → follow) ----------
  async function ilk() {
    const s = seq;
    set(`
<section style="background:var(--rail);color:#F4F5F0;border-radius:20px;padding:32px;display:flex;flex-wrap:wrap;gap:24px;align-items:flex-start" class="ilk-hero">
  <div style="flex:1 1 320px;display:flex;flex-direction:column;gap:12px;min-width:0">
    <h1 class="h1" style="color:#F4F5F0;font-size:36px">Oyuncunuzu bulun ve takip edin</h1>
    <p style="margin:0;font-size:15px;line-height:1.55;color:#D5DCE5">Her turnuva haftasından sonra çocuğunuzun nerede olduğunu, neyin değiştiğini ve sıradaki seçenekleri tek ekranda görün. Elo bilmeniz gerekmez.</p>
    <span style="font-size:12px;color:#9AA7B8">Hesap gerekmez · liste yalnızca bu cihazda saklanır</span>
  </div>
  <div style="flex:1 1 320px;display:flex;flex-direction:column;gap:8px;min-width:0">
    <label class="sr-only" for="kxIlkQ">Oyuncu ara</label>
    <div style="position:relative"><span style="position:absolute;left:14px;top:15px;color:var(--muted)">${K.icon('search', 18)}</span>
      <input id="kxIlkQ" class="input" style="height:52px;padding-left:44px;font-size:16px;border:0" placeholder="Oyuncu ara" autocomplete="off" oninput="KXS.ilkSearch(this.value)"></div>
    <div id="kxIlkR" style="display:flex;flex-direction:column;gap:8px"></div>
  </div>
</section>
<section style="display:flex;flex-direction:column;gap:12px" id="kxWeek">
  <div class="hd"><h2 class="h2">Bu hafta Türkiye'de genç tenis</h2><span class="small muted" id="kxWeekLbl">İ-KORT verisi</span></div>
  ${K.skelTiles(3)}
</section>
<p class="small muted" style="margin:0">Bir oyuncu seçtiğinizde bu sayfa onun kişisel özetine dönüşür; genel bakış aşağıda kalır. Ekranda yalnızca doğum yılı gösterilir. Takip listeniz sunucuya gönderilmez.</p>`);
    setTimeout(() => { const i = document.getElementById('kxIlkQ'); if (i && matchMedia('(min-width:600px)').matches) i.focus(); }, 50);
    weekStats().then(w => {
      const el = document.getElementById('kxWeek'); if (!el || !live(s)) return;
      if (!w) { el.innerHTML = `<div class="hd"><h2 class="h2">Bu hafta Türkiye'de genç tenis</h2></div>${K.errBox('Haftalık özet alınamadı.', 'route()')}`; return; }
      el.innerHTML = `<div class="hd"><h2 class="h2">Bu hafta Türkiye'de genç tenis</h2><span class="small muted">İ-KORT verisi · ${w.range}</span></div>
        <div class="grid-auto">
          ${K.tile({ label: 'TAMAMLANAN TURNUVA', value: M.intTR(w.tours), meaning: esc(w.range + (w.note ? ' · ' + w.note : '')) })}
          ${K.tile({ label: 'İŞLENEN MAÇ', value: M.intTR(w.matches), meaning: "Elo'lar bu maçlarla güncellendi" })}
          ${K.tile({ label: 'SÜRPRİZ GALİBİYET', value: M.intTR(w.upsets), meaning: 'Maç başında ≥ 50 puan güçlü rakibe karşı' })}
        </div>`;
    });
  }
  let ilkT = null;
  function ilkSearch(v) {
    clearTimeout(ilkT);
    const box = document.getElementById('kxIlkR'); if (!box) return;
    v = v.trim();
    if (v.length < 2) { box.innerHTML = ''; return; }
    ilkT = setTimeout(async () => {
      const r = await api('/search?q=' + encodeURIComponent(v)).catch(() => null);
      const P = r && r.players ? r.players.slice(0, 6) : [];
      box.innerHTML = (P.length ? `<div class="small" style="color:#9AA7B8">${P.length} sonuç</div>` : '<div class="small" style="color:#9AA7B8">Sonuç yok</div>') + P.map(p => searchCard(p)).join('');
    }, 200);
  }
  function searchCard(p) {
    const name = M.titleTR(p.name), club = K.clubName(p.club_name || '');
    const fol = K.store.isFollowed(p.player_id);
    const info = JSON.stringify({ id: p.player_id, name, by: p.birth_year, club }).replace(/"/g, '&quot;');
    return `<div style="background:var(--surface);color:var(--text);border-radius:12px;padding:12px 14px;display:flex;align-items:center;gap:12px;flex-wrap:wrap">
      <a href="#/player/${p.player_id}" style="flex:1 1 160px;min-width:0;color:inherit;text-decoration:none"><div style="font-weight:600">${esc(name)}</div>
        <div class="small muted num">${[p.birth_year, club, p.rating ? 'Elo ' + M.intTR(p.adj_rating || p.rating) : ''].filter(Boolean).map(esc).join(' · ')}</div></a>
      ${fol ? '<span class="small muted">Takipte</span>' : `<button class="btn-acc sm" onclick="KXS.followAs(${info},'mine')">Benim oyuncum</button><button class="btn2 sm" onclick="KXS.followAs(${info},'other')">Takip et</button>`}
    </div>`;
  }
  function followAs(f, role) {
    K.store.follow(Object.assign({}, f, { role: role === 'mine' && !K.store.mine ? 'mine' : role }));
    if (role === 'mine') K.store.setMine(f.id);
    if (!location.hash.replace(/^#\/?/, '')) route(); else K.rerender();
  }
  // "Bu hafta": tournaments with matches in the last Mon–Sun week before the data day
  async function weekStats() {
    const today = K.today(), dow = (M.dayToDate(today).getUTCDay() + 6) % 7;   // Mon=0
    const end = today - dow - 1, start = end - 6;                                 // previous Mon..Sun
    const T = (await tourList()).filter(t => { const d = M.dayOf(t.start_date); return d != null && d >= start - 14 && d <= end && t.match_count > 0; });
    const R = await Promise.all(T.map(t => api('/tournament/' + t.tournament_id).catch(() => null)));
    let tours = 0, matches = 0, upsets = 0; const names = [];
    R.forEach((r, i) => {
      if (!r || !r.matches) return;
      let any = 0, last = 0;
      for (const m of r.matches) {
        const d = M.dayOf(m.date); if (d == null) continue; last = Math.max(last, d);
        if (d >= start && d <= end && m.resultType === 'completed') { any++; if (m.winnerRating != null && m.loserRating != null && m.loserRating - m.winnerRating >= 50) upsets++; }
      }
      matches += any;
      if (any && last <= end) { tours++; names.push(T[i].name); }
    });
    const note = names.some(n => /Milli Takım/i.test(n)) ? (names.find(n => /Milli Takım/i.test(n)).match(/\d+ Yaş/) || [''])[0].toLowerCase() + ' MTB dahil' : '';
    return { tours, matches, upsets, range: rangeTxt([start, end]), note };
  }

  // ---------- Takip (F-102) · Takım (F-401) ----------
  const ROLE = { mine: 'Benim', team: 'Takım arkadaşı', other: 'Takipte' };
  const roleTag = (r, short) => r === 'mine' ? '<span class="tag lime">Benim</span>' : r === 'team' ? `<span class="tag out">${short ? 'Takım' : 'Takım arkadaşı'}</span>` : '<span class="tag out" style="border-color:var(--ctl);color:var(--muted)">Takipte</span>';
  const tk = { filter: 'all', sel: [] };
  async function loadFollows() {
    const F = K.store.follows;
    const R = await Promise.all(F.map(f => K.player(f.id).then(d => ({ f, d })).catch(() => ({ f, d: null }))));
    return R.map(({ f, d }) => {
      if (!d) return { f, err: true };
      const w3 = M.windowStats(d.G, 3, d.today, d.adj), fm = M.form(d.G, 10), kl = klasmanOf(d);
      const last = d.G.length ? d.G[d.G.length - 1] : null;
      return { f, d, w3, fm, kl, last };
    });
  }
  // matches between two loaded players and their common opponents, from their own histories
  function pairInfo(a, b) {
    const ab = a.d.G.filter(g => +g.opp === +b.f.id);
    const oa = new Set(a.d.G.map(g => +g.opp)), ob = new Set(b.d.G.map(g => +g.opp));
    let common = 0; oa.forEach(o => { if (ob.has(o) && o !== +a.f.id && o !== +b.f.id) common++; });
    const w = ab.filter(g => g.won).length;
    return { w, l: ab.length - w, n: ab.length, common };
  }
  const first = n => String(n || '').split(' ')[0];
  async function takip(q) {
    if (q && q.takim) return takim();
    const s = ++seq;
    if (q && q.ekle) setTimeout(addSheet, 0);
    const F = K.store.follows;
    if (!F.length) {
      set(header('', 'Takip', 'Liste yalnızca bu cihazda saklanır') + K.empty('Henüz kimseyi takip etmiyorsunuz', 'Oyuncu arayıp “Benim oyuncum” ya da “Takip et” ile ekleyin. Hesap gerekmez; liste sunucuya gönderilmez.', '<button class="btn-acc" onclick="KXS.addSheet()">+ Oyuncu ekle</button>'));
      return;
    }
    set(header('', 'Takip', `${F.length} oyuncu · liste yalnızca bu cihazda saklanır`, '<button class="btn-acc" onclick="KXS.addSheet()">+ Oyuncu ekle</button>') + K.skelCard(6));
    const L = await loadFollows();
    if (!live(s)) return;
    tk.L = L; tk.sel = tk.sel.filter(id => K.store.isFollowed(id));
    drawTakip();
  }
  // klasman of players with no list in our data: ask their İ-KORT profile (cached a day)
  function fillIk() {
    document.querySelectorAll('[data-kxik]').forEach(el => {
      K.ikortKlasman(+el.dataset.kxik).then(k => {
        el.removeAttribute('data-kxik');
        el.innerHTML = k && k.puan != null ? M.intTR(k.puan) : '—';
      });
    });
  }
  function drawTakip() { drawTakip0(); fillIk(); }
  function drawTakip0() {
    const L = tk.L || [], ok = L.filter(x => !x.err);
    const team = L.filter(x => x.f.role !== 'other').length;
    const rows = L.filter(x => tk.filter === 'all' || x.f.role !== 'other').sort((a, b) => (b.d ? b.d.adj : -1) - (a.d ? a.d.adj : -1));
    const clubs = [...new Set(ok.map(x => x.d.club))], bys = [...new Set(ok.map(x => x.d.by))];
    const sub = [`${L.length} oyuncu`, clubs.length === 1 ? esc(clubs[0]) : '', 'liste yalnızca bu cihazda saklanır'].filter(Boolean).join(' · ');
    const selN = tk.sel.length;
    const cell = x => {
      if (x.err) return `<tr><td colspan="9">${esc(x.f.name)} · ${K.errBox('Veri alınamadı.', 'route()')}</td></tr>`;
      const { f, d, w3, kl, last } = x, on = tk.sel.includes(+f.id);
      return `<tr ${f.role === 'mine' ? 'class="hl"' : ''}>
        <td class="c"><input type="checkbox" aria-label="${esc(f.name)} karşılaştırmaya ekle" ${on ? 'checked' : ''} ${!on && selN >= 2 ? 'disabled' : ''} onchange="KXS.tkSel(${f.id})" style="width:18px;height:18px;accent-color:#0E1A2B"></td>
        <td><a href="#/player/${f.id}" style="color:inherit;text-decoration:none"><b>${esc(d.name)}</b></a><div class="small muted">${esc(d.club.length > 22 ? d.club.slice(0, 21) + '…' : d.club)} · ${d.by || ''}</div></td>
        <td>${roleTag(f.role, true)}</td>
        <td class="r num"><b>${M.intTR(d.adj)}</b></td>
        <td class="num ${K.deltaCls(w3.delta)}" style="font-weight:600">${w3.delta == null ? '—' : (w3.delta >= 0 ? '▲ ' : '▼ ') + M.intTR(Math.abs(w3.delta))} <span class="muted" style="font-weight:400">· ${w3.n} maç</span></td>
        <td class="r num">${M.pctTR(d.r.adj_pct)}</td>
        <td class="r num">${kl ? M.intTR(kl.puan) : `<span data-kxik="${f.id}">…</span>`}</td>
        <td class="r num">${last ? M.dshort(last.date) : '—'}</td>
        <td class="r"><button class="icbtn" aria-label="${esc(f.name)} seçenekleri" onclick="KXS.tkMenu(${f.id})">${K.icon('more', 18)}</button></td></tr>`;
    };
    const card = x => {
      if (x.err) return `<div class="card">${esc(x.f.name)} ${K.errBox('Veri alınamadı.', 'route()')}</div>`;
      const { f, d, w3, kl, last } = x, on = tk.sel.includes(+f.id);
      return `<section class="card" style="gap:12px;${on ? 'border:2px solid var(--text)' : ''}">
        <div style="display:flex;gap:12px;align-items:center">${K.av(d.name, f.role === 'mine', 'lg')}
          <a href="#/player/${f.id}" style="flex:1;min-width:0;color:inherit;text-decoration:none"><div style="font-weight:700;font-size:17px">${esc(d.name)} ${roleTag(f.role)}</div><div class="small muted">${esc(d.club.split(' ')[0])} · ${d.by || ''}</div></a>
          <div style="text-align:right"><div class="kpi" style="font-size:22px">${M.intTR(d.adj)}</div><div class="small ${K.deltaCls(w3.delta)}" style="font-weight:600">${w3.delta == null ? '—' : (w3.delta >= 0 ? '▲ ' : '▼ ') + M.intTR(Math.abs(w3.delta)) + ' · 3 ay'}</div></div></div>
        <div style="display:flex;align-items:center;gap:10px;border-top:1px solid var(--hair);padding-top:12px">
          <span class="small t2" style="flex:1">Yaşına göre ${M.pctTR(d.r.adj_pct)} · klasman ${kl ? M.intTR(kl.puan) : `<span data-kxik="${f.id}">…</span>`} · son maç ${last ? M.dshort(last.date) : '—'}</span>
          <button class="icbtn" aria-label="Seçenekler" onclick="KXS.tkMenu(${f.id})">${K.icon('more', 18)}</button>
          <button class="${on ? 'btn' : 'btn2'} sm" aria-pressed="${on}" ${!on && selN >= 2 ? 'disabled' : ''} onclick="KXS.tkSel(${f.id})">${on ? '✓ Seçildi' : 'Karşılaştır'}</button></div></section>`;
    };
    const S = tk.sel.map(id => L.find(x => +x.f.id === +id)).filter(x => x && !x.err);
    let cmp;
    if (S.length === 2) {
      const p = pairInfo(S[0], S[1]);
      cmp = `<section class="card dark" style="gap:10px"><span class="lbl" style="color:#9AA7B8">KARŞILAŞTIRMA · 2 / 2</span>
        <b style="font-size:15px">${esc(first(S[0].d.name))} ↔ ${esc(first(S[1].d.name))}</b>
        <span class="small" style="color:#D5DCE5">Aralarındaki maçlar: ${p.n ? `${p.w}–${p.l}` : 'yok'} · ortak rakip ${p.common}</span>
        <a class="btn-acc" href="#/compare?a=${S[0].f.id}&b=${S[1].f.id}">Karşılaştır</a></section>`;
    } else cmp = `<section class="card dash" style="gap:6px"><span class="lbl">KARŞILAŞTIRMA · ${S.length} / 2</span><span class="small t2">İki oyuncu seçin; aralarındaki maçlar ve ortak rakipler burada görünür.</span></section>`;
    set(`${header('', 'Takip', sub, `<button class="btn-acc d-only" onclick="KXS.addSheet()">+ Oyuncu ekle</button><button class="fab m-only" aria-label="Oyuncu ekle" onclick="KXS.addSheet()">${K.icon('plus', 26, 2.4)}</button>`)}
      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
        <div class="chips">${[['all', `Tümü ${L.length}`], ['team', `Takım arkadaşları ${team}`]].map(([k, l]) => `<button class="chipb" aria-pressed="${tk.filter === k}" onclick="KXS.tkFilter('${k}')">${l}</button>`).join('')}</div>
        <span class="small muted d-only">Sırala: Elo ↓ · değişim: son 3 ay</span></div>
      <div class="cols"><div class="c-main">
        <div class="tbl-wrap w-only"><table class="t"><thead><tr><th class="c">Seç</th><th>Oyuncu</th><th>Rol</th><th class="r">Elo</th><th>3 ay</th><th class="r">Yaşına göre</th><th class="r">Klasman</th><th class="r">Son maç</th><th><span class="sr-only">Seçenekler</span></th></tr></thead>
          <tbody>${rows.map(cell).join('')}</tbody></table></div>
        <div class="n-only" style="flex-direction:column;gap:12px">${rows.map(card).join('')}</div>
        ${bys.length === 1 && ok.length > 1 ? `<p class="small muted" style="margin:0">${ok.length === 2 ? 'İkisi' : 'Hepsi'} de ${bys[0]} doğumlu ve aynı yaş havuzunda: yaşına göre seviye doğrudan karşılaştırılabilir.</p>` : ok.length > 1 ? '<p class="small muted" style="margin:0">Doğum yılları farklı: yaşına göre seviye her oyuncunun kendi yaş havuzunda hesaplanır.</p>' : ''}
      </div>
      <div class="c-side" style="flex-basis:290px"><div class="d-only" style="display:flex;flex-direction:column;gap:16px">${cmp}</div>
        <section class="card" style="gap:10px"><h2 class="h2">Başka cihaza taşı</h2><span class="small t2">Hesap gerekmez, sunucuya gönderilmez. Kodla başka cihaza aktarın.</span>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px"><button class="btn2 sm" onclick="KXS.copyCode()">Kodu kopyala</button><button class="btn2 sm" onclick="KXS.codeSheet()">Kod gir</button></div></section>
        <section class="card dash" style="gap:8px"><div class="hd" style="align-items:center"><h2 class="h2">Antrenör görünümü</h2><span class="faz">FAZ 4</span></div>
          <span class="small t2">Aynı liste en fazla 30 oyuncuyla takım tablosuna dönüşür.</span><a href="#/takip?takim=1" style="font-size:13px;font-weight:600">Takım görünümü →</a></section>
      </div></div>
      ${selN ? `<div class="cmpbar m-only" style="display:flex"><span class="msg">${S.map(x => esc(first(x.d.name))).join(' ↔ ')} seçildi${selN < 2 ? ' · 1 oyuncu daha seçin' : ''}</span>${selN === 2 ? `<a class="btn-acc sm" href="#/compare?a=${S[0].f.id}&b=${S[1].f.id}">Karşılaştır</a>` : '<button class="btn-acc sm" disabled>Karşılaştır</button>'}</div>` : ''}`);
  }
  function tkSel(id) { id = +id; const i = tk.sel.indexOf(id); if (i >= 0) tk.sel.splice(i, 1); else if (tk.sel.length < 2) tk.sel.push(id); drawTakip(); }
  function tkFilter(k) { tk.filter = k; drawTakip(); }
  function tkMenu(id) {
    const f = K.store.get(id); if (!f) return;
    const opt = (l, fn, cls = 'btn2') => `<button class="${cls}" style="width:100%;justify-content:flex-start" onclick="${fn};KX.closeSheet()">${l}</button>`;
    K.sheet(`<div class="hd" style="padding:0 4px 8px"><h2 class="h2">${esc(f.name)}</h2><span class="small muted">${ROLE[f.role] || ''}</span></div>
      <div style="display:flex;flex-direction:column;gap:8px">
      ${f.role !== 'mine' ? opt('Benim oyuncum yap', `KX.store.setMine(${id});KXS.redraw()`) : ''}
      ${f.role !== 'team' ? opt('Takım arkadaşı olarak işaretle', `KX.store.setRole(${id},'team');KXS.redraw()`) : ''}
      ${f.role === 'team' ? opt('Yalnızca takipte', `KX.store.setRole(${id},'other');KXS.redraw()`) : ''}
      ${opt('Oyuncumda aç', `KX.pick(${id})`)}
      ${opt('Takipten çıkar', `KX.store.unfollow(${id})`, 'btn-danger')}</div>`, { label: f.name });
  }
  function redraw() { if (/^#\/takip/.test(location.hash)) { if (/takim=1/.test(location.hash)) takim(); else drawTakip(); } }
  // move the list to another device: base64 of the follow list (no server involved)
  function code() { const F = K.store.follows.map(f => [f.id, f.name, f.by || 0, f.role === 'mine' ? 1 : f.role === 'team' ? 2 : 0]); return 'KX1.' + btoa(unescape(encodeURIComponent(JSON.stringify(F)))); }
  async function copyCode() {
    const c = code();
    try { await navigator.clipboard.writeText(c); K.toast('Kod kopyalandı. Diğer cihazda Takip › Kod gir.'); }
    catch (e) { K.sheet(`<h2 class="h2">Takip kodu</h2><p class="small t2">Kopyalayıp diğer cihazda “Kod gir”e yapıştırın.</p><textarea class="input" style="height:120px;padding:10px" readonly onclick="this.select()">${esc(c)}</textarea>`, { label: 'Takip kodu' }); }
  }
  function codeSheet() {
    K.sheet(`<h2 class="h2">Kod gir</h2><p class="small t2">Diğer cihazdaki “Kodu kopyala” ile aldığınız kodu yapıştırın. Mevcut listeye eklenir.</p>
      <textarea id="kxCode" class="input" style="height:120px;padding:10px" placeholder="KX1.…"></textarea><div id="kxCodeErr"></div>
      <button class="btn" onclick="KXS.applyCode()">Ekle</button>`, { label: 'Kod gir' });
  }
  function applyCode() {
    const v = (document.getElementById('kxCode') || {}).value || '';
    try {
      if (!/^KX1\./.test(v.trim())) throw 0;
      const F = JSON.parse(decodeURIComponent(escape(atob(v.trim().slice(4)))));
      let n = 0;
      for (const [id, name, by, r] of F) if (!K.store.isFollowed(id)) { K.store.follow({ id, name, by: by || null, role: r === 1 && !K.store.mine ? 'mine' : r === 2 ? 'team' : r === 1 ? 'team' : 'other' }, true); n++; }
      K.closeSheet(); K.toast(`${n} oyuncu eklendi`); takip({});
    } catch (e) { document.getElementById('kxCodeErr').innerHTML = K.errBox('Kod okunamadı. Tamamını kopyaladığınızdan emin olun.'); }
  }
  // add player: live search, then follow as Benim / Takım arkadaşı / Takip
  function addSheet() {
    K.sheet(`<h2 class="h2">Oyuncu ekle</h2>
      <div style="position:relative"><span style="position:absolute;left:14px;top:13px;color:var(--muted)">${K.icon('search', 18)}</span>
        <input class="input" style="padding-left:42px" placeholder="Oyuncu ara (en az 2 harf)" autocomplete="off" oninput="KXS.addSearch(this.value)" aria-label="Oyuncu ara"></div>
      <div id="kxAddR" style="display:flex;flex-direction:column;gap:8px;max-height:55vh;overflow:auto"></div>`, { label: 'Oyuncu ekle' });
  }
  let addT = null;
  function addSearch(v) {
    clearTimeout(addT); const box = document.getElementById('kxAddR'); if (!box) return; v = v.trim();
    if (v.length < 2) { box.innerHTML = ''; return; }
    box.innerHTML = '<div class="loadline">Aranıyor…</div>';
    addT = setTimeout(async () => {
      const r = await api('/search?q=' + encodeURIComponent(v)).catch(() => null);
      if (!r) { box.innerHTML = K.errBox('Arama yapılamadı.'); return; }
      const P = (r.players || []).slice(0, 8);
      box.innerHTML = P.length ? P.map(p => {
        const name = M.titleTR(p.name), club = K.clubName(p.club_name || ''), fol = K.store.isFollowed(p.player_id);
        const info = JSON.stringify({ id: p.player_id, name, by: p.birth_year, club }).replace(/"/g, '&quot;');
        return `<div class="pick" style="flex-wrap:wrap;cursor:default"><span style="flex:1 1 160px;min-width:0"><b>${esc(name)}</b><span class="small muted num" style="display:block">${[p.birth_year, club, p.rating ? 'Elo ' + M.intTR(p.adj_rating || p.rating) : ''].filter(Boolean).map(esc).join(' · ')}</span></span>
          ${fol ? '<span class="small muted">Takipte</span>' : `${K.store.mine ? '' : `<button class="btn-acc sm" onclick="KXS.addAs(${info},'mine')">Benim</button>`}<button class="btn2 sm" onclick="KXS.addAs(${info},'team')">Takım arkadaşı</button><button class="btn2 sm" onclick="KXS.addAs(${info},'other')">Takip et</button>`}</div>`;
      }).join('') : K.empty('Sonuç yok', 'Adı farklı yazmayı deneyin (Türkçe karakterler gerekmez).');
    }, 200);
  }
  function addAs(f, role) {
    K.store.follow(Object.assign({}, f, { role }));
    if (role === 'mine') K.store.setMine(f.id);
    K.closeSheet(); if (/^#\/takip/.test(location.hash)) takip({}); else K.rerender();
  }
  async function takim() {
    const s = ++seq;
    const T = K.store.follows.filter(f => f.role !== 'other');
    const head = (sub) => header('ANTRENÖR GÖRÜNÜMÜ <span class="faz" style="margin-left:6px">FAZ 4 · COULD</span>', 'Takım', sub, '<a class="btn" href="#/rapor/takim">Takım raporu</a><a class="btn2" href="#/tournaments">Turnuvalar</a>');
    if (T.length < 2) { set(head('Takım arkadaşı olarak işaretlenmiş oyuncular') + K.empty('Takım için en az 2 oyuncu gerekli', 'Takip listesinde oyuncuları “Takım arkadaşı” olarak işaretleyin (⋯ menüsü).', '<a class="btn2" href="#/takip">Takip listesine dön</a>')); return; }
    set(head(`${T.length} oyuncu`) + K.skelTiles(4) + K.skelCard(6));
    if (!tk.L || tk.L.length !== K.store.follows.length) tk.L = await loadFollows();
    if (!live(s)) return;
    const L = tk.L.filter(x => !x.err && x.f.role !== 'other').sort((a, b) => b.d.adj - a.d.adj);
    const clubs = [...new Set(L.map(x => x.d.club))], bys = [...new Set(L.map(x => x.d.by))].sort();
    const title = 'Takım' + (clubs.length === 1 ? ' · ' + esc(clubs[0]) : '') + (bys.length === 1 ? ' · ' + bys[0] : '');
    // alert rule (observed change only): ≥5 matches in 3 months and Elo change below +10
    const alerts = L.filter(x => x.w3.n >= 5 && x.w3.delta != null && x.w3.delta < 10);
    const above = L.filter(x => x.w3.delta != null && x.w3.delta > M.drift(3));
    const pcts = L.map(x => x.d.r.adj_pct).filter(v => v != null).sort((a, b) => a - b);
    const med = pcts.length ? (pcts.length % 2 ? pcts[pcts.length >> 1] : (pcts[pcts.length / 2 - 1] + pcts[pcts.length / 2]) / 2) : null;
    const pairs = [];
    for (let i = 0; i < L.length; i++) for (let j = i + 1; j < L.length; j++) { const p = pairInfo(L[i], L[j]); if (p.n) pairs.push(`${esc(first(L[i].d.name))} – ${esc(first(L[j].d.name))} ${p.w}–${p.l}`); }
    const lo = Math.min(...L.map(x => x.d.adj)), hi = Math.max(...L.map(x => x.d.adj)), span = Math.max(1, hi - lo);
    const dots = L.map(x => { const left = 6 + 88 * (x.d.adj - lo) / span; return `<span title="${esc(x.d.name)} · ${M.intTR(x.d.adj)}" style="position:absolute;left:${left}%;top:14px;transform:translateX(-50%);display:flex;flex-direction:column;align-items:center;gap:6px"><i style="width:12px;height:12px;border-radius:50%;background:${x.f.role === 'mine' ? 'var(--lime)' : 'var(--text)'};border:2px solid var(--surface);box-shadow:0 0 0 1px var(--text)"></i><span style="font-size:11px;color:var(--muted);white-space:nowrap">${esc(first(x.d.name))}</span></span>`; }).join('');
    set(`${head(`${L.length} takım oyuncusu (en fazla 30) · liste bu cihazda`).replace('<h1 class="h1">Takım</h1>', `<h1 class="h1">${title}</h1>`)}
      <section class="grid-auto">
        ${K.tile({ label: 'DİKKAT', dark: true, value: alerts.length ? `${alerts.length} uyarı` : 'Uyarı yok', meaning: alerts.length ? alerts.map(x => `${esc(first(x.d.name))}: 3 ayda Elo durağan`).join('<br>') : 'Ölçülebilir olumsuz değişim yok.' })}
        ${K.tile({ label: 'YAŞ BEKLENTİSİNİ AŞAN', value: `${above.length} / ${L.length}`, meaning: `son 3 ayda &gt; +${M.drift(3)} Elo` })}
        ${K.tile({ label: 'YAKLAŞAN GİRİŞ', value: '—', none: true, meaning: 'açık turnuva verisi yok (Faz 3)' })}
        ${K.tile({ label: 'MEDYAN YAŞINA GÖRE', value: M.pctTR(med), meaning: `${pcts.length} oyuncu${bys.length === 1 ? ' · aynı yaş havuzu' : ''}` })}
      </section>
      <div class="tbl-wrap"><table class="t"><thead><tr><th>Oyuncu</th><th class="r">Doğum</th><th class="r">Elo</th><th class="r">3 ay Δ</th><th class="r">Yaşına göre</th><th>Form 10</th><th>Son turnuva</th><th class="r">Klasman</th></tr></thead><tbody>
        ${L.map(x => { const al = alerts.includes(x); return `<tr ${x.f.role === 'mine' ? 'class="hl"' : ''}><td><a href="#/player/${x.f.id}"><b>${esc(x.d.name)}</b></a>${al ? ' <span class="tag" style="background:var(--warn-soft);color:var(--warn-txt)">Elo durağan</span>' : ''}</td>
          <td class="r num">${x.d.by || ''}</td><td class="r num"><b>${M.intTR(x.d.adj)}</b></td><td class="r num ${K.deltaCls(x.w3.delta)}">${M.sgn(x.w3.delta)}</td><td class="r num">${M.pctTR(x.d.r.adj_pct)}</td>
          <td class="num">${x.fm.w}G ${x.fm.l}M</td><td class="small">${x.last ? esc(K.tShort(x.last) + ' · ' + M.stageTR(x.last.stage)) : '—'}</td><td class="r num">${x.kl ? M.intTR(x.kl.puan) : '—'}</td></tr>`; }).join('')}
      </tbody></table></div>
      <div class="cols"><div class="c-main"><section class="card p24" style="gap:12px"><h2 class="h2">Takımın Elo dağılımı</h2>
        <div style="position:relative;height:64px"><span style="position:absolute;left:4%;right:4%;top:19px;height:2px;background:var(--grid)"></span>${dots}</div>
        <div class="small muted num" style="display:flex;justify-content:space-between"><span>${M.intTR(lo)}</span><span>${M.intTR(hi)}</span></div>
        <p class="small t2" style="margin:0">${pairs.length ? `Aralarındaki resmi eşleşmeler: ${pairs.join(' · ')}.` : 'Takım oyuncuları arasında resmi maç yok.'}</p></section></div>
      <div class="c-side"><section class="card p24" style="gap:10px"><h2 class="h2">Uyarılar</h2>
        ${alerts.length ? alerts.map(x => `<p style="margin:0;font-size:14px"><b>${esc(x.d.name)}</b> · 3 ayda ${M.sgn(x.w3.delta)} Elo, son 10'da ${x.fm.w}G ${x.fm.l}M (${K.confOf(x.w3.n, x.d.r.rating_rd).label.toLocaleLowerCase('tr')})</p>`).join('') : '<p class="small muted" style="margin:0">Şu an uyarı yok.</p>'}
        <p class="small muted" style="margin:0">Uyarılar yalnızca ölçülebilir değişime dayanır (3 ayda ≥5 maç ve Elo değişimi +10'un altında); neden yorumu içermez.</p></section></div></div>`);
  }

  // ---------- Profil (+ F-104 status strip) ----------
  // klasman list value at a day (week n of year ≈ Jan 1 + 7(n−1) days)
  const kwDay = (y, w) => Math.round(Date.UTC(y, 0, 1) / 864e5) + 7 * (w - 1);
  function klasmanSeries(d, series) {
    const kl = klasmanOf(d); if (!kl) return null;
    const rows = (d.p.klasmanHistory || []).filter(r => r.type === kl.type).map(r => ({ d: kwDay(r.year, r.week), v: r.puan }));
    if (!rows.length) return null;
    const at = day => { let v = null; for (const r of rows) if (r.d <= day) v = r.v; return v; };
    return { kl, pts: series.map(p => ({ v: at(p.day) })), at };
  }
  function statusTiles(d, W3, fm, kl, mobile) {
    const rd = d.r.rating_rd, active = d.G.length && d.today - d.G[d.G.length - 1].d <= 180;
    const pct = d.r.adj_pct, peak = Math.max(d.r.peak_rating || 0, d.adj || 0);
    const pc = K.confOf(d.r.matches, rd, active);
    if (mobile) return `<div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
      <div class="tile dark" style="padding:14px;gap:4px"><span class="lbl" style="color:#9AA7B8">YAŞINA GÖRE</span><span class="kpi" style="font-size:30px;color:#F4F5F0">${M.pctTR(pct)}</span><span class="small" style="color:var(--lime);font-weight:600">${pc.label} · ${M.intTR(d.r.adj_n)} yaşıt</span></div>
      <div class="tile" style="padding:14px;gap:4px"><span class="lbl">ELO</span><span class="kpi" style="font-size:30px">${M.intTR(d.adj)}</span><span class="small ${K.deltaCls(W3.delta)}" style="font-weight:600">${W3.delta == null ? '—' : (W3.delta >= 0 ? '▲ ' : '▼ ') + M.intTR(Math.abs(W3.delta)) + ' · 3 ay'}</span></div>
      <div class="tile" style="padding:14px;gap:4px"><span class="lbl">${kl && kl.tag ? 'KLASMAN · ' + kl.tag : 'KLASMAN'}</span><span class="kpi" style="font-size:30px">${kl ? M.intTR(kl.puan) + ' puan' : '<span class="kxKv">—</span>'}</span><span class="small muted kxKrM">${kl ? '# … · ' + (kl.genel ? 'İ-KORT' : 'hesaplanan') : '<span class="kxKm">İ-KORT…</span>'}</span></div>
      <div class="tile" style="padding:14px;gap:4px"><span class="lbl">FORM · SON 10</span><span class="kpi" style="font-size:30px">${fm.w}G ${fm.l}M</span><span class="small ${fm.xa >= 0 ? 'pos' : 'neg'}" style="font-weight:600">${M.sgn(fm.xa, 1)} beklenen</span></div></div>`;
    const arrow = v => v == null ? '' : `<span style="font-size:18px" class="${v >= 0 ? 'pos' : 'neg'}">${v >= 0 ? '▲' : '▼'} ${M.intTR(Math.abs(v))}</span>`;
    return `<section aria-label="Durum" class="grid-auto">
      ${K.tile({ label: 'YAŞINA GÖRE SEVİYE', confc: pc, dark: true, value: M.pctTR(pct), meaning: `<div class="bar lime" style="margin:0 0 10px"><i style="width:${pct || 0}%"></i></div>${pct != null ? `±6 ay içinde doğmuş ${M.intTR(d.r.adj_n)} oyuncunun ${M.pctAbl(pct)} iyi.` : 'Yaşıt karşılaştırması için yeterli veri yok.'}` })}
      ${K.tile({ label: 'ELO', confc: K.confOf(W3.n, rd, active), value: `${M.intTR(d.adj)} ${arrow(W3.delta)}`, meaning: W3.delta == null ? 'Son 3 ayda maç yok.' : `Son 3 ayda ${M.intTR(Math.abs(W3.delta))} puan ${W3.delta >= 0 ? 'arttı' : 'azaldı'} (${W3.n} maç). Kariyer zirvesi ${M.intTR(peak)}.` })}
      ${kl ? K.tile({ label: `RESMİ KLASMAN${kl.tag ? ' · ' + kl.tag : ''}`, value: M.intTR(kl.puan), unit: 'puan', meaning: `<span class="kxKr">Sıra <b class="num">…</b></span> <span class="calc">${kl.src}</span>` })
        : K.tile({ label: 'RESMİ KLASMAN', value: '<span class="kxKv">—</span>', none: true, meaning: '<span class="kxKm">İ-KORT\'tan alınıyor…</span>' })}
      ${K.tile({ label: 'FORM · SON 10 MAÇ', confc: K.confOf(fm.n, rd, active), value: `${fm.w}G ${fm.l}M`, meaning: `${K.formRow(fm.list)}<div style="margin-top:8px">Beklenenin <b>${M.decTR(Math.abs(fm.xa))}</b> galibiyet ${fm.xa >= 0 ? 'üstünde' : 'altında'}.</div>` })}
    </section>`;
  }
  // rank under the klasman tiles: computed from the 12/14 list (klasman_rank); the genel list
  // isn't complete in our data, so its rank — and the points of players with no list at all —
  // come from the player's İ-KORT profile (K.ikortKlasman, cached a day).
  function fillKlasmanRank(d, kl) {
    const put = (r, txt, small) => {
      document.querySelectorAll('.kxKr,#kxKr').forEach(a => { a.innerHTML = txt; });
      document.querySelectorAll('.kxKrM,#kxKrM').forEach(b => { b.textContent = small; });
    };
    if (kl && !kl.genel) {
      K.klasmanRank(kl.type, kl.year, kl.week, d.gender, kl.puan).then(r => put(r, r && r.rank ? `Sıra <b class="num">#${r.rank}</b> / ${M.intTR(r.total)}` : 'Sıra —', r && r.rank ? `#${r.rank} · hesaplanan` : 'sıra — · hesaplanan'));
      return;
    }
    K.ikortKlasman(d.id).then(k => {
      if (kl) { put(k, k && k.sira ? `Sıra <b class="num">#${M.intTR(k.sira)}</b>` : 'Sıra —', k && k.sira ? `#${M.intTR(k.sira)} · İ-KORT` : 'sıra — · İ-KORT'); return; }
      const has = k && k.puan != null;
      document.querySelectorAll('.kxKv').forEach(v => { v.innerHTML = has ? M.intTR(k.puan) + ' puan' : 'Liste yok'; });
      document.querySelectorAll('.kxKm').forEach(m => { m.innerHTML = has ? `İ-KORT profilinden${k.sira ? ` · sıra #${M.intTR(k.sira)}` : ''}` : 'İ-KORT\'ta klasman puanı yok.'; });
    });
  }
  // rule-based assessment: every number comes from the windows above; no technique talk
  function assessment(d, W3, W12) {
    const g12 = W12.bands.g, g3 = W3.bands.g, n12 = g12[0] + g12[1], n3 = g3[0] + g3[1];
    const r12 = n12 ? g12[0] / n12 : null, r3 = n3 ? g3[0] / n3 : null;
    const c = K.confOf(Math.min(n3 || 0, W12.n), d.r.rating_rd);
    let yor;
    if (n3 >= 5 && r12 != null && r3 - r12 >= .1) yor = `Güçlü rakiplere karşı sonuçlar son aylarda iyileşmiş olabilir; ${n3} maçlık örneklem henüz küçük.`;
    else if (n3 >= 5 && r12 != null && r12 - r3 >= .1) yor = `Güçlü rakiplere karşı sonuçlar son aylarda zayıflamış olabilir; ${n3} maçlık örneklem henüz küçük.`;
    else if (n12 >= 5) yor = 'Güçlü rakiplere karşı sonuçlarda belirgin bir değişim görünmüyor.';
    else yor = 'Kendinden güçlü rakiple yapılan maç sayısı yorum için az.';
    const top = Object.entries(W12.tiers).sort((a, b) => (b[1][0] + b[1][1]) - (a[1][0] + a[1][1]))[0];
    let one;
    if (n12 >= 5 && r12 < .35) one = 'Kendinden güçlü rakiplerle daha fazla maç alınabilecek turnuvalar (ana tabloya çıkılan seviyeler) seçilebilir.';
    else if (W12.bands.z[0] + W12.bands.z[1] > W12.n / 2) one = 'Maçların çoğu zayıf rakiplere karşı; daha güçlü sahalı turnuvalar denenebilir.';
    else one = `Rakip ortalaması ${M.intTR(W12.oppavg)}${top ? `; en çok ${esc(top[0])} turnuvalarında oynuyor` : ''}. Mevcut seviye dengeli görünüyor.`;
    const blk = (tag, cls, t) => `<div style="display:flex;flex-direction:column;gap:4px"><span class="${cls}" style="align-self:flex-start">${tag}</span><p style="margin:0;font-size:14px;line-height:1.5">${t}</p></div>`;
    return `<section class="card p24" style="gap:12px" id="kxDeg"><div class="hd"><h2 class="h2">Değerlendirme</h2><span class="calc" style="border-style:solid">kural tabanlı · sayılar veriden</span></div>
      ${blk('GÖZLENEN', 'obs', `12 ayda ${W12.n} maç, ${W12.w}G ${W12.l}M.${W12.from != null ? ` Elo ${M.intTR(W12.from)}'den ${M.intTR(W12.to)}'e.` : ''}`)}
      ${blk('İSTATİSTİKSEL BULGU', 'tag ink', `Kendinden güçlülere 12 ayda ${g12[0]}–${g12[1]} (n=${n12}); son 3 ayda ${g3[0]}–${g3[1]} (n=${n3}).`)}
      ${blk('YORUM', 'yorum', yor)}
      ${blk('ÖNERİ', 'tag out', one)}
      <p class="small muted" style="margin:0">Güven: ${c.label.replace(' güven', '').toLocaleLowerCase('tr')} · yalnızca maç sonuçlarına dayanır, teknik yorum yapmaz.</p></section>`;
  }
  function lastTournament(d) {
    if (!d.G.length) return '';
    const tid = d.G[d.G.length - 1].tid, T = d.G.filter(g => g.tid === tid), w = T.filter(g => g.won).length;
    const st = new Set(T.map(g => g.stage));
    const path = st.has('Eleme') && st.has('Ana Tablo') ? 'elemeden ana tabloya' : st.has('Final') ? 'final' : M.stageTR(T[T.length - 1].stage).toLocaleLowerCase('tr');
    const de = d.adj - T[0].rb;
    return `<section class="card dark" style="gap:8px"><span class="lbl" style="color:#9AA7B8">SON TURNUVA</span>
      <b style="font-family:var(--f-disp);font-size:17px;line-height:1.3">${esc(tTitle(T[0].tname))}${T[0].city ? ' · ' + esc(M.titleTR(T[0].city)) : ''}</b>
      <span class="small" style="color:#D5DCE5">${rangeTxt(T.map(g => g.d))} · ${esc(path)} · ${w}G ${T.length - w}M · ${M.sgn(de)} Elo</span>
      <a href="#/tournament/${tid}" style="color:var(--lime);font-size:13px;font-weight:600">Turnuva analizi →</a></section>`;
  }
  async function profil(id, q) {
    const s = ++seq; id = +id;
    const tab = (q && q.tab) || 'genel';
    set(K.skelTiles(4) + K.skelCard(6));
    let d; try { d = await K.player(id); } catch (e) { if (live(s)) set(K.errBox(e.message === 'Oyuncu bulunamadı' ? 'Oyuncu bulunamadı.' : 'Oyuncu verisi alınamadı.', 'route()')); return; }
    if (!live(s)) return;
    const W3 = M.windowStats(d.G, 3, d.today, d.adj), W12 = M.windowStats(d.G, 12, d.today, d.adj), fm = M.form(d.G, 10), kl = klasmanOf(d);
    const f = K.store.get(id), mine = +K.store.mine === id;
    const series = M.monthlySeries(d.G, d.today, d.adj), ks = klasmanSeries(d, series);
    const showK = profil.k && ks;
    const firstY = d.r.first_match_date ? d.r.first_match_date.slice(-4) : '';
    const sub = [esc(d.club), d.by, d.ag ? `${d.ag} yaş ${d.gender === 'Kadın' ? 'kızlar' : 'erkekler'}` : '', `kariyer ${d.r.matches || 0} maç (${d.r.wins || 0}G ${d.r.losses || 0}M)`, firstY ? 'ilk maç ' + firstY : ''].filter(Boolean).join(' · ');
    const info = JSON.stringify({ id, name: d.name, by: d.by, club: d.club }).replace(/"/g, '&quot;');
    const follow = mine ? `<button class="btn-acc" onclick="KXS.prMenu(${id})">✓ Benim oyuncum</button>`
      : f ? `<button class="btn2" onclick="KXS.prMenu(${id})">✓ ${f.role === 'team' ? 'Takım arkadaşı' : 'Takipte'}</button>`
      : `<button class="btn-acc" onclick="KXS.followAs(${info},'${K.store.mine ? 'other' : 'mine'}')">${K.store.mine ? 'Takip et' : 'Benim oyuncum'}</button>`;
    const tabsH = K.tabs([['genel', 'Genel bakış', `#/player/${id}`], ['maclar', 'Maçlar', `#/player/${id}/maclar`], ['elo', 'Elo raporu', `#/player/${id}?elo=1`], ['turnuvalar', 'Turnuvalar', `#/player/${id}?tab=turnuvalar`]], tab);
    const b = W12.bands, bn = x => x[0] + x[1];
    const kime = `<section class="card p24" style="gap:12px"><div class="hd"><h2 class="h2">Kime karşı nasıl? · 12 ay</h2>${K.cpill(K.confOf(W12.n, d.r.rating_rd))}<span class="small muted">n=${W12.n}</span></div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:16px">
      ${[['Kendinden güçlü (≥80 üstü)', b.g], ['Denk (±80)', b.d], ['Zayıf (≥80 altı)', b.z]].map(([l, x]) => `<div style="display:flex;flex-direction:column;gap:6px"><span class="small t2">${l}</span><span class="kpi" style="font-size:22px">${x[0]}–${x[1]} <small class="muted" style="font-size:12px">(${bn(x)})</small></span>${bn(x) >= 5 ? `<div class="bar thick"><i style="width:${Math.round(100 * x[0] / bn(x))}%"></i></div>` : '<span class="lowdata">az veri · n &lt; 5</span>'}</div>`).join('')}</div>
      <div class="small t2" style="display:flex;gap:16px;flex-wrap:wrap;align-items:center;border-top:1px solid var(--hair);padding-top:10px">
        <span>Uzayan maçlar: <b>${W12.close[0]}–${W12.close[1]}</b> (${W12.close[0] + W12.close[1]})</span><span>Net galibiyet: <b>${W12.domw}</b></span><span>Net mağlubiyet: <b>${W12.doml}</b></span>
        <a href="#/player/${id}/performans" style="font-weight:600;margin-left:auto">Rekabet profili →</a><span class="faz">FAZ 2</span></div></section>`;
    const recent = d.G.slice(-5).reverse();
    const son = `<section class="card p24" style="gap:4px"><div class="hd"><h2 class="h2">Son maçlar</h2><a href="#/player/${id}/maclar" style="font-size:13px;font-weight:600">Tüm maçlar (${d.r.matches || d.G.length}) →</a></div>
      ${recent.map(g => K.matchRow(g, { pid: id, showT: true, date: true })).join('') || '<p class="muted">Maç yok.</p>'}</section>`;
    const opp = (d.p.topOpponents || []).slice(0, 5);
    const enCok = `<section class="card p24" style="gap:6px"><h2 class="h2">En çok karşılaştığı</h2>${opp.map(o => `<a class="prow" href="#/compare?a=${id}&b=${o.playerId}" onclick="return KXS.rakipOpen(${id},${o.playerId})" style="color:inherit;text-decoration:none"><span><b>${esc(M.titleTR(o.name))}</b></span><span class="num">${o.w}–${o.l} <span class="muted">(${o.total})</span></span></a>`).join('') || '<p class="muted small">—</p>'}</section>`;
    let kNote = '';
    if (ks) {
      const vals = []; ks.pts.forEach(p => { if (p.v != null && vals[vals.length - 1] !== p.v) vals.push(p.v); });
      kNote = vals.length > 1 ? `Klasman puanı (${ks.kl.tagl ? ks.kl.tagl + ' listesi' : 'İ-KORT listesi'}) 12 ayda ${vals.map(v => M.intTR(v)).join(' → ')}; Elo aynı dönemde ${M.sgn(W12.delta)}. Puan katılımla birikir, Elo kimi yendiğini ölçer.`
        : `Klasman puanı (${ks.kl.tagl ? ks.kl.tagl + ' listesi' : 'İ-KORT listesi'}) ${M.intTR(ks.kl.puan)}; Elo 12 ayda ${M.sgn(W12.delta)}. Puan katılımla birikir, Elo kimi yendiğini ölçer.`;
    }
    const chart = `<section class="card p24" style="gap:12px"><div class="hd"><h2 class="h2">Gerçek seviye ve resmi puan</h2>
        <div style="display:flex;gap:6px"><span class="chipb on" style="height:32px;cursor:default">● Elo</span>${ks ? `<button class="chipb" style="height:32px${showK ? ';border-color:var(--info);color:var(--info)' : ''}" aria-pressed="${!!showK}" onclick="KXS.prK()">+ Klasman puanı</button>` : ''}</div></div>
      ${K.lineChart(series.map(p => ({ v: p.v, label: `${M.MON[p.m]} ${p.y}` })), { xlabels: K.seriesXL(series), second: showK ? ks.pts.map(p => ({ v: p.v == null ? 0 : p.v })) : null, aria: 'Elo, 12 ay' })}
      ${showK ? '<div class="small muted">Mavi kesikli çizgi: klasman puanı (kendi ölçeğinde).</div>' : ''}
      <p class="small t2" style="margin:0">${kNote || `Elo yaşla yılda ~120 artar; 12 ayda ${M.sgn(W12.delta)}.`}</p></section>`;
    let body;
    if (tab === 'turnuvalar') body = tourTab(d, id);
    else body = `<div class="cols"><div class="c-main">${chart}${kime}${son}</div><div class="c-side">${assessment(d, W3, W12)}${enCok}${lastTournament(d)}
      <a href="#/player/${id}/klasik" class="small" style="font-weight:600">Klasik profil (AI analizi, İ-KORT klasman detayı) →</a></div></div>`;
    set(`<div class="d-only" style="display:flex;flex-direction:column;gap:20px">
      <nav class="crumb"><a href="#/rankings">Oyuncular</a> / ${esc(d.name)}</nav>
      <header class="page-hd" style="align-items:center"><div style="display:flex;gap:14px;align-items:center;flex:1 1 360px;min-width:0">${K.av(d.name, mine, 'lg')}<div class="t"><h1 class="h1">${esc(d.name)}</h1><div class="sub">${sub}</div></div></div>
        <div style="display:flex;gap:10px">${follow}<a class="btn" href="#/compare?a=${id}">Karşılaştır</a></div></header>
      ${statusTiles(d, W3, fm, kl)}${tabsH}</div>
    <div class="m-only" style="flex-direction:column;gap:16px">
      <div style="display:flex;justify-content:space-between;align-items:center"><button class="icbtn" aria-label="Geri" onclick="history.length>1?history.back():location.hash='#/rankings'">${K.icon('back', 24)}</button>${follow.replace(/class="(btn-acc|btn2)"/, 'class="$1" style="border-radius:22px"')}</div>
      <div style="display:flex;gap:14px;align-items:center">${K.av(d.name, mine, 'xl')}<div><h1 class="h1" style="font-size:30px">${esc(d.name)}</h1><div class="sub">${esc(d.club.split(' ')[0])} · ${d.by || ''} · ${d.r.matches || 0} maç</div></div></div>
      ${statusTiles(d, W3, fm, kl, true)}${tabsH}</div>
    ${body}`);
    fillKlasmanRank(d, kl);
  }
  profil.k = false;
  function prK() { profil.k = !profil.k; K.rerender(); }
  function prMenu(id) { if (K.store.isFollowed(id)) tkMenu(id); }
  function tourTab(d, id) {
    const by = new Map();
    d.G.forEach(g => { const t = by.get(g.tid) || { g: [], tid: g.tid }; t.g.push(g); by.set(g.tid, t); });
    const T = [...by.values()].reverse();
    return `<section class="card p24" style="gap:0"><div class="hd" style="padding-bottom:8px"><h2 class="h2">Turnuvalar</h2><span class="small muted">${T.length} turnuva · Elo hesabına giren maçlar</span></div>
      ${T.map(t => { const w = t.g.filter(g => g.won).length, de = t.g[t.g.length - 1].ra - t.g[0].rb, last = t.g[t.g.length - 1];
        return `<a class="mrow" href="#/tournament/${t.tid}"><div class="who"><div class="n">${esc(tTitle(last.tname))}${last.city ? ' · ' + esc(M.titleTR(last.city)) : ''}</div>
          <div class="s">${rangeTxt(t.g.map(g => g.d))} ${M.dayToDate(t.g[0].d).getUTCFullYear()} · ${esc(last.tier)}${last.stage ? ' · son: ' + esc(M.stageTR(last.stage)) : ''}</div></div>
          <span class="num" style="font-weight:600;white-space:nowrap">${w}G ${t.g.length - w}M</span><span class="dl num ${K.deltaCls(Math.round(de))}">${M.sgn(de)}</span></a>`; }).join('')}</section>`;
  }

  // ---------- Performans ve gelişim (A-01…A-06) + Rekabet profili (FAZ 2) ----------
  function quarters(W, months, today) {
    const start = today - Math.floor(months * 30.44), len = (today - start) / 4, out = [];
    for (let k = 0; k < 4; k++) {
      const L = W.games.filter(g => g.orb != null && g.d > start + k * len && g.d <= start + (k + 1) * len);
      out.push(L.length ? Math.round(L.reduce((a, g) => a + g.orb, 0) / L.length) : null);
    }
    return out;
  }
  function milestones(d) {
    const G = d.G, out = [];
    if (!G.length) return out;
    let pk = G[0]; G.forEach(g => { if (g.ra >= pk.ra) pk = g; });
    out.push([M.dshort(pk.date), `Kariyer en yüksek Elo: <b>${M.intTR(Math.max(pk.ra, d.adj))}</b>`]);
    const up = G.filter(g => g.won && g.orb != null).sort((a, b) => (b.orb - b.rb) - (a.orb - a.rb))[0];
    if (up && up.orb - up.rb >= 50) out.push([M.dshort(up.date), `Maç başında ${M.intTR(up.orb - up.rb)} puan güçlü rakibe galibiyet (${esc([up.tier === 'Süper/MTB/TŞ' ? 'MTB/TŞ' : up.tier, M.stageTR(up.stage).toLocaleLowerCase('tr')].filter(Boolean).join(' '))})`]);
    const n = Math.floor(G.length / 50) * 50;
    if (n) out.push([M.dshort(G[n - 1].date), `${n}. Elo'lu maç`]);
    const mainWin = G.some(g => g.won && g.stage === 'Ana Tablo');
    out.push(['Sırada', mainWin ? `${(n || 0) + 50}. Elo'lu maç (${(n || 0) + 50 - G.length} maç kaldı)` : 'İlk ana tablo galibiyeti (henüz yok)']);
    return out;
  }
  async function performans(id, q) {
    const s = ++seq; id = +id;
    const months = +(q && q.p) || (matchMedia('(max-width:599px)').matches ? 3 : 12);
    set(K.skelTiles(4) + K.skelCard(6));
    let d; try { d = await K.player(id); } catch (e) { if (live(s)) set(K.errBox('Oyuncu verisi alınamadı.', 'route()')); return; }
    if (!live(s)) return;
    const W = M.windowStats(d.G, months, d.today, d.adj), W3 = M.windowStats(d.G, 3, d.today, d.adj);
    const c = K.confOf(W.n, d.r.rating_rd), drift = M.drift(months);
    const fromMatches = W.games.reduce((a, g) => a + g.delta, 0), other = W.delta != null ? W.delta - fromMatches : null;
    const Q4 = quarters(W, months, d.today), qv = Q4.filter(v => v != null);
    const vs = d.p && K.store.visit(id), snapPct = vs && vs.snapPrev && vs.snapPrev.pct;
    const segH = K.seg([['3', '3 ay'], ['6', '6 ay'], ['12', '12 ay']], String(months), 'KXS.perfPer');
    const bandRows = [['Kendinden güçlü', '≥ +80', 'g'], ['Denk', '±80', 'd'], ['Zayıf', '≤ −80', 'z']].map(([l, r, k]) => {
      const [w, ll] = W.bands[k], n = w + ll, diff = w - W.bexp[k];
      return `<tr><td><b>${l}</b> <span class="muted small">${r}</span></td><td class="num">${w}–${ll} (${n})${n && n < 5 ? ' <span class="lowdata">az veri</span>' : ''}</td><td class="r num">${n ? M.decTR(W.bexp[k]) : '—'}</td>
        <td class="r num ${n ? (diff >= 0 ? 'pos' : 'neg') : ''}">${n ? M.sgn(diff, 1) : '—'}</td><td class="r num">${n ? M.sgn(W.bdelta[k]) : '—'}</td></tr>`;
    }).join('');
    const TO = ['Haftasonu', 'Kat.2', 'Kat.1', 'Süper/MTB/TŞ', 'Diğer'];
    const tierRows = TO.filter(t => W.tiers[t]).map(t => { const [w, l, de] = W.tiers[t], n = w + l;
      return `<tr><td><b>${t}</b></td><td class="num">${w}–${l} (${n})${n < 5 ? ' <span class="lowdata">az veri</span>' : ''}</td><td class="r num ${K.deltaCls(Math.round(de))}">${M.sgn(de)}</td></tr>`; }).join('');
    // Rekabet profili: each item shows its rule, n and confidence
    const ver = [], pos = [];
    const strong = c.key === 'yuksek';
    const put = (ok, item) => (ok ? ver : pos).push(item);
    if (W.n >= 5 && Math.abs(W.xa) >= 1) put(strong, [W.xa > 0 ? 'Beklenenden fazla kazanıyor' : 'Beklenenden az kazanıyor', `${M.sgn(W.xa, 1)} galibiyet · n=${W.n} · ${c.label.toLocaleLowerCase('tr')}`]);
    if (qv.length >= 2 && Math.abs(qv[qv.length - 1] - qv[0]) >= 80) put(strong, [qv[qv.length - 1] > qv[0] ? 'Rakip kalitesi yükseliyor' : 'Rakip kalitesi düşüyor', `ortalama ${M.intTR(qv[0])} → ${M.intTR(qv[qv.length - 1])} · n=${W.n}`]);
    const g3 = W3.bands.g, g12 = W.bands.g, n3 = g3[0] + g3[1], n12 = g12[0] + g12[1];
    if (months > 3 && n3 >= 4 && n12 >= 5) { const r3 = g3[0] / n3, r12 = g12[0] / n12; if (Math.abs(r3 - r12) >= .1) pos.push([`Güçlü rakiplere karşı son 3 ayda ${r3 > r12 ? 'iyileşme' : 'gerileme'} olabilir`, `${g3[0]}–${g3[1]} · n=${n3} · ${K.confOf(n3).label.toLocaleLowerCase('tr')}`]); }
    const cn = W.close[0] + W.close[1];
    if (cn >= 5 && W.close[0] !== W.close[1]) pos.push([`Uzayan maçlarda sonuçlar ${W.close[0] > W.close[1] ? 'önde' : 'geride'}`, `${W.close[0]}–${W.close[1]} · n=${cn} · ${K.confOf(cn).label.replace(' güven', '').toLocaleLowerCase('tr')} · skor özelliği`]);
    const item = ([t, m], dark) => `<div><b style="font-size:14px">${t}</b><div class="small" style="color:${dark ? '#9AA7B8' : 'var(--muted)'}">${m}</div></div>`;
    const rekabet = `<section class="card p24" style="gap:14px"><div class="hd"><div><h2 class="h2">Rekabet profili</h2><div class="small muted">Yalnızca maç sonuçlarından · her madde ölçüt, n ve güven gösterir</div></div><span class="faz">FAZ 2 · F-201–F-205 SONRASI</span></div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px">
        <div class="card dark" style="gap:10px;padding:16px"><span class="lbl" style="color:var(--lime)">DOĞRULANMIŞ ÖRÜNTÜ</span>${ver.map(x => item(x, true)).join('') || '<span class="small" style="color:#9AA7B8">Yüksek güvenle doğrulanmış örüntü yok (n ≥ 30 gerekir).</span>'}</div>
        <div class="card" style="gap:10px;padding:16px"><span class="lbl" style="color:var(--info)">OLASI EĞİLİM</span>${pos.map(x => item(x)).join('') || '<span class="small muted">Belirgin eğilim yok.</span>'}</div>
        <div class="card" style="gap:10px;padding:16px"><span class="lbl">BİLİNMİYOR</span><span class="small t2">Oyun stili, vuruş tekniği, servis, fiziksel durum. Kortex vuruş ya da video verisi görmez; bu alanlar hiçbir zaman tahmin edilmez.</span></div></div></section>`;
    const ms = milestones(d);
    const T = (l, h, b) => `<section class="card p24" style="gap:10px"><div class="hd"><h2 class="h2">${l}</h2>${h || ''}</div>${b}</section>`;
    const tiles = `<section class="grid-auto">
      ${K.tile({ label: 'ELO DEĞİŞİMİ · A-01', dark: true, confc: c, value: `<span style="color:var(--lime)">${M.sgn(W.delta)}</span>`, meaning: W.delta == null ? 'Bu dönemde maç yok.' : `${M.intTR(W.from)} → ${M.intTR(W.to)} · maç sonuçlarından ${M.sgn(fromMatches)}, yaş artışı ve diğer düzeltmeler ${M.sgn(other)}` })}
      ${K.tile({ label: 'BEKLENEN VS GERÇEK · A-03', value: W.n >= 5 ? `<span class="${W.xa >= 0 ? 'pos' : 'neg'}">${M.sgn(W.xa, 1)}</span>` : '—', meaning: W.n >= 5 ? `Beklenen ${M.decTR(W.exp)} galibiyet · gerçek ${W.w}` : 'Yetersiz veri (n &lt; 5)' })}
      ${K.tile({ label: 'RAKİP KALİTESİ · A-06', value: qv.length >= 2 ? `<span style="font-size:30px">${M.intTR(qv[0])} → ${M.intTR(qv[qv.length - 1])}</span>` : M.intTR(W.oppavg), meaning: `Çeyreklik ortalama rakip Elo · ${Q4.map(v => v == null ? '—' : M.intTR(v)).join(' · ')}` })}
      ${K.tile({ label: 'YAŞINA GÖRE DEĞİŞİM · A-02', none: snapPct == null, value: snapPct == null ? 'Geçmiş yok' : `${M.pctTR(snapPct)} → ${M.pctTR(d.r.adj_pct)}`, meaning: snapPct == null ? `Yalnızca güncel ${M.pctTR(d.r.adj_pct)} saklanıyor. Veri bağımlılığı.` : 'Bu cihazdaki önceki ziyaretten bu yana.' })}
    </section>`;
    set(`<div class="d-only" style="display:flex;flex-direction:column;gap:20px">
      ${header(`${esc(d.name.toLocaleUpperCase('tr'))} · ÖLÇÜLEBİLİR REKABET DEĞİŞİMİ`, 'Performans ve gelişim', '', `${segH}${K.cpill(c)}<span class="small muted" style="align-self:center">n=${W.n}</span><a class="btn" href="#/rapor/aile/${id}">Aile raporu</a>`)}
      ${tiles}</div>
    <div class="m-only" style="flex-direction:column;gap:14px">
      <div style="display:flex;gap:8px;align-items:center"><a class="icbtn" href="#/" aria-label="Geri">${K.icon('back', 24)}</a><div><h1 class="h1" style="font-size:26px">Performans ve gelişim</h1><div class="sub">${esc(d.name)}</div></div></div>
      ${K.seg([['3', '3 ay'], ['6', '6 ay'], ['12', '12 ay']], String(months), 'KXS.perfPer', 'full')}
      <section class="card dark" style="gap:8px"><div class="hd"><span class="lbl" style="color:#9AA7B8">ELO DEĞİŞİMİ</span><span class="small" style="color:var(--lime);font-weight:600">${c.label} · n=${W.n}</span></div>
        <div style="display:flex;align-items:baseline;gap:10px"><span class="kpi" style="font-size:52px;color:var(--lime)">${M.sgn(W.delta)}</span><span style="color:#D5DCE5">${W.n} maç · ${W.w}G ${W.l}M</span></div>
        <p style="margin:0;color:#D5DCE5;font-size:15px">Yaş artışı ${months} ayda ~${drift} Elo getirir; ${W.delta == null ? 'bu dönemde maç yok' : W.delta > drift * 1.5 ? 'bunun belirgin şekilde üstünde' : W.delta >= drift * .5 ? 'buna yakın' : 'bunun altında'}.</p></section>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
        <div class="tile" style="padding:14px"><span class="lbl">BEKLENEN VS GERÇEK</span><span class="kpi ${W.xa >= 0 ? 'pos' : 'neg'}" style="font-size:28px">${W.n >= 5 ? M.sgn(W.xa, 1) : '—'}</span><span class="small t2">beklenen ${M.decTR(W.exp)} · gerçek ${W.w}</span></div>
        <div class="tile" style="padding:14px"><span class="lbl">ORT. RAKİP ELO</span><span class="kpi" style="font-size:28px">${M.intTR(W.oppavg)}</span><span class="small t2">maç başında</span></div></div>
      <div class="card dash" style="padding:14px"><span class="small t2"><b>Yaşına göre değişim:</b> ${snapPct == null ? `geçmiş henüz saklanmıyor. Yalnızca güncel ${M.pctTR(d.r.adj_pct)} var.` : `${M.pctTR(snapPct)} → ${M.pctTR(d.r.adj_pct)}`}</span></div></div>
    <div class="cols"><div class="c-main">
      ${T('Kime karşı nasıl? <span class="small muted" style="font-family:var(--f-ui);font-weight:400">· maç başındaki Elo farkı ±80</span>', '', `<div class="m-only" style="flex-direction:column;gap:12px">${K.bandRow('Kendinden güçlü', ...W.bands.g)}${K.bandRow('Denk', ...W.bands.d)}${K.bandRow('Zayıf', ...W.bands.z)}</div><div class="tbl-wrap d-only" style="border:0"><table class="t"><thead><tr><th>Rakip seviyesi</th><th>G–M (n)</th><th class="r">Beklenen G</th><th class="r">Fark</th><th class="r">Elo etkisi</th></tr></thead><tbody>${bandRows}</tbody></table></div>
        <p class="small muted" style="margin:0">Elo etkisi yalnızca maç sonuçlarıdır; yaş artışı ayrıca eklenir. Bantlar Elo raporu ile aynıdır.</p>`)}
      ${T('Uzayan ve net maçlar', `<span class="small muted">${months} ay</span>`, `<div style="display:flex;gap:32px;flex-wrap:wrap"><div><div class="kpi" style="font-size:26px">${W.close[0]}–${W.close[1]}</div><div class="small muted">Uzayan (${cn})</div></div><div><div class="kpi" style="font-size:26px">${W.domw}</div><div class="small muted">Net galibiyet</div></div><div><div class="kpi" style="font-size:26px">${W.doml}</div><div class="small muted">Net mağlubiyet</div></div></div>
        <p class="small muted" style="margin:0">Uzayan: 3. set, süper tie-break ya da 1 oyunla biten set. Skor özelliğidir; “zihinsel güç” olarak yorumlanmaz.</p>`)}
    </div><div class="c-side">
      ${T('Turnuva kademesine göre', '', tierRows ? `<table class="t"><thead><tr><th>Kademe</th><th>G–M (n)</th><th class="r">Elo</th></tr></thead><tbody>${tierRows}</tbody></table>` : '<p class="muted small">Bu dönemde maç yok.</p>')}
      ${T('Kilometre taşları', '<span class="faz">COULD</span>', ms.map(([a, b]) => `<div class="kv" style="justify-content:flex-start;gap:14px"><span class="small muted" style="min-width:48px">${a}</span><span style="font-size:14px;color:var(--text)">${b}</span></div>`).join(''))}
    </div></div>
    ${rekabet}
    <div class="m-only"><a class="btn" href="#/rapor/aile/${id}" style="height:52px;width:100%">Aylık aile raporunu aç</a></div>`);
  }
  function perfPer(k) { const h = location.hash.split('?')[0]; location.hash = h + '?p=' + k; }

  // ---------- Maçlar (F-006) · Maç detayı ----------
  const expLbl = g => g.won && g.exp < .4 ? 'beklenenin üstü' : !g.won && g.exp > .6 ? 'beklenenin altı' : 'beklendiği gibi';
  const bandOf = g => g.orb == null ? null : g.orb - g.rb >= 80 ? 'g' : g.orb - g.rb <= -80 ? 'z' : 'd';
  async function maclar(id, q) {
    const s = ++seq; id = +id; q = q || {};
    set(K.skelCard(8));
    let d; try { d = await K.player(id); } catch (e) { if (live(s)) set(K.errBox('Maçlar alınamadı.', 'route()')); return; }
    if (!live(s)) return;
    const per = q.d || '12', months = per === 'all' ? null : +per;
    let L = d.G.slice();
    if (months) { const st = d.today - Math.floor(months * 30.44); L = L.filter(g => g.d > st); }
    const inPer = L.length, perW = L.filter(g => g.won).length;
    if (q.r === 'G') L = L.filter(g => g.won); if (q.r === 'M') L = L.filter(g => !g.won);
    if (q.b) L = L.filter(g => bandOf(g) === q.b);
    if (q.k) L = L.filter(g => g.tier === q.k);
    if (q.u) L = L.filter(g => g.close === 'close');
    if (q.s) L = L.filter(g => g.upset);
    L.reverse();
    const PG = 25, pg = Math.max(1, +q.pg || 1), pages = Math.max(1, Math.ceil(L.length / PG));
    const shown = L.slice((pg - 1) * PG, pg * PG), mob = L.slice(0, pg * PG);
    const link = ch => { const o = Object.assign({}, q, ch); Object.keys(o).forEach(k => { if (o[k] === '' || o[k] == null || o[k] === false) delete o[k]; }); const qs = new URLSearchParams(o).toString(); return `#/player/${id}/maclar${qs ? '?' + qs : ''}`; };
    const sel = (key, label, opts) => `<label class="sr-only" for="kxF${key}">${label}</label><select id="kxF${key}" class="input" style="height:36px;width:auto;border-radius:18px;font-size:13px;font-weight:600" onchange="location.hash=this.value">${opts.map(([v, l]) => `<option value="${link({ [key]: v, pg: '' })}" ${String(q[key] || '') === v ? 'selected' : ''}>${l}</option>`).join('')}</select>`;
    const tog = (key, l) => `<a class="chipb" aria-pressed="${!!q[key]}" href="${link({ [key]: q[key] ? '' : '1', pg: '' })}" style="text-decoration:none">${l}</a>`;
    const first = esc(d.name.split(' ')[0]);
    const rowD = g => `<tr ${g.upset ? 'class="hl"' : ''} style="cursor:pointer" onclick="location.hash='#/mac/${g.matchId}?p=${id}'">
      <td class="num">${M.dshort(g.date)}</td><td>${[esc(K.tShort(g)), esc(M.stageTR(g.stage))].filter(Boolean).join(' · ')}</td>
      <td><a href="#/mac/${g.matchId}?p=${id}" style="color:inherit"><b>${esc(M.titleTR(g.oname))}</b></a> <span class="muted num">${g.orb != null ? Math.round(g.orb) : ''}</span>${g.upset ? ' <span class="tag lime">SÜRPRİZ</span>' : ''}</td>
      <td class="num">${esc(M.scoreTxt(g.score))}</td><td class="c"><span class="${g.won ? 'rw' : 'rl'}">${g.won ? 'G' : 'M'}</span></td>
      <td class="r num ${K.deltaCls(Math.round(g.delta))}">${M.sgn(g.delta)}</td>
      <td class="num small ${expLbl(g) === 'beklenenin üstü' ? 'pos' : expLbl(g) === 'beklenenin altı' ? 'neg' : 'muted'}">%${Math.round(g.exp * 100)} · ${expLbl(g)}</td></tr>`;
    const rowM = g => `<a class="card" href="#/mac/${g.matchId}?p=${id}" style="flex-direction:row;align-items:center;gap:12px;padding:14px;text-decoration:none;color:inherit">
      <span class="${g.won ? 'rw' : 'rl'}" style="width:32px;height:32px">${g.won ? 'G' : 'M'}</span>
      <span style="flex:1;min-width:0"><b>${esc(M.titleTR(g.oname))}</b> <span class="muted num">${g.orb != null ? Math.round(g.orb) : ''}</span>${g.upset ? ' <span class="tag lime">SÜRPRİZ</span>' : ''}
        <span class="small muted" style="display:block">${[M.dshort(g.date), esc(K.tShort(g)), esc(M.stageTR(g.stage))].filter(Boolean).join(' · ')}</span><b class="num" style="display:block;font-size:14px">${esc(M.scoreTxt(g.score))}</b></span>
      <span style="text-align:right"><b class="num ${K.deltaCls(Math.round(g.delta))}" style="display:block">${M.sgn(g.delta)}</b><span class="small muted num">%${Math.round(g.exp * 100)}</span></span></a>`;
    const perLbl = { 3: 'son 3 ay', 6: 'son 6 ay', 12: 'son 12 ay', all: 'tüm kariyer' }[per];
    const empty = K.empty('Bu filtrelerle maç yok', 'Filtreleri değiştirin ya da dönemi genişletin.', `<a class="btn2" href="#/player/${id}/maclar">Filtreleri temizle</a>`);
    set(`<div class="d-only" style="display:flex;flex-direction:column;gap:16px">
      <nav class="crumb"><a href="#/player/${id}">${esc(d.name)}</a> / Maçlar</nav>
      ${header('', 'Maçlar', '', `<span class="small t2" style="align-self:center"><b>${inPer} maç</b> · ${perW}G ${inPer - perW}M · ${perLbl} · kariyer ${d.r.matches || d.G.length}</span>`)}
      <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
        ${sel('d', 'Dönem', [['3', 'Son 3 ay'], ['6', 'Son 6 ay'], ['12', 'Son 12 ay'], ['all', 'Tüm kariyer']].map(([v, l]) => [v === '12' ? '' : v, l]))}
        ${sel('r', 'Sonuç', [['', 'Sonuç: tümü'], ['G', 'Galibiyet'], ['M', 'Mağlubiyet']])}
        ${sel('b', 'Rakip seviyesi', [['', 'Rakip seviyesi'], ['g', 'Kendinden güçlü'], ['d', 'Denk'], ['z', 'Zayıf']])}
        ${sel('k', 'Kademe', [['', 'Kademe'], ['Haftasonu', 'Haftasonu'], ['Kat.2', 'Kat.2'], ['Kat.1', 'Kat.1'], ['Süper/MTB/TŞ', 'Süper/MTB/TŞ']])}
        ${tog('u', 'Uzayan maçlar')}${tog('s', 'Sürprizler')}<span class="small muted" style="margin-left:auto">Sırala: Tarih ↓</span></div>
      ${shown.length ? `<div class="tbl-wrap"><table class="t"><thead><tr><th>Tarih</th><th>Turnuva · tur</th><th>Rakip (maç başı Elo)</th><th>Skor</th><th class="c">Sonuç</th><th class="r">Elo</th><th>Beklenen</th></tr></thead><tbody>${shown.map(rowD).join('')}</tbody></table></div>
      <div style="display:flex;align-items:center;gap:8px"><span class="small muted" style="flex:1">${L.length} maçtan ${(pg - 1) * PG + 1}–${Math.min(L.length, pg * PG)}</span>
        ${pg > 1 ? `<a class="btn2 sm" href="${link({ pg: pg - 1 })}">Önceki</a>` : ''}${Array.from({ length: pages }, (_, i) => i + 1).filter(i => Math.abs(i - pg) <= 2 || i === 1 || i === pages).map(i => `<a class="${i === pg ? 'btn' : 'btn2'} sm" href="${link({ pg: i })}" ${i === pg ? 'aria-current="page"' : ''}>${i}</a>`).join('')}${pg < pages ? `<a class="btn2 sm" href="${link({ pg: pg + 1 })}">Sonraki</a>` : ''}</div>` : empty}
      <p class="small muted" style="margin:0">“Beklenen”: maç başındaki Elo'lara göre ${first}'in kazanma olasılığı. Sürpriz: maç başında rakip ≥ 50 puan güçlüyken galibiyet. Walkover maçlar Elo'ya katılmaz ve listede yoktur.</p></div>
    <div class="m-only" style="flex-direction:column;gap:12px">
      <div style="display:flex;gap:8px;align-items:center"><a class="icbtn" href="#/player/${id}" aria-label="Geri">${K.icon('back', 24)}</a><div><h1 class="h1" style="font-size:28px">Maçlar</h1><div class="sub">${esc(d.name)} · ${perLbl} · ${inPer} maç</div></div></div>
      <div class="chips" style="flex-wrap:nowrap;overflow-x:auto;padding-bottom:4px">
        <a class="chipb" aria-pressed="${!q.r && !q.u && !q.s}" href="${link({ r: '', u: '', s: '', pg: '' })}" style="text-decoration:none">Tümü</a><a class="chipb" aria-pressed="${q.r === 'G'}" href="${link({ r: q.r === 'G' ? '' : 'G', pg: '' })}" style="text-decoration:none">Galibiyet</a>
        <a class="chipb" aria-pressed="${q.r === 'M'}" href="${link({ r: q.r === 'M' ? '' : 'M', pg: '' })}" style="text-decoration:none">Mağlubiyet</a>${tog('u', 'Uzayan')}${tog('s', 'Sürpriz')}</div>
      <span class="small muted">${L.length} maç gösteriliyor · sağdaki yüzde maç başındaki kazanma olasılığı</span>
      ${mob.length ? mob.map(rowM).join('') : empty}
      ${pg < pages ? `<a class="btn2" href="${link({ pg: pg + 1 })}" style="height:48px" onclick="KXS.keepScroll()">Daha fazla yükle</a>` : ''}</div>`);
    if (maclar.y) { window.scrollTo(0, maclar.y); maclar.y = 0; }
  }
  function keepScroll() { maclar.y = window.scrollY; }
  async function mac(mid, q) {
    const s = ++seq; const id = +(q && q.p) || K.store.mine;
    set(K.skelCard(6));
    if (!id) { set(K.empty('Oyuncu bilinmiyor', 'Maç detayı bir oyuncunun maç listesinden açılır.', '<a class="btn2" href="#/rankings">Oyuncular</a>')); return; }
    let d; try { d = await K.player(id); } catch (e) { if (live(s)) set(K.errBox('Maç verisi alınamadı.', 'route()')); return; }
    if (!live(s)) return;
    const i = d.G.findIndex(g => g.matchId === mid);
    if (i < 0) { set(K.empty('Maç bulunamadı', 'Bu maç Elo hesabına girmemiş olabilir (walkover, yarım kalan maç).', `<a class="btn2" href="#/player/${id}/maclar">Tüm maçlar</a>`)); return; }
    const g = d.G[i], ti = await tinfo(g.tid);
    if (!live(s)) return;
    const sets = M.setsOfScore(g.score), first = esc(d.name.split(' ')[0]), oname = esc(M.titleTR(g.oname));
    const gap = g.orb != null ? Math.round(g.orb - g.rb) : null;
    const h2h = d.G.filter(x => +x.opp === +g.opp), hw = h2h.filter(x => x.won).length;
    const nx = d.G.slice(i + 1).find(x => x.tid === g.tid);
    const same = d.G.filter(x => x.tid === g.tid && x !== g && x.upset).length;
    const W12 = M.windowStats(d.G, 12, d.today, d.adj), g12 = W12.bands.g;
    const closeSet = sets.find(([a, b]) => Math.abs(a - b) <= 1);
    const chips = [g.upset ? `<span class="tag lime">SÜRPRİZ GALİBİYET · ${gap} FARK</span>` : '', g.close === 'close' ? `<span class="tag" style="background:#26364D;color:#F4F5F0">${sets.length >= 3 ? 'ÜÇ SET' : 'UZAYAN SET · ' + closeSet.join('–')}</span>` : '', g.close === 'dom' ? '<span class="tag" style="background:#26364D;color:#F4F5F0">NET SKOR</span>' : ''].join(' ');
    const head = [tTitle(g.tname), M.titleTR(g.city || ''), M.stageTR(g.stage), M.dlong(g.d), ti && SURF[ti.surface] ? SURF[ti.surface] : ''].filter(Boolean).join(' · ').toLocaleUpperCase('tr');
    const obsT = gap != null ? `Maç başında ${Math.abs(gap)} puan ${gap >= 0 ? 'güçlü' : 'zayıf'} bir rakibe karşı, %${Math.round(g.exp * 100)} olasılıkla ${g.won ? 'kazanılan' : 'kaybedilen'} maç.${same ? ` Aynı turnuvada ${same} sürpriz galibiyet daha geldi.` : ''}` : `Kazanma olasılığı %${Math.round(g.exp * 100)} olan maç.`;
    const yorT = g.upset ? `Tek bir turnuvadır; güçlü rakiplere karşı 12 aylık sonuç (${g12[0]}–${g12[1]}) ile birlikte okunmalıdır. Bir eğilimin başlangıcı olabilir.`
      : !g.won && g.exp > .6 ? `Beklenmedik bir mağlubiyet; tek maçtır, ${W12.n} maçlık 12 aylık tablo ile birlikte okunmalıdır.`
      : `Beklenen sonuca yakın; Elo etkisi ${M.sgn(g.delta)}.`;
    const sideRow = (nm, elo, isMe, won) => `<div style="display:flex;align-items:center;gap:12px">${won ? '<span class="rw" style="background:var(--lime);color:#0E1A2B">G</span>' : '<span style="width:26px"></span>'}
      <span style="flex:1;min-width:0"><b style="font-family:var(--f-disp);font-size:20px">${nm}</b><span class="small" style="display:block;color:#9AA7B8">Maç başı Elo ${elo != null ? M.intTR(elo) : '—'}</span></span>
      ${sets.map(st => `<span class="num" style="width:32px;text-align:center;font:700 26px var(--f-disp);color:${(isMe ? st[0] > st[1] : st[1] > st[0]) ? 'var(--lime)' : '#9AA7B8'}">${isMe ? st[0] : st[1]}</span>`).join('')}</div>`;
    set(`<nav class="crumb d-only"><a href="#/player/${id}">${esc(d.name)}</a> / <a href="#/player/${id}/maclar">Maçlar</a> / ${M.dshort(g.date)}</nav>
      <a class="icbtn m-only" href="#/player/${id}/maclar" aria-label="Geri">${K.icon('back', 24)}</a>
      <section class="card dark p24" style="gap:16px"><span class="lbl" style="color:#9AA7B8;letter-spacing:.06em">${esc(head)}</span>
        ${sideRow(esc(d.name), g.rb, true, g.won)}${sideRow(oname, g.orb, false, !g.won)}<div>${chips}</div></section>
      <section class="grid-auto">
        ${K.tile({ label: 'MAÇ ÖNCESİ OLASILIK', value: `%${Math.round(g.exp * 100)}`, meaning: `${first}'in kazanma olasılığı` })}
        ${K.tile({ label: 'ELO ETKİSİ', value: `<span class="${K.deltaCls(Math.round(g.delta))}">${M.sgn(g.delta)}</span>`, meaning: `${M.intTR(g.rb)} → ${M.intTR(g.ra)}` })}
        ${K.tile({ label: 'ARALARINDA', value: `${hw}–${h2h.length - hw}`, meaning: `${h2h.length} maç${h2h.length > 1 ? (hw === h2h.length ? ` · hepsi ${first}` : hw === 0 ? ` · hepsi ${oname.split(' ')[0]}` : '') : ''} · <a href="#/compare?a=${id}&b=${g.opp}">karşılaştır</a>` })}
        ${K.tile({ label: 'SONRAKİ TUR', value: nx ? `<span style="font-size:18px">${esc(M.titleTR(nx.oname))}</span>` : '—', meaning: nx ? `${esc(M.scoreTxt(nx.score))} · ${M.dshort(nx.date)} · ${nx.won ? 'G' : 'M'}` : 'Turnuvadaki son maçı' })}
      </section>
      <div class="cols"><div class="c-main"><section class="card p24" style="gap:12px"><h2 class="h2">Bu maç ne anlatıyor?</h2>${K.obs(obsT)}${K.yorum(yorT)}
        <div style="display:flex;gap:16px;flex-wrap:wrap"><a href="#/tournament/${g.tid}" style="font-weight:600;font-size:13px">Turnuva analizi →</a><a href="#/player/${id}/maclar" style="font-weight:600;font-size:13px">Tüm maçlar →</a><a href="#/rakip/${id}/${g.opp}" onclick="return KXS.rakipOpen(${id},${g.opp})" style="font-weight:600;font-size:13px">Rakip kartı →</a></div></section></div>
      <div class="c-side"><section class="card dash" style="gap:6px"><h2 class="h2">Maç istatistikleri</h2><p class="small t2" style="margin:0">İ-KORT yalnızca skoru yayınlar. Servis, vuruş, süre gibi istatistikler yoktur ve Kortex bunları tahmin etmez.</p></section></div></div>
      <a class="btn m-only" href="#/tournament/${g.tid}" style="height:52px">Turnuva analizi</a>`);
  }

  // ---------- Karşılaştır (F-009) ----------
  const winP = diff => 1 / (1 + Math.pow(10, -diff / 190));
  function cmpLink(a, b) { return `#/compare?${new URLSearchParams(Object.assign({}, a ? { a } : {}, b ? { b } : {})).toString()}`; }
  function pickSheet(slot, a, b) {
    const other = slot === 'a' ? b : a;
    const F = K.store.follows.filter(f => +f.id !== +other);
    K.sheet(`<h2 class="h2">${slot === 'a' ? 'Birinci' : 'İkinci'} oyuncu</h2>
      ${F.length ? `<div class="lbl">TAKİP LİSTESİ</div>${F.map(f => `<a class="pick" href="${cmpLink(slot === 'a' ? f.id : a, slot === 'b' ? f.id : b)}" onclick="KX.closeSheet()" style="text-decoration:none">${K.av(f.name, f.role === 'mine')}<b style="flex:1">${esc(f.name)}</b><span class="small muted">${f.by || ''}</span></a>`).join('')}` : ''}
      <div class="lbl">ARA</div><input class="input" placeholder="Oyuncu ara (en az 2 harf)" autocomplete="off" aria-label="Oyuncu ara" oninput="KXS.cmpSearch(this.value,'${slot}','${a || ''}','${b || ''}')">
      <div id="kxCmpR" style="display:flex;flex-direction:column;gap:6px;max-height:45vh;overflow:auto"></div>`, { label: 'Oyuncu seç' });
  }
  let cmpT = null;
  function cmpSearch(v, slot, a, b) {
    clearTimeout(cmpT); const box = document.getElementById('kxCmpR'); if (!box) return; v = v.trim();
    if (v.length < 2) { box.innerHTML = ''; return; }
    cmpT = setTimeout(async () => {
      const r = await api('/search?q=' + encodeURIComponent(v)).catch(() => null);
      const P = r && r.players ? r.players.slice(0, 8) : [];
      box.innerHTML = P.map(p => `<a class="pick" href="${cmpLink(slot === 'a' ? p.player_id : a, slot === 'b' ? p.player_id : b)}" onclick="KX.closeSheet()" style="text-decoration:none"><b style="flex:1">${esc(M.titleTR(p.name))}</b><span class="small muted num">${p.birth_year || ''} · ${M.intTR(p.adj_rating || p.rating)}</span></a>`).join('') || '<p class="small muted">Sonuç yok.</p>';
    }, 200);
  }
  async function compare(q) {
    const s = ++seq; q = q || {};
    if (q.klasik) return window.compareLegacy(q);
    const a = q.a ? +q.a : null, b = q.b ? +q.b : null;
    const slotCard = (id, d, slot, dark) => d ? `<div class="card ${dark ? 'dark' : ''}" style="flex-direction:row;align-items:center;gap:12px;padding:14px 16px;${dark ? '' : 'border:2px solid var(--text)'}">${K.av(d.name, dark, 'lg')}
        <a href="#/player/${id}" style="flex:1;min-width:0;color:inherit;text-decoration:none"><b style="font-family:var(--f-disp);font-size:17px">${esc(d.name)}</b><span class="small" style="display:block;color:${dark ? '#9AA7B8' : 'var(--muted)'}">${d.by || ''} · ${esc(d.club)} · ${M.intTR(d.adj)}</span></a>
        <button class="${dark ? 'btn-acc' : 'btn2'} sm" onclick="KXS.pickSheet('${slot}',${a || 'null'},${b || 'null'})">Değiştir</button></div>`
      : `<button class="card dash" style="flex-direction:row;align-items:center;gap:12px;padding:14px 16px;cursor:pointer;font:inherit;color:inherit;text-align:left" onclick="KXS.pickSheet('${slot}',${a || 'null'},${b || 'null'})"><span class="av">${K.icon('plus', 16)}</span><b>${slot === 'a' ? 'Birinci' : 'İkinci'} oyuncuyu seçin</b></button>`;
    const shell = (da, db, body) => `${header('', 'Karşılaştır', '', `<a class="btn2 sm" href="#/compare-clubs">Kulüp karşılaştır</a>${a && b ? `<a class="btn2 sm" href="#/compare?a=${a}&b=${b}&klasik=1">Ayrıntılı analiz</a>` : ''}`)}
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px">${slotCard(a, da, 'a', true)}${slotCard(b, db, 'b', false)}</div>${body}`;
    if (!a || !b) {
      const da = a ? await K.player(a).catch(() => null) : null, db = b ? await K.player(b).catch(() => null) : null;
      if (!live(s)) return;
      const sug = K.store.follows.filter(f => +f.id !== +(a || b)).slice(0, 4);
      set(shell(da, db, K.empty('İki oyuncu seçin', 'Elo, yaşına göre seviye, klasman, aralarındaki maçlar ve ortak rakipler yan yana gösterilir.', sug.length && (a || b) ? `<div class="chips" style="justify-content:center">${sug.map(f => `<a class="chipb" href="${cmpLink(a || f.id, a ? f.id : b)}" style="text-decoration:none">${esc(f.name)}</a>`).join('')}</div>` : '')));
      return;
    }
    set(shell(null, null, K.skelCard(7)));
    let A, B; try { [A, B] = await Promise.all([K.player(a), K.player(b)]); } catch (e) { if (live(s)) set(K.errBox('Oyuncu verisi alınamadı.', 'route()')); return; }
    if (!live(s)) return;
    const fa = esc(A.name.split(' ')[0]), fb = esc(B.name.split(' ')[0]);
    const wa = M.windowStats(A.G, 12, A.today, A.adj), wb = M.windowStats(B.G, 12, B.today, B.adj), fma = M.form(A.G), fmb = M.form(B.G);
    const ka = klasmanOf(A), kb = klasmanOf(B), sameK = ka && kb && ka.type === kb.type;
    const dia = (x, y) => x == null || y == null || x === y ? ['', ''] : x > y ? ['◆ ', ''] : ['', '◆ '];
    const row = (l, x, y, fx, note) => { const [p, r] = dia(x, y); return `<tr><td><b>${l}</b></td><td class="r num"><b>${p}</b>${fx(x)}</td><td class="r num"><b>${r}</b>${fx(y)}</td><td class="small muted d-only">${note || ''}</td></tr>`; };
    const diff = Math.round(A.adj - B.adj);
    const rows = [
      row('Elo', A.adj, B.adj, M.intTR, `${M.intTR(Math.abs(diff))} fark`),
      row('Yaşına göre', A.r.adj_pct, B.r.adj_pct, M.pctTR, A.by === B.by ? 'Aynı doğum yılı' : 'Kendi yaş havuzunda'),
      sameK ? row(`Klasman puanı${ka.tagl ? ' · ' + ka.tagl : ''}`, ka.puan, kb.puan, M.intTR, 'Puan ≠ seviye') : `<tr><td><b>Klasman puanı</b></td><td class="r num">${ka ? M.intTR(ka.puan) + (ka.tagl ? ' (' + ka.tagl + ')' : '') : '—'}</td><td class="r num">${kb ? M.intTR(kb.puan) + (kb.tagl ? ' (' + kb.tagl + ')' : '') : '—'}</td><td class="small muted d-only">Farklı listeler</td></tr>`,
      row('Elo · 12 ay', wa.delta, wb.delta, M.sgn, `Yaş artışı ~${M.drift(12)}`),
      row('Beklenen vs gerçek', wa.n >= 5 ? wa.xa : null, wb.n >= 5 ? wb.xa : null, v => v == null ? '—' : M.sgn(v, 1), K.confOf(Math.min(wa.n, wb.n)).label),
      `<tr><td><b>G–M · 12 ay</b></td><td class="r num">${wa.w}–${wa.l}</td><td class="r num">${wb.w}–${wb.l}</td><td class="small muted d-only">${Math.abs(wa.w / (wa.n || 1) - wb.w / (wb.n || 1)) < .08 ? 'Benzer oran' : ''}</td></tr>`,
      `<tr><td><b>Form · son 10</b></td><td class="r num">${fma.w}G ${fma.l}M</td><td class="r num">${fmb.w}G ${fmb.l}M</td><td class="small muted d-only">${fma.w === fmb.w ? 'Fark yok' : ''}</td></tr>`].join('');
    const sa = M.monthlySeries(A.G, A.today, A.adj), sb = M.monthlySeries(B.G, B.today, B.adj);
    const d0 = Math.round(sa[0].v - sb[0].v), d1 = diff;
    const lead = d1 >= 0 ? fa : fb;
    const obsT = `Fark 12 ayda ${M.intTR(Math.abs(d0))} puandan ${M.intTR(Math.abs(d1))} puana ${Math.abs(d1) >= Math.abs(d0) ? 'çıktı' : 'indi'}${Math.sign(d0) !== Math.sign(d1) && d0 && d1 ? ' (sıralama değişti)' : ''}.${wa.delta > 180 && wb.delta > 180 ? ` İkisi de yaş beklentisinin (~${M.drift(12)}) çok üstünde yükseldi.` : ''}`;
    const H = A.G.filter(g => +g.opp === b), hw = H.filter(g => g.won).length;
    const oa = {}, ob = {};
    A.G.forEach(g => { if (+g.opp !== b) (oa[g.opp] = oa[g.opp] || [0, 0])[g.won ? 0 : 1]++; });
    B.G.forEach(g => { if (+g.opp !== a) (ob[g.opp] = ob[g.opp] || [0, 0])[g.won ? 0 : 1]++; });
    const common = Object.keys(oa).filter(k => ob[k]);
    const sum = (o) => common.reduce((t, k) => [t[0] + o[k][0], t[1] + o[k][1]], [0, 0]);
    const ca = sum(oa), cb = sum(ob);
    const pNext = winP(diff);
    const lastH = H[H.length - 1];
    const pa = A.r.adj_pct || 0, pb = B.r.adj_pct || 0, pl = pa > pb ? fa : pb > pa ? fb : null;
    const yor = [pl === lead ? `${lead} şu an Elo ve yaşına göre seviyede önde` : pl ? `${lead} Elo'da, ${pl} yaşına göre seviyede önde` : `${lead} şu an Elo'da önde`,
      sameK && ka.puan !== kb.puan ? `${ka.puan > kb.puan ? fa : fb}'in klasman puanı daha yüksek (daha çok turnuva puanı toplamış)` : '',
      lastH ? `aralarındaki son maçı ${lastH.won ? fa : fb} ${M.scoreTxt(lastH.score)} ile aldı` : 'aralarında resmi maç yok'].filter(Boolean).join('; ') + '.';
    const T = (h, b2, side) => `<section class="card p24" style="gap:10px"><div class="hd"><h2 class="h2">${h}</h2>${side || ''}</div>${b2}</section>`;
    set(shell(A, B, `
      ${T('Yan yana', `<div class="tbl-wrap" style="border:0"><table class="t"><thead><tr><th>Ölçüt</th><th class="r">${fa}</th><th class="r">${fb}</th><th class="d-only">Not</th></tr></thead><tbody>${rows}</tbody></table></div>`, '<span class="small muted">◆ = o ölçütte önde · tek bir “kazanan” seçilmez</span>')}
      <div class="cols"><div class="c-main">${T('Fark açılıyor mu?', `${K.lineChart(sa.map(p => ({ v: p.v, label: `${fa} · ${M.MON[p.m]} ${p.y}` })), { second: sb.map(p => ({ v: p.v })), shared: true, xlabels: K.seriesXL(sa), aria: `${fa} ve ${fb} Elo, 12 ay` })}${K.obs(obsT)}`,
          `<span class="small muted">━ ${fa} &nbsp; ┅ ${fb}</span>`)}</div>
        <div class="c-side">
          ${T('Aralarında', `${H.slice().reverse().map(g => `<div class="kv"><span class="small">${[esc(K.tShort(g)), esc(M.stageTR(g.stage)), M.dshort(g.date), g.won ? 'G' : 'M'].filter(Boolean).join(' · ')}</span><b class="num">${esc(M.scoreTxt(g.score))}</b></div>`).join('') || '<p class="small muted" style="margin:0">Resmi maç yok.</p>'}
            <p class="small muted" style="margin:0">${H.length ? `${H.length} maç: ${K.confOf(H.length).label.toLocaleLowerCase('tr')}. ` : ''}Sıradaki maç için ${fa}'in olasılığı %${Math.round(pNext * 100)} (Elo farkı ${M.intTR(Math.abs(diff))}).</p>`, `<b class="kpi" style="font-size:22px">${hw}–${H.length - hw}</b>`)}
          ${T('Ortak rakipler', common.length ? `<div style="display:flex;gap:28px"><div><span class="small muted">${fa}</span><div class="kpi" style="font-size:22px">${ca[0]}–${ca[1]}</div></div><div><span class="small muted">${fb}</span><div class="kpi" style="font-size:22px">${cb[0]}–${cb[1]}</div></div></div>` : '<p class="small muted" style="margin:0">Ortak rakip yok.</p>', `<span class="small muted">${common.length} oyuncu</span>`)}
        </div></div>
      <section class="card dark" style="flex-direction:row;align-items:center;gap:16px;flex-wrap:wrap"><p style="margin:0;flex:1 1 320px;font-size:14px;line-height:1.5"><span class="yorum" style="border-color:var(--lime);color:var(--lime)">YORUM</span> ${yor}</p><button class="btn2 sm no-print" onclick="window.print()">PDF olarak yazdır</button></section>`));
  }

  // ---------- Turnuvalar (+ F-301 açık turnuvalar, FAZ 3) ----------
  function pathOf(T) {
    const st = new Set(T.map(g => g.stage)), w = T.filter(g => g.won).length;
    if (st.has('Eleme') && st.has('Ana Tablo')) return 'Elemeden ana tabloya';
    if (T.some(g => g.stage === 'Final')) return 'Final grubu';
    return M.stageTR(T[T.length - 1].stage) || (w ? 'Galibiyetli' : 'Tur');
  }
  function playerTours(d) {
    const by = new Map();
    d.G.forEach(g => { const t = by.get(g.tid) || []; t.push(g); by.set(g.tid, t); });
    return [...by.entries()].map(([tid, T]) => ({ tid, T, w: T.filter(g => g.won).length, de: T[T.length - 1].ra - T[0].rb })).reverse();
  }
  async function turnuvalar(q) {
    const s = ++seq; q = q || {};
    const id = K.store.mine, legacyQ = ['q', 'city', 'year', 'age_group', 'sort', 'page'].some(k => k in q), tab = q.tab || (id && !legacyQ ? 'gecmis' : 'takvim');
    if (tab === 'takvim') { await window.tournamentsLegacy(q); if (live(s)) app().insertAdjacentHTML('afterbegin', `<div style="margin-bottom:8px">${K.tabs([['acik', 'Açık turnuvalar', '#/tournaments?tab=acik'], ['gecmis', 'Geçmiş turnuvalarım', '#/tournaments?tab=gecmis'], ['takvim', 'Tüm turnuvalar', '#/tournaments?tab=takvim']], 'takvim')}</div>`); return; }
    let d = null;
    if (id) { set(K.skelCard(6)); d = await K.player(id).catch(() => null); if (!live(s)) return; }
    const first = d ? esc(d.name.split(' ')[0]) : '';
    const cats = d && d.ag ? `${d.ag} yaş ${d.gender === 'Kadın' ? 'kızlar' : 'erkekler'}${d.ag < 14 ? ` · ${d.ag <= 12 ? 14 : d.ag + 1} yaş (üst yaş)` : ''}` : '';
    const tabsH = K.tabs([['acik', 'Açık turnuvalar · FAZ 3', '#/tournaments?tab=acik'], ['gecmis', d ? 'Geçmiş turnuvalar' : 'Geçmiş turnuvalarım', '#/tournaments?tab=gecmis'], ['takvim', 'Tüm turnuvalar', '#/tournaments?tab=takvim']], tab);
    const acik = `<section class="card p24" style="gap:8px;align-items:center;text-align:center"><span class="lbl">AÇIK TURNUVALAR · BUGÜNKÜ DURUM</span><h2 class="h2">Şu an açık turnuva bulunamadı</h2>
      <p class="small t2" style="margin:0;max-width:560px">Veritabanındaki “güncel” turnuva kayıtlarının hepsi iptal edilmiş durumda ve gizleniyor. Güncel İ-KORT kaynağı doğrulanınca${d ? ` ${first}'in girebileceği turnuvalar (${esc(cats)})` : ' uygun turnuvalar'} burada, kayıt ve çekilme tarihleriyle listelenecek.</p></section>
      <p class="small muted" style="margin:0">Sezon planı (F-305) <b>Not now</b>: takvim kaynağı yok. <a href="#/sezon">Gelecek tasarım →</a></p>`;
    let body;
    if (tab === 'acik') body = acik;
    else if (!d) body = K.empty('Oyuncu seçilmedi', 'Geçmiş turnuvalar seçtiğiniz oyuncunun maçlarından çıkarılır.', '<a class="btn-acc" href="#/">Oyuncunuzu seçin</a> <a class="btn2" href="#/tournaments?tab=takvim">Tüm turnuvalar</a>');
    else {
      const L = playerTours(d);
      body = L.length ? L.map(({ tid, T, w, de }) => { const g = T[T.length - 1];
        return `<a class="card" href="#/tournament/${tid}?p=${id}" style="flex-direction:row;align-items:center;gap:16px;padding:14px 18px;text-decoration:none;color:inherit;flex-wrap:wrap">
          <span class="small muted num" style="width:76px">${rangeTxt(T.map(x => x.d)).replace(/ (\S+)$/, (m, a) => ' ' + a.slice(0, 3))}</span>
          <span style="flex:1 1 200px;min-width:0"><b>${esc(K.tShort(g))}</b><span class="small muted" style="display:block">${esc(tTitle(g.tname))} · ${M.dayToDate(T[0].d).getUTCFullYear()}</span></span>
          <span class="tag ink">${esc(pathOf(T))}</span><span class="num" style="width:56px;text-align:right">${w}G ${T.length - w}M</span><b class="num ${K.deltaCls(Math.round(de))}" style="width:52px;text-align:right">${M.sgn(de)}</b></a>`; }).join('')
        : K.empty('Turnuva yok', 'Bu oyuncunun Elo hesabına giren maçı yok.');
      body = `<div style="display:flex;flex-direction:column;gap:8px">${body}</div>`;
    }
    set(`${header('', 'Turnuvalar', d ? `${first} için uygun kategoriler: ${esc(cats)}` : 'İ-KORT 8–14 yaş turnuvaları')}${tabsH}${body}`);
  }

  // ---------- Turnuva + Analiz (F-011): field, opponents, forecast vs result ----------
  async function turnuva(tid, q) {
    const s = ++seq; q = q || {}; tid = +tid;
    const pid = +(q.p || 0) || K.store.mine;
    if (q.klasik || !pid) return window.tournamentLegacy(tid);
    set(K.skelTiles(4) + K.skelCard(6));
    let d, T;
    try { [d, T] = await Promise.all([K.player(pid), api('/tournament/' + tid)]); } catch (e) { if (live(s)) set(K.errBox('Turnuva verisi alınamadı.', 'route()')); return; }
    if (!live(s)) return;
    const mine = d.G.filter(g => g.tid === tid);
    if (!mine.length || !T || T.error) return window.tournamentLegacy(tid);
    const ev = (T.matches || []).find(m => m.winnerId === pid || m.loserId === pid);
    const evName = ev ? ev.event : null;
    const ms = (T.matches || []).filter(m => m.event === evName && m.resultType === 'completed');
    const dk = x => M.dayOf(x.date) || 0;
    const startR = {}, firstD = {};
    ms.slice().sort((a, b) => dk(a) - dk(b)).forEach(m => {
      [[m.winnerId, m.winnerRating], [m.loserId, m.loserRating]].forEach(([p, r]) => { if (r != null && !(p in startR)) { startR[p] = r; firstD[p] = dk(m); } });
    });
    const field = Object.entries(startR).map(([p, r]) => ({ p: +p, r })).sort((a, b) => b.r - a.r);
    const n = field.length, myR = startR[pid] != null ? startR[pid] : mine[0].rb;
    const rank = field.findIndex(x => x.p === pid) + 1 || null;
    const rs = field.map(x => x.r).sort((a, b) => a - b), med = n ? (n % 2 ? rs[n >> 1] : (rs[n / 2 - 1] + rs[n / 2]) / 2) : null;
    const team = K.store.follows.filter(f => f.role !== 'other' && +f.id !== pid && startR[f.id] != null);
    const tm = team.map(f => ({ f, rank: field.findIndex(x => x.p === +f.id) + 1, r: startR[f.id] })).sort((a, b) => a.rank - b.rank)[0];
    const tmRes = tm ? (() => { const L = ms.filter(m => m.winnerId === +tm.f.id || m.loserId === +tm.f.id).sort((a, b) => dk(a) - dk(b)); const last = L[L.length - 1]; return last ? `${M.stageTR(last.stage).toLocaleLowerCase('tr')}${last.winnerId === +tm.f.id ? ' (kazandı)' : ''}` : ''; })() : '';
    const elemeG = mine.filter(g => g.stage === 'Eleme'), qual = mine.some(g => g.stage === 'Ana Tablo') && elemeG.length;
    const pQual = elemeG.length ? elemeG.reduce((a, g) => a * g.exp, 1) : null;
    const w = mine.filter(g => g.won).length, de = mine[mine.length - 1].ra - mine[0].rb;
    const first = esc(d.name.split(' ')[0]);
    const t = T.tournament || {}, ti = await tinfo(tid); if (!live(s)) return;
    const dates = ms.map(dk).filter(Boolean);
    const sub = [rangeTxt(dates) + ' ' + (dates.length ? M.dayToDate(Math.max(...dates)).getUTCFullYear() : ''), M.titleTR(t.city || mine[0].city || ''), ti && SURF[ti.surface] ? SURF[ti.surface] : '', `${n} ${evName && /Kız|Kadın/i.test(evName) ? 'kız' : 'erkek'} oyuncu`, elemeG.length || ms.some(m => m.stage === 'Eleme') ? 'eleme + ana tablo' : ''].filter(Boolean).join(' · ');
    const pct = x => x == null ? '—' : x < .01 ? '%' + M.decTR(x * 100) : '%' + Math.round(x * 100);
    // dot strip of the field (rating at the start), stacked when close
    const lo = rs[0], hi = rs[n - 1], span = Math.max(1, hi - lo), W = 760, bins = {};
    const dots = field.map(x => { const X = Math.round(20 + (W - 40) * (x.r - lo) / span), b = Math.round(X / 9); bins[b] = (bins[b] || 0) + 1; const Y = 70 - (bins[b] - 1) * 8;
      const me = x.p === pid, t2 = tm && x.p === +tm.f.id;
      return `<circle cx="${X}" cy="${Y}" r="${me ? 6 : 3.5}" fill="${me ? 'var(--lime)' : t2 ? 'var(--text)' : 'var(--muted)'}" stroke="${me || t2 ? 'var(--text)' : 'none'}" stroke-width="2"><title>${me ? esc(d.name) : t2 ? esc(tm.f.name) : ''} ${M.intTR(x.r)}</title></circle>${me || t2 ? `<text x="${X}" y="92" text-anchor="middle" style="font:600 11px var(--f-ui);fill:var(--text)">${me ? first : esc(tm.f.name.split(' ')[0])}</text>` : ''}`; }).join('');
    const ticks = M.niceTicks(lo, hi, 3).filter(v => v >= lo && v <= hi);
    const medX = Math.round(20 + (W - 40) * (med - lo) / span);
    const strip = `<svg viewBox="0 0 ${W} 110" role="img" aria-label="${n} oyuncunun turnuva başındaki Elo dağılımı" style="width:100%;height:auto">
      <line x1="20" y1="76" x2="${W - 20}" y2="76" stroke="var(--grid)"/><line x1="${medX}" y1="10" x2="${medX}" y2="76" stroke="var(--ctl)" stroke-dasharray="3 3"/><text x="${medX}" y="8" text-anchor="middle" style="font:500 10px var(--f-ui);fill:var(--muted)">medyan</text>
      ${dots}${ticks.map(v => `<text x="${Math.round(20 + (W - 40) * (v - lo) / span)}" y="108" text-anchor="middle" style="font:500 11px var(--f-mono);fill:var(--muted)">${Math.round(v)}</text>`).join('')}</svg>`;
    const oppRows = mine.map(g => `<tr><td><a href="#/rakip/${pid}/${g.opp}" onclick="return KXS.rakipOpen(${pid},${g.opp})"><b>${esc(M.titleTR(g.oname))}</b></a></td><td class="r num">${g.orb != null ? Math.round(g.orb) : '—'}</td><td>${esc(M.stageTR(g.stage))}</td>
      <td class="num"><span style="display:inline-flex;align-items:center;gap:8px">${pct(g.exp)}<span class="bar" style="width:60px;display:inline-block"><i style="width:${Math.round(g.exp * 100)}%"></i></span></span></td><td class="num">${esc(M.scoreTxt(g.score))}</td><td class="c"><span class="${g.won ? 'rw' : 'rl'}">${g.won ? 'G' : 'M'}</span></td></tr>`).join('');
    const lastG = mine[mine.length - 1];
    const LOC = { 'Ana Tablo': 'ana tabloda', 'Eleme': 'elemede', 'Haftasonu Grup': 'grupta', 'Final': 'final grubunda', 'Teselli': 'teselli tablosunda' };
    const loc = LOC[lastG.stage] || (M.stageTR(lastG.stage) ? M.stageTR(lastG.stage).toLocaleLowerCase('tr') + ' turunda' : 'son maçında');
    const sonuc = `${n} oyuncuda ${rank || '—'}. sıradan girip ${qual ? 'elemeden çıktı; ' : ''}${loc} ${lastG.won ? `son maçını kazandı (${esc(M.titleTR(lastG.oname))})` : `${esc(M.titleTR(lastG.oname))}'a (${lastG.orb != null ? Math.round(lastG.orb) : '—'}) kaybetti`}. Turnuvadan ${M.sgn(de)} Elo ile ayrıldı.`;
    const kl = klasmanOf(d);
    let klTxt = 'Bu yaş grubu için klasman listesi yok.';
    if (kl) {
      const rows = (d.p.klasmanHistory || []).filter(r => r.type === kl.type).map(r => ({ d: kwDay(r.year, r.week), v: r.puan }));
      const st = Math.min(...dates), en = Math.max(...dates);
      const b4 = rows.filter(r => r.d < st).pop(), af = rows.find(r => r.d > en + 2);
      klTxt = b4 && af ? `Klasman puanı ${M.intTR(b4.v)}'${b4.v === af.v ? ' olarak kaldı' : `ten ${M.intTR(af.v)}'e ${af.v > b4.v ? 'çıktı' : 'indi'}`}; tur bazında puan kuralları doğrulanmadan simülasyon yapılmaz.` : 'Turnuva sonrası klasman listesi henüz yok; tur bazında puan kuralları doğrulanmadan simülasyon yapılmaz.';
    }
    const isPast = d.today > Math.max(...dates) + 1;
    set(`<nav class="crumb d-only"><a href="#/tournaments">Turnuvalar</a> / ${esc(K.tShort(mine[0]))}</nav>
      <a class="icbtn m-only" href="#/tournaments" aria-label="Geri">${K.icon('back', 24)}</a>
      <header class="page-hd"><div class="t"><div class="eyebrow"><span class="tag ink">${esc(mine[0].tier === 'Süper/MTB/TŞ' ? 'MTB/TŞ' : mine[0].tier)}</span> ${esc(sub)}</div><h1 class="h1">${esc(tTitle(mine[0].tname))}</h1></div>
        <div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn2 sm" onclick="KXS.pickSheetT(${tid})">Oyuncu: ${esc(d.name)}</button><a class="btn2 sm" href="#/tournament/${tid}?klasik=1">Tüm maçlar</a><a class="btn2 sm" href="#/analysis?p=${pid}&t=${tid}">Turnuva öncesi analiz</a></div></header>
      ${isPast ? `<div class="inset small" style="background:var(--info-soft)"><b>Geriye dönük analiz.</b> Turnuva öncesi tahmin (maç başındaki Elo beklentisi) ve gerçekleşen sonuç yan yana.</div>` : ''}
      <section class="grid-auto">
        ${K.tile({ label: 'ELEMEDEN ÇIKMA OLASILIĞI', dark: true, value: `<span style="color:var(--lime)">${elemeG.length ? pct(pQual) : '—'}</span>`, meaning: elemeG.length ? `${elemeG.length} eleme maçının hepsini kazanma olasılığı · ${qual ? 'gerçekleşti' : 'gerçekleşmedi'}` : 'Elemeye girmedi' })}
        ${K.tile({ label: 'SAHA GÜCÜ', value: `<span style="font-size:30px">Medyan ${M.intTR(med)}</span>`, meaning: `${n} oyuncunun ortadaki Elo'su` })}
        ${K.tile({ label: `${first.toLocaleUpperCase('tr')}'İN SIRASI`, value: `<span style="font-size:30px">Elo ile ${rank || '—'}.</span>`, meaning: `turnuva başında ${M.intTR(myR)} · ${n} kişide` })}
        ${K.tile({ label: 'TAKIMDAN', none: !tm, value: `<span style="font-size:26px">${tm ? esc(tm.f.name) : '—'}</span>`, meaning: tm ? `Elo ile ${tm.rank}.${tmRes ? ' · ' + esc(tmRes) : ''}` : 'Takım arkadaşı bu kategoride yok' })}
      </section>
      <section class="card p24" style="gap:8px"><div class="hd"><h2 class="h2">Bu sahada ${first} neredeydi?</h2><span class="small muted">${n} oyuncu · turnuva başındaki Elo</span></div>${strip}</section>
      <div class="cols"><div class="c-main"><section class="card p24" style="gap:8px"><h2 class="h2">${first}'in rakipleri: tahmin ve sonuç</h2>
        <div class="tbl-wrap" style="border:0"><table class="t"><thead><tr><th>Rakip</th><th class="r">Elo</th><th>Tur</th><th>Maç öncesi olasılık</th><th>Skor</th><th class="c">Sonuç</th></tr></thead><tbody>${oppRows}</tbody></table></div>
        <p class="small muted" style="margin:0">Olasılıklar veritabanındaki maç öncesi Elo beklentisidir. Rakip kartı için bir oyuncuya tıklayın.</p></section></div>
      <div class="c-side"><section class="card dark" style="gap:8px"><span class="lbl" style="color:var(--lime)">SONUÇ</span><p style="margin:0;font-size:14px;line-height:1.5">${sonuc}</p></section>
        <section class="card dash" style="gap:6px"><div class="hd"><h2 class="h2">Klasman etkisi</h2><span class="faz">NOT NOW</span></div><p class="small t2" style="margin:0">${klTxt}</p><a href="#/simulator" style="font-size:13px;font-weight:600">Gelecek tasarımı gör →</a></section></div></div>`);
  }
  function pickSheetT(tid) {
    const F = K.store.follows;
    K.sheet(`<h2 class="h2">Oyuncu</h2>${F.map(f => `<a class="pick" href="#/tournament/${tid}?p=${f.id}" onclick="KX.closeSheet()" style="text-decoration:none">${K.av(f.name, f.role === 'mine')}<b style="flex:1">${esc(f.name)}</b></a>`).join('') || '<p class="muted">Takip listesi boş.</p>'}`, { label: 'Oyuncu' });
  }

  // ---------- Seviyemdekiler (F-208, FAZ 2) ----------
  async function seviye(id, q) {
    const s = ++seq; id = +(id || K.store.mine); q = q || {};
    if (!id) { set(K.empty('Oyuncu seçilmedi', 'Seviyemdekiler seçtiğiniz oyuncuya göre listelenir.', '<a class="btn-acc" href="#/">Oyuncunuzu seçin</a>')); return; }
    set(K.skelCard(8));
    let d, P; try { d = await K.player(id); P = await api(`/peers?id=${id}&today=${ymd(d.today)}`); } catch (e) { if (live(s)) set(K.errBox('Liste alınamadı.', 'route()')); return; }
    if (!live(s)) return;
    if (!P || P.error) { set(K.empty('Liste yok', 'Bu oyuncu için yaşa göre düzeltilmiş Elo yok.')); return; }
    let L = P.peers; if (q.yeni) L = L.filter(p => !K.store.isFollowed(p.id));
    const all = !!q.tum, shown = L.slice(0, all ? 50 : 8), first = esc(d.name.split(' ')[0]);
    const lo = M.intTR(P.me.adj - 75), hi = M.intTR(P.me.adj + 75);
    const info = p => JSON.stringify({ id: p.id, name: M.titleTR(p.name), by: p.by, club: K.clubName(p.club || '') }).replace(/"/g, '&quot;');
    const act = p => `${K.store.isFollowed(p.id) ? '<span class="small muted">✓ Takipte</span>' : `<button class="btn2 sm" onclick="KXS.followAs(${info(p)},'other')">+ Takip et</button>`}<a class="btn2 sm" href="#/compare?a=${id}&b=${p.id}">Karşılaştır</a>`;
    set(`${header(`${esc(d.name.toLocaleUpperCase('tr'))} · YAŞA GÖRE DÜZELTİLMİŞ ELO ${M.intTR(P.me.adj)} · ${P.me.by} · <span class="faz">FAZ 2</span>`, 'Seviyemdekiler', `Ölçütlere uyan ${P.total} oyuncu · ilk 50 gösterilir · Elo farkına, sonra son maça göre sıralı`)}
      <div class="chips"><span class="chipb on" style="cursor:default">Doğum yılı ${P.me.by - 1}–${P.me.by + 1}</span><span class="chipb on" style="cursor:default">Düzeltilmiş Elo ${lo}–${hi}</span>
        <a class="chipb" aria-pressed="${!!q.yeni}" href="#/seviye/${id}?${new URLSearchParams(Object.assign({}, q.tum ? { tum: 1 } : {}, q.yeni ? {} : { yeni: 1 }))}" style="text-decoration:none">Takip etmediklerim</a></div>
      <div class="cols"><div class="c-main">
        <div class="tbl-wrap w-only"><table class="t"><thead><tr><th>Oyuncu</th><th class="r">Doğum</th><th class="r">Elo</th><th class="r">Yaşına göre</th><th class="r">Son maç</th><th>İşlemler</th></tr></thead><tbody>
          ${shown.map(p => `<tr><td><a href="#/player/${p.id}" style="color:inherit"><b>${esc(M.titleTR(p.name))}</b></a><div class="small muted">${esc(K.clubName(p.club || '').slice(0, 34))}</div></td><td class="r num">${p.by}</td><td class="r num"><b>${M.intTR(p.adj)}</b></td><td class="r num">${M.pctTR(p.pct)}</td><td class="r num">${M.dshort(p.last)}</td><td style="display:flex;gap:6px;align-items:center">${act(p)}</td></tr>`).join('')}</tbody></table></div>
        <div class="n-only" style="flex-direction:column;gap:10px">${shown.map(p => `<div class="card" style="gap:10px;padding:14px"><div style="display:flex;gap:10px;align-items:center"><a href="#/player/${p.id}" style="flex:1;color:inherit;text-decoration:none"><b>${esc(M.titleTR(p.name))}</b><span class="small muted" style="display:block">${p.by} · ${M.pctTR(p.pct)} · son maç ${M.dshort(p.last)}</span></a><b class="num" style="font-size:18px">${M.intTR(p.adj)}</b></div><div style="display:flex;gap:8px;align-items:center">${act(p)}</div></div>`).join('')}</div>
        ${L.length > shown.length ? `<a class="btn2" href="#/seviye/${id}?${new URLSearchParams(Object.assign({ tum: 1 }, q.yeni ? { yeni: 1 } : {}))}">${shown.length} / ${Math.min(50, L.length)} gösteriliyor · Tümünü göster</a>` : ''}
        ${!L.length ? K.empty('Oyuncu yok', 'Bu ölçütlere uyan, takip etmediğiniz oyuncu kalmadı.') : ''}
      </div><div class="c-side">
        <section class="card p24" style="gap:8px"><h2 class="h2">Bu liste nasıl seçildi?</h2>
          <ul class="small t2" style="margin:0;padding-left:18px;line-height:1.7"><li>Yaşa göre düzeltilmiş Elo farkı en fazla ±75</li><li>Doğum yılı ±1 (yalnızca yıl kullanılır)</li><li>${d.gender === 'Kadın' ? 'Kız' : 'Erkek'}, son 365 günde maç</li></ul>
          <p class="small t2" style="margin:0">Bu oyuncularla bir maçta ${first}'in olasılığı yaklaşık <b>%${Math.round(winP(-75) * 100)}–${Math.round(winP(75) * 100)}</b>.</p>
          <p class="small muted" style="margin:0">Not: ham Elo aynı olsa da yaşına göre seviye farklı olabilir; havuzlar ±6 aylık doğum aralığına göre kurulur.</p></section>
        <section class="card dash" style="gap:6px"><div class="hd"><h2 class="h2">Benzer gelişim yolu</h2><span class="faz">NOT NOW</span></div><p class="small t2" style="margin:0">Yöntem doğrulanmadı (F-209).</p><a href="#/benzer/${id}" style="font-size:13px;font-weight:600">Gelecek tasarım →</a></section>
      </div></div>`);
  }

  // ---------- Rakip kartı (F-303) ----------
  // card body, shared by the full page (#/rakip/a/b, direct links) and the sheet/side panel
  async function rakipBody(me, opp, inSheet) {
    const [A, B] = await Promise.all([K.player(me), K.player(opp)]);
    const W = M.windowStats(B.G, 12, B.today, B.adj), fa = esc(A.name.split(' ')[0]), fb = esc(B.name.split(' ')[0]);
    const H = A.G.filter(g => +g.opp === opp), hw = H.filter(g => g.won).length, last = H[H.length - 1];
    const oa = {}, ob = {};
    A.G.forEach(g => { if (+g.opp !== opp) (oa[g.opp] = oa[g.opp] || [0, 0])[g.won ? 0 : 1]++; });
    B.G.forEach(g => { if (+g.opp !== me) (ob[g.opp] = ob[g.opp] || [0, 0])[g.won ? 0 : 1]++; });
    const cm = Object.keys(oa).filter(k => ob[k]), sm = o => cm.reduce((t, k) => [t[0] + o[k][0], t[1] + o[k][1]], [0, 0]), ca = sm(oa), cb = sm(ob);
    const f = K.store.get(opp), role = f ? (f.role === 'team' ? 'takım arkadaşı' : 'takipte') : 'rakip';
    const info = JSON.stringify({ id: opp, name: B.name, by: B.by, club: B.club }).replace(/"/g, '&quot;');
    const p = winP(A.adj - B.adj);
    return `<section class="${inSheet ? '' : 'card p24'}" style="display:flex;flex-direction:column;gap:16px"><div style="display:flex;gap:12px;align-items:center">${K.av(B.name, false, 'xl')}<div><h1 class="h1" style="font-size:26px">${esc(B.name)}</h1><div class="sub">${esc(B.club)} · ${B.by || ''} · ${role}</div></div></div>
        <div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px">
          <div class="inset"><span class="lbl">ELO</span><div class="kpi" style="font-size:24px">${M.intTR(B.adj)}</div><span class="small ${K.deltaCls(W.delta)}">${W.delta == null ? '—' : (W.delta >= 0 ? '▲ ' : '▼ ') + M.intTR(Math.abs(W.delta)) + ' · 12 ay'}</span></div>
          <div class="inset"><span class="lbl">YAŞINA GÖRE</span><div class="kpi" style="font-size:24px">${M.pctTR(B.r.adj_pct)}</div><span class="small muted">${K.confOf(B.r.matches, B.r.rating_rd).label.replace(' güven', '')}</span></div>
          <div class="inset" style="background:var(--fill);color:var(--fill-txt)"><span class="lbl" style="color:#9AA7B8">${fa.toLocaleUpperCase('tr')} KAZANIR</span><div class="kpi" style="font-size:24px;color:var(--lime)">%${Math.round(p * 100)}</div><span class="small" style="color:#9AA7B8">Elo'ya göre</span></div></div>
        <div class="lbl">12 AY · ${W.w}G ${W.l}M (${W.n}) · KENDİ SEVİYESİNE GÖRE</div>
        ${K.bandRow('Kendinden güçlü', ...W.bands.g)}${K.bandRow('Denk', ...W.bands.d)}${K.bandRow('Zayıf', ...W.bands.z)}
        <div class="inset" style="display:flex;flex-direction:column;gap:6px"><b>${fa} – ${fb}</b>
          <span class="small t2">${last ? `Son: ${M.dshort(last.date)} · ${esc(M.scoreTxt(last.score))} · ${last.won ? fa : fb} · ` : ''}${H.length ? `${fa} ${hw}–${H.length - hw}` : 'Resmi maç yok'}</span>
          <span class="small t2">Ortak rakipler (${cm.length}): ${fa} ${ca[0]}–${ca[1]} · ${fb} ${cb[0]}–${cb[1]}</span>
          ${H.length && H.length < 5 ? `<span class="small muted">Aralarındaki ${H.length} maç küçük bir örneklem (${K.confOf(H.length).label.toLocaleLowerCase('tr')}).</span>` : ''}</div>
        <div style="display:flex;gap:8px">${f ? '<span class="btn2" style="flex:1;cursor:default">✓ Takipte</span>' : `<button class="btn2" style="flex:1" onclick="KXS.followAs(${info},'other');this.outerHTML='<span class=&quot;btn2&quot; style=&quot;flex:1;cursor:default&quot;>✓ Takipte</span>'">+ Takip et</button>`}<a class="btn" style="flex:1" href="#/compare?a=${me}&b=${opp}">Tam karşılaştırma</a></div>
      </section>`;
  }
  async function rakip(me, opp) {
    const s = ++seq; me = +me; opp = +opp;
    set(K.skelCard(6));
    let h; try { h = await rakipBody(me, opp); } catch (e) { if (live(s)) set(K.errBox('Rakip verisi alınamadı.', 'route()')); return; }
    if (!live(s)) return;
    set(`<div style="max-width:560px;margin:0 auto;display:flex;flex-direction:column;gap:14px;width:100%"><a class="crumb" href="javascript:history.back()">← Geri</a>${h}</div>`);
  }
  // from lists: bottom sheet on mobile, side panel from 600px; the page underneath stays
  let rkTok = 0;
  function rakipOpen(me, opp) {
    const t = ++rkTok, top = `<div style="display:flex;justify-content:space-between;align-items:center"><span class="lbl">RAKİP KARTI</span><button type="button" class="icbtn" onclick="KX.closeSheet()" aria-label="Kapat">✕</button></div>`;
    K.sheet(top + K.skelCard(5), { side: true, label: 'Rakip kartı' });
    const fill = h => { const el = document.querySelector('#kxLayer .sheet'); if (el && t === rkTok) el.innerHTML = '<div class="grab"><span></span></div>' + top + h; };
    rakipBody(+me, +opp, true).then(fill, () => fill(K.errBox('Rakip verisi alınamadı.', `KXS.rakipOpen(${+me},${+opp})`)));
    return false;
  }

  // ---------- Yardım (sözlük) ----------
  function yardim(q) {
    ++seq;
    const S = [
      ['seviye', 'Yaşına göre seviye', 'EN ÖNEMLİ SAYI', 'Aynı cinsiyetten, ±6 ay içinde doğmuş ve son 1 yılda maç yapmış oyuncular arasındaki yerini gösterir. Havuzda yeterli oyuncu yoksa gösterilmez.', 'Örnek: %93 → yaşıtlarının %93\'ünden iyi.'],
      ['elo', 'Elo', '', 'Kimi yendiğine göre seviye. Güçlü rakibi yenmek çok, zayıf rakibe kaybetmek çok puan değiştirir. Çocuklar büyüdükçe Elo yılda yaklaşık 120 puan kendiliğinden artar; bu yüzden yaşına göre seviye ile birlikte okuyun. Ekranda gösterilen Elo yaşa göre düzeltilmiş değerdir.', ''],
      ['klasman', 'Klasman puanı', '', 'Resmi İ-KORT listesi. Katılım ve ulaşılan tura göre birikir; kimi yendiğini göstermez. Yalnızca 12 ve 14 yaş listeleri vardır. Kortex\'teki sıra bu listeden hesaplanır ve “hesaplanan, resmi değil” diye etiketlenir.', 'Puan yüksek ama Elo düşükse çok turnuva oynamış; tersi ise seviyesi puanına henüz yansımamış olabilir.'],
      ['olasilik', 'Kazanma olasılığı', '', 'Maç başındaki Elo farkından hesaplanır. %45: on benzer maçtan yaklaşık dördünü ya da beşini kazanmak. Tek maç için kesinlik değildir.', ''],
      ['guven', 'Güven etiketleri', '', '<b>Yüksek</b> 30+ maç, aktif · <b>Orta</b> 10–29 maç · <b>Düşük</b> 5–9 maç ya da uzun ara · <b>Yetersiz</b> 5\'ten az: oran gösterilmez.', ''],
      ['beklenen', 'Beklenen ve gerçek', '', 'Her maçın maç öncesi kazanma olasılıkları toplanır (beklenen galibiyet) ve gerçek galibiyetle karşılaştırılır. Beklenenden çok kazanmak, seviyenin henüz Elo\'ya yansımadığını gösterebilir.', ''],
      ['surpriz', 'Sürpriz galibiyet', '', 'Maç başında en az 50 Elo güçlü rakibe karşı kazanılan maç.', ''],
      ['uzayan', 'Uzayan ve net maçlar', '', 'Uzayan: üçüncü set, süper tie-break ya da 1 oyun farkla biten set. Net: iki sette de en az 3 oyun fark. Skor özelliğidir; karakter yorumu değildir.', ''],
      ['gelecek', 'GELECEK · NOT NOW', '', 'Çizgili şeritle işaretlenen ekranlar henüz doğrulanmamış veri ya da karar gerektirir; içlerindeki örnek değerler “temsili” diye etiketlenir.', ''],
    ];
    set(`<div class="cols"><nav class="c-side d-only" aria-label="Sözlük" style="flex:0 0 220px;position:sticky;top:24px"><span class="lbl">SÖZLÜK</span>${S.map(([k, t]) => `<a href="#/yardim?k=${k}" style="padding:6px 0;font-weight:600;font-size:14px">${t}</a>`).join('')}</nav>
      <div class="c-main">${header('', 'Bu sayılar ne demek?', 'Kortex yalnızca resmi maç sonuçlarını kullanır. Vuruş, teknik ya da oyun stili hakkında yorum yapmaz.')}
      ${S.map(([k, t, e, b, x]) => `<section class="card p24 ${k === 'seviye' ? 'dark' : ''}" id="y-${k}" style="gap:8px">${e ? `<span class="lbl" style="color:var(--lime)">${e}</span>` : ''}<h2 class="h2">${t}</h2><p style="margin:0;font-size:15px;line-height:1.6">${b}</p>${x ? `<p class="small" style="margin:0;opacity:.8">${x}</p>` : ''}</section>`).join('')}</div></div>`);
    if (q && q.k) setTimeout(() => { const el = document.getElementById('y-' + q.k); if (el) el.scrollIntoView({ block: 'start' }); }, 30);
  }

  // ---------- Ayarlar ----------
  function ayarlar() {
    ++seq;
    const mine = K.store.get(K.store.mine), th = localStorage.getItem('tennos-theme-mode') || (document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light');
    set(`<div style="max-width:720px;display:flex;flex-direction:column;gap:16px">${header('', 'Ayarlar', '')}
      <section class="card p24" style="gap:10px"><span class="lbl">BENİM OYUNCUM</span>${mine ? `<div style="display:flex;gap:12px;align-items:center">${K.av(mine.name, true, 'lg')}<div style="flex:1"><b>${esc(mine.name)}</b><div class="small muted">${[mine.by, mine.club].filter(Boolean).map(esc).join(' · ')}</div></div><button class="btn2 sm" onclick="KX.switcher()">Değiştir</button></div>` : '<a class="btn-acc" href="#/">Oyuncunuzu seçin</a>'}</section>
      <section class="card p24" style="gap:10px"><span class="lbl">GÖRÜNÜM</span>${K.seg([['light', 'Açık'], ['dark', 'Koyu'], ['system', 'Sistem']], th, 'KXS.setTheme', 'full')}</section>
      <section class="card p24" style="gap:10px"><span class="lbl">TAKİP LİSTESİ · ${K.store.follows.length} OYUNCU</span><p class="small t2" style="margin:0">Yalnızca bu cihazda saklanır. Başka cihaza kısa bir kodla taşıyın.</p>
        <div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn2 sm" onclick="KXS.copyCode()">Kodu kopyala</button><button class="btn2 sm" onclick="KXS.codeSheet()">Kod gir</button><button class="btn-danger sm" onclick="KXS.clearAsk()">Listeyi temizle…</button></div></section>
      <section class="card p24" style="gap:8px"><span class="lbl">GİZLİLİK VE VERİ</span><p class="small t2" style="margin:0">Hesap yok, çerez yok. Ekranda yalnızca doğum yılı gösterilir.</p><p class="small t2" style="margin:0">Kaynak: İ-KORT resmi sonuçları · son güncelleme ${M.dlong(K.today())}</p><a href="#/yardim" style="font-size:13px;font-weight:600">Yardım ve sözlük →</a></section>
      <section class="card dash" style="gap:6px"><div class="hd"><h2 class="h2">Bildirimler</h2><span class="faz">NOT NOW</span></div><p class="small t2" style="margin:0">Bildirimler hesap ve gizlilik kararı gerektirir. Şimdilik değişiklikler “Son ziyaretinizden beri” bölümünde. <a href="#/bildirimler">Gelecek tasarım →</a></p></section></div>`);
  }
  function setTheme(m) {
    try { localStorage.setItem('tennos-theme-mode', m); } catch (e) { }
    const t = m === 'system' ? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light') : m;
    window.setTheme(t); ayarlar();
  }
  function clearAsk() {
    K.sheet(`<h2 class="h2">Takip listesi temizlensin mi?</h2><p class="small t2">${K.store.follows.length} oyuncu ve “benim oyuncum” seçimi bu cihazdan silinir. Geri almak için önce kodu kopyalayabilirsiniz.</p>
      <div style="display:flex;gap:8px"><button class="btn2" style="flex:1" onclick="KX.closeSheet()">Vazgeç</button><button class="btn" style="flex:1;background:var(--bad)" onclick="KX.store.clear();KX.closeSheet();KX.toast('Takip listesi temizlendi');KXS.ayarlar()">Temizle</button></div>`, { label: 'Listeyi temizle' });
  }

  // ---------- Raporlar: Aile (aylık) · Takım (FAZ 4) — print-ready ----------
  async function rapor(kind, id) {
    const s = ++seq;
    if (kind === 'takim') return raporTakim(s);
    id = +(id || K.store.mine);
    if (!id) { set(K.empty('Oyuncu seçilmedi', 'Aile raporu seçtiğiniz oyuncu için hazırlanır.', '<a class="btn-acc" href="#/">Oyuncunuzu seçin</a>')); return; }
    set(K.skelCard(8));
    let d; try { d = await K.player(id); } catch (e) { if (live(s)) set(K.errBox('Rapor verisi alınamadı.', 'route()')); return; }
    if (!live(s)) return;
    const from = d.today - 30, P = d.G.filter(g => g.d > from), w = P.filter(g => g.won).length;
    const elo0 = M.ratingAt(d.G, from), kl = klasmanOf(d);
    const kRows = kl ? (d.p.klasmanHistory || []).filter(r => r.type === kl.type).map(r => ({ d: kwDay(r.year, r.week), v: r.puan })) : [];
    const k0 = kRows.filter(r => r.d <= from).pop();
    const vs = K.store.visit(id), snap = vs && vs.snapPrev;
    const tours = new Set(P.map(g => g.tid)).size, up = P.filter(g => g.upset);
    const first = esc(d.name.split(' ')[0]);
    const fd = x => M.dlong(x).replace(/ \d{4}$/, '');
    set(`<div class="report" style="max-width:794px;margin:0 auto;background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:40px;display:flex;flex-direction:column;gap:22px">
      <div style="display:flex;justify-content:space-between;align-items:center"><span style="font-family:var(--f-disp);font-weight:700;letter-spacing:.14em">KORTEX</span><span class="small muted">Aylık gelişim raporu · ${fd(from)} – ${M.dlong(d.today)}</span></div>
      <div><h1 class="h1">${esc(d.name)}</h1><div class="sub">${esc(d.club)} · ${d.by || ''} · ${d.ag ? d.ag + ' yaş ' + (d.gender === 'Kadın' ? 'kızlar' : 'erkekler') : ''} · İ-KORT verisi ${M.dlong(d.today)}</div></div>
      <h2 class="h2">Şu anki durum</h2>
      <div style="display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px">
        <div class="inset"><span class="lbl">YAŞINA GÖRE</span><div class="kpi" style="font-size:26px">${M.pctTR(d.r.adj_pct)}</div><span class="small muted">${M.intTR(d.r.adj_n)} yaşıt · ${K.confOf(d.r.matches, d.r.rating_rd).label.toLocaleLowerCase('tr')}</span></div>
        <div class="inset"><span class="lbl">ELO</span><div class="kpi" style="font-size:26px">${M.intTR(d.adj)}</div><span class="small muted">kariyer zirvesi ${M.intTR(Math.max(d.r.peak_rating || 0, d.adj))}</span></div>
        <div class="inset"><span class="lbl">KLASMAN${kl && kl.short ? ' ' + kl.short : ''}</span><div class="kpi" style="font-size:26px">${kl ? M.intTR(kl.puan) : '—'}</div><span class="small muted kxKr">${kl ? 'puan' : 'liste yok'}</span></div>
        <div class="inset"><span class="lbl">BU DÖNEM</span><div class="kpi" style="font-size:26px">${w}G ${P.length - w}M</div><span class="small muted">${P.length} maç · ${tours} turnuva</span></div></div>
      <h2 class="h2">Önceki aydan beri</h2>
      <table class="t"><thead><tr><th>Ölçüt</th><th class="r">${fd(from)}</th><th class="r">${fd(d.today)}</th><th class="r">Değişim</th></tr></thead><tbody>
        <tr><td>Elo</td><td class="r num">${M.intTR(elo0)}</td><td class="r num">${M.intTR(d.adj)}</td><td class="r num ${K.deltaCls(Math.round(d.adj - (elo0 || d.adj)))}">${elo0 == null ? '—' : M.sgn(d.adj - elo0)}</td></tr>
        <tr><td>Yaşına göre seviye</td><td class="r num">${snap && snap.pct != null ? M.pctTR(snap.pct) : 'kayıt yok'}</td><td class="r num">${M.pctTR(d.r.adj_pct)}</td><td class="r">${snap && snap.pct != null ? M.sgn(d.r.adj_pct - snap.pct) : 'ilk rapor'}</td></tr>
        ${kl ? `<tr><td>Klasman puanı${kl.tagl ? ' · ' + kl.tagl : ''}</td><td class="r num">${k0 ? M.intTR(k0.v) : '—'}</td><td class="r num">${M.intTR(kl.puan)}</td><td class="r num">${k0 ? M.sgn(kl.puan - k0.v) : '—'}</td></tr>` : ''}</tbody></table>
      <h2 class="h2">Önemli sonuçlar</h2>
      <p style="margin:0;line-height:1.6">${up.length ? `${up.length === 1 ? 'Bir' : up.length} sürpriz galibiyet: ${up.map(g => `${esc(M.titleTR(g.oname))}'a ${esc(M.scoreTxt(g.score))} (maç öncesi olasılık %${Math.round(g.exp * 100)}, ${esc(K.tShort(g))})`).join('; ')}.` : 'Bu dönemde sürpriz galibiyet yok.'} ${P.length ? `Dönemde ${P.length} maçta beklenen ${M.decTR(P.reduce((a, g) => a + g.exp, 0))} galibiyete karşı ${w} galibiyet alındı.` : 'Bu dönemde maç yok.'}</p>
      <h2 class="h2">Dönemin maçları</h2>
      <table class="t"><thead><tr><th>Tarih</th><th>Turnuva · tur</th><th>Rakip</th><th>Skor</th><th class="c">Sonuç</th><th class="r">Elo</th></tr></thead><tbody>${P.slice().reverse().map(g => `<tr><td class="num">${M.dshort(g.date)}</td><td>${[esc(K.tShort(g)), esc(M.stageTR(g.stage))].filter(Boolean).join(' · ')}</td><td>${esc(M.titleTR(g.oname))} <span class="muted num">${g.orb != null ? Math.round(g.orb) : ''}</span></td><td class="num">${esc(M.scoreTxt(g.score))}</td><td class="c">${g.won ? 'G' : 'M'}</td><td class="r num">${M.sgn(g.delta)}</td></tr>`).join('') || '<tr><td colspan="6" class="muted">Maç yok.</td></tr>'}</tbody></table>
      <p class="small muted" style="margin:0">Bu rapor yalnızca resmi maç sonuçlarına dayanır; teknik ya da oyun stili yorumu içermez. Klasman sırası hesaplanandır, resmi değildir. Ekranda yalnızca doğum yılı gösterilir.</p>
      <div class="no-print" style="display:flex;gap:8px"><button class="btn" onclick="window.print()">Yazdır / PDF</button><a class="btn2" href="#/player/${id}/performans">Performans</a></div></div>`);
    fillKlasmanRank(d, kl);
  }
  async function raporTakim(s) {
    const T = K.store.follows.filter(f => f.role !== 'other');
    if (T.length < 2) { set(K.empty('Takım raporu için en az 2 takım oyuncusu gerekli', 'Takip listesinde oyuncuları “Takım arkadaşı” olarak işaretleyin.', '<a class="btn2" href="#/takip">Takip listesi</a>')); return; }
    set(K.skelCard(8));
    const R = (await loadFollows()).filter(x => !x.err && x.f.role !== 'other').sort((a, b) => b.d.adj - a.d.adj);
    if (!live(s)) return;
    const today = R[0].d.today, clubs = [...new Set(R.map(x => x.d.club))], bys = [...new Set(R.map(x => x.d.by))];
    const above = R.filter(x => x.w3.delta != null && x.w3.delta > M.drift(3) * 1.5), still = R.filter(x => x.w3.n >= 5 && x.w3.delta != null && x.w3.delta < 10);
    const nm = x => esc(x.d.name.split(' ')[0]);
    const ozet = `${R.length} oyuncudan ${above.length}'${above.length === 1 ? 'inin' : 'ünün'} Elo'su son 3 ayda yaş beklentisinin (~${M.drift(3)}) belirgin şekilde üstünde arttı${above.length ? ': ' + above.map(x => `${nm(x)} ${M.sgn(x.w3.delta)}`).join(', ') : ''}.${still.length ? ' ' + still.map(x => `${esc(x.d.name)}'ın Elo'su durağan (${M.sgn(x.w3.delta)})`).join('; ') + '.' : ''}`;
    set(`<div class="report" style="max-width:794px;margin:0 auto;background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:40px;display:flex;flex-direction:column;gap:20px">
      <div style="display:flex;justify-content:space-between;align-items:center"><span style="font-family:var(--f-disp);font-weight:700;letter-spacing:.14em">KORTEX · ANTRENÖR</span><span class="small muted">Takım raporu · ${M.dlong(today)} · FAZ 4</span></div>
      <div><h1 class="h1">${clubs.length === 1 ? esc(clubs[0]) : 'Takım'}${bys.length === 1 ? ' · ' + bys[0] + ' doğumlular' : ''}</h1><div class="sub">${R.length} oyuncu · son 3 ay · İ-KORT verisi</div></div>
      <h2 class="h2">Özet</h2><p style="margin:0;line-height:1.6">${ozet}</p>
      <h2 class="h2">Oyuncular</h2>
      <table class="t"><thead><tr><th>Oyuncu</th><th class="r">Doğum</th><th class="r">Elo</th><th class="r">3 ay Δ</th><th class="r">Yaşına göre</th><th class="r">Son 10</th><th class="r">Klasman</th><th>Not</th></tr></thead><tbody>
        ${R.map(x => `<tr><td><b>${esc(x.d.name)}</b></td><td class="r num">${x.d.by || ''}</td><td class="r num">${M.intTR(x.d.adj)}</td><td class="r num">${M.sgn(x.w3.delta)}</td><td class="r num">${M.pctTR(x.d.r.adj_pct)}</td><td class="r num">${x.fm.w}–${x.fm.l}</td><td class="r num">${x.kl ? M.intTR(x.kl.puan) : '—'}</td><td class="small">${still.includes(x) ? `Elo durağan · son 10: ${x.fm.w}G ${x.fm.l}M` : ''}</td></tr>`).join('')}</tbody></table>
      ${bys.length === 1 ? '<p class="small muted" style="margin:0">Hepsi aynı doğum yılında: yaşına göre seviye doğrudan karşılaştırılabilir.</p>' : ''}
      <h2 class="h2">Oyuncu notları</h2>
      ${R.map(x => { const W12 = M.windowStats(x.d.G, 12, x.d.today, x.d.adj); return `<p style="margin:0;line-height:1.55"><b>${esc(x.d.name)}:</b> yaşına göre ${M.pctTR(x.d.r.adj_pct)}, 12 ayda ${W12.w}G ${W12.l}M, Elo ${M.sgn(W12.delta)}; kendinden güçlülere ${W12.bands.g[0]}–${W12.bands.g[1]}.</p>`; }).join('')}
      <p class="small muted" style="margin:0">Yalnızca resmi maç sonuçlarına dayanır; uyarılar ölçülebilir değişimdir, neden yorumu içermez.</p>
      <div class="no-print"><button class="btn" onclick="window.print()">Yazdır / PDF</button></div></div>`);
  }

  // ---------- Oyuncular: season insights above the list (moved from the old home page) ----------
  async function insights() {
    const el = app(); if (!el) return;
    let ins; try { ins = await api('/homeInsights'); } catch (e) { return; }
    if (!ins || !ins.season || !/^#\/rankings/.test(location.hash)) return;
    const r = ins.records || {}, S = ins.season;
    const pl = (p, v) => p ? `<a href="#/player/${p.player_id}" class="prow" style="color:inherit;text-decoration:none"><span>${esc(M.titleTR(p.name))}</span><b class="num">${v}</b></a>` : '';
    const html = `<details class="card" style="margin-bottom:16px" ${sessionStorage.getItem('kxIns') === '0' ? '' : 'open'} ontoggle="sessionStorage.setItem('kxIns',this.open?'1':'0')">
      <summary style="cursor:pointer;font-family:var(--f-disp);font-weight:600;font-size:18px">${S.year} sezonu öne çıkanlar</summary>
      <div class="grid-auto" style="margin-top:12px">
        ${K.tile({ label: 'MAÇ', value: M.intTR(S.matches), meaning: `${M.intTR(S.tournaments)} turnuva · en yoğun ay ${esc(S.busiestMonth)}` })}
        <div class="tile"><span class="lbl">REKORLAR</span>${pl(r.peak, M.intTR(r.peak && r.peak.v))}${pl(r.mostMatches, (r.mostMatches && r.mostMatches.v) + ' maç')}${pl(r.bestPct, r.bestPct ? `${r.bestPct.wins}–${r.bestPct.losses}` : '')}</div>
        <div class="tile"><span class="lbl">EN GENÇ YETENEKLER</span>${(ins.youngTalents || []).slice(0, 3).map(p => pl(p, `${p.birth_year} · ${M.intTR(p.adj_rating || p.rating)}`)).join('')}</div>
        <div class="tile"><span class="lbl">KULÜP GÜCÜ · GALİBİYET %</span>${(ins.topClubs || []).slice(0, 3).map(c => `<a href="#/club/${c.club_id}" class="prow" style="color:inherit;text-decoration:none"><span>${esc(K.clubName(c.club_name).slice(0, 26))}</span><b class="num">%${Math.round(c.pct)}</b></a>`).join('')}</div>
      </div></details>`;
    el.insertAdjacentHTML('afterbegin', html);
  }

  // ---------- GELECEK: Sıralama simülatörü (F-304, 12 yaş) ----------
  // TTF Performans Genel Klasman Sistemi, 12 yaş, elemeden giriş: [eleme puanı, [[tur, eleme, tur puanı]]].
  // Checked against the 2026 KLASMAN_12 weekly lists (design/reference gen_sim2). 14 yaş not verified.
  const SIM12 = {
    'Kat.1': [2, [['Elemede elenir', 0, 0], ['Ana tablo 1. tur', 2, 0], ['Son 16', 2, 9], ['Çeyrek final', 2, 13], ['Yarı final', 2, 21], ['Final', 2, 28], ['Şampiyon', 2, 34]]],
    'Kat.2': [1, [['Elemede elenir', 0, 0], ['Ana tablo 1. tur', 1, 0], ['Son 16', 1, 6], ['Çeyrek final', 1, 8], ['Yarı final', 1, 13], ['Final', 1, 21], ['Şampiyon', 1, 25]]],
  };
  const SIM_WE = [[13, 11, 9, 7], [12, 10, 8, 6], [11, 9, 7, 5], [10, 8, 6, 4], [9, 7, 5, 3], [8, 6, 4, 2], [7, 5, 3, 1], [0, 0, 0, 0]];
  const SIM_SLOTS = 6;
  const dsd = day => M.dlong(day).replace(/ \d{4}$/, '');
  const simNew = M.simNew, simDetail = M.simDetail;
  async function simFetch(id) {
    const local = location.hostname === 'localhost' || location.hostname === '127.0.0.1';
    const r = await fetch(local ? `/api/ikort/${id}/klasman` : `${AI_PROXY_URL}/ikort/${id}/klasman`);
    const j = await r.json(); if (j.error) throw new Error(j.error); return j;
  }
  async function simulator(q) {
    const s = ++seq; q = q || {};
    const id = +(q.id || K.store.mine), hedef = +(q.h || 200);
    const band = K.future('F-304', 'Kullanıma sunulmadı. Puan tablosu ve sayma kuralı (son 52 haftada en iyi 6 tekler sonucu) 2026 talimatından; açılış için listelerin ≥%95\'inin yeniden üretilmesi ve sahip onayı bekleniyor. Tahmini sıra, son haftanın gerçek klasman listesinden hesaplanır.');
    if (!id) { set(band + K.empty('Oyuncu seçilmedi', 'Simülatör seçtiğiniz oyuncunun klasman puanıyla çalışır.', '<a class="btn-acc" href="#/">Oyuncunuzu seçin</a>')); return; }
    set(band + K.skelCard(8));
    let d; try { d = await K.player(id); } catch (e) { if (live(s)) set(band + K.errBox('Oyuncu verisi alınamadı.', 'route()')); return; }
    if (!live(s)) return;
    const kl = klasmanOf(d), first = esc(d.name.split(' ')[0]);
    const hd = header(`${esc(d.name.toLocaleUpperCase('tr'))} · KLASMAN ${kl && kl.tag ? kl.tag : '12 YAŞ'}`, 'Sıralama simülatörü', '');
    if (!kl) { set(band + hd + K.empty('Klasman puanı yok', `${first} için 12 yaş klasman listesinde puan bulunmuyor.`)); return; }
    if (kl.type !== 'KLASMAN_12') { set(band + hd + K.empty('Tablo doğrulanmadı', kl.genel ? 'Simülatör şimdilik yalnızca 12 yaş klasman listesi için çalışır; bu oyuncunun puanı genel klasmanda.' : '14 yaş puan tablosu henüz yayınlanan listelerle doğrulanmadı; simülatör şimdilik yalnızca 12 yaş için çalışır.')); return; }
    let det = null; try { det = simDetail(await simFetch(id)); } catch (e) { det = null; }
    if (!live(s)) return;
    const C = det ? det.filter(x => x.counted) : null, cPts = C ? C.map(x => x.pts) : [];
    const sumC = cPts.reduce((a, b) => a + b, 0), exact = C && sumC === kl.puan;
    const base = kl.puan, lo = C && C.length >= SIM_SLOTS ? Math.min(...cPts) : 0;
    const exp = C && C.length ? C.slice().sort((a, b) => a.day - b.day)[0] : null, expDay = exp ? exp.day + 364 : null;
    const rows = {}; Object.entries(SIM12).forEach(([k, [, L]]) => { rows[k] = L.map(([n, e, t]) => { const np = C ? simNew(base, cPts, e + t) : base + e + t; return { n, e, t, np, g: np - base }; }); });
    const uniq = [...new Set(Object.values(rows).flat().map(r => r.np).concat(base))];
    const ranks = {}; await Promise.all(uniq.map(async v => { const r = await K.klasmanRank(kl.type, kl.year, kl.week, d.gender, v); ranks[v] = r && r.rank ? r : null; }));
    if (!live(s)) return;
    const rk = v => ranks[v] ? '#' + M.intTR(ranks[v].rank) : '—', tot = (ranks[base] || {}).total;
    const need = k => { const r = rows[k].find(r => ranks[r.np] && ranks[r.np].rank <= hedef); return r ? r.n : null; };
    const n1 = need('Kat.1'), n2 = need('Kat.2');
    const tbl = k => `<section class="card p24" style="gap:10px"><div class="hd"><h2 class="h2">${k} · elemeden giriş</h2><span class="small muted">eleme puanı ${SIM12[k][0]}</span></div>
      <div class="tbl-wrap"><table class="t"><thead><tr><th>Ulaşılan tur</th><th class="r">Eleme + tur</th><th class="r">Net artış</th><th class="r">Yeni puan</th><th class="r">Tahmini sıra</th></tr></thead><tbody>
      ${rows[k].map(r => `<tr${r.n === need(k) ? ' style="background:var(--lime-soft,#FBFDF2)"' : ''}><td><b>${r.n}</b></td><td class="r num muted">${r.e}+${r.t}</td><td class="r num">${r.g ? '+' + r.g : '0'}</td><td class="r num"><b>${r.np}</b></td><td class="r num">${rk(r.np)}</td></tr>`).join('')}</tbody></table></div>
      <span class="small t2">${need(k) ? `İlk ${hedef} için en az <b>${need(k)}</b>.` : `Bu kademede ilk ${hedef}'e tek turnuvayla ulaşılmıyor${ranks[base] ? '' : ' (sıra hesaplanamadı)'}.`}</span></section>`;
    const hist = C ? `<section class="card p24" style="gap:10px"><div class="hd"><h2 class="h2">Doğrulama: ${base} puan nereden geldi</h2><span class="cpill ${exact ? 'yuksek' : 'dusuk'}">${exact ? 'birebir' : 'fark var · ' + sumC}</span></div>
        <div class="tbl-wrap"><table class="t"><thead><tr><th>Hafta</th><th>Turnuva</th><th>Kademe</th><th class="r">Puan</th></tr></thead><tbody>
        ${C.slice().sort((a, b) => a.day - b.day).map(x => `<tr><td class="num muted">${x.day ? dsd(x.day) : ''} ${x.wk ? '· Hf ' + +x.wk : ''}</td><td>${esc(x.name.replace(/^12 Yaş /, ''))}</td><td>${esc(x.kat)}</td><td class="r num"><b>+${x.pts}</b></td></tr>`).join('')}
        <tr><td colspan="3"><b>Toplam · sayılan sonuçlar</b></td><td class="r num"><b>${sumC}</b></td></tr></tbody></table></div>
        <span class="small muted">${det.length - C.length} sonuç sayılmadı (0 puan ya da en iyi ${SIM_SLOTS}'nın dışında). Kaynak: İ-KORT “Klasman Puan Detayları”.</span></section>`
      : `<section class="card p24">${K.errBox('İ-KORT puan detayı alınamadı; en düşük sayılan sonuç bilinmediği için net artış üst sınır olarak gösteriliyor.', 'route()')}</section>`;
    const slots = C ? `<section class="card p24" style="gap:12px"><div class="hd"><h2 class="h2">Sayılan sonuçlar · ${SIM_SLOTS} hakkın ${Math.min(C.length, SIM_SLOTS)}'${[1, 2, 7, 8].includes(Math.min(C.length, SIM_SLOTS) % 10) ? 'i' : 'sı'} dolu</h2><span class="small muted">son 52 hafta</span></div>
        <div class="grid-auto">${C.slice().sort((a, b) => b.pts - a.pts).map((x, i) => { const ex = exp && x === exp; return `<div class="inset" style="${ex ? 'border:1.5px solid var(--warn,#C2410C)' : 'background:var(--fill);color:var(--fill-txt)'}"><span class="lbl" style="color:${ex ? 'var(--warn,#C2410C)' : '#9AA7B8'}">${i + 1} · ${esc(/Haftasonu/i.test(x.kat) ? 'HAFTA SONU' : x.kat.toLocaleUpperCase('tr'))}</span><div class="kpi" style="font-size:24px;color:${ex ? 'var(--warn,#C2410C)' : 'var(--lime)'}">${x.pts}</div><span class="small">${ex ? 'ilk silinecek' : 'Hf ' + +x.wk}</span></div>`; }).join('')}</div>
        <p class="small t2" style="margin:0">Her turnuva, hafta sonu dahil, ayrı bir hak sayılır ve en yüksek ${SIM_SLOTS} sonuç toplanır. ${C.length >= SIM_SLOTS ? `Sıradaki sonuç en düşük olanın (${lo}) yerine girer.` : `Boş hak olduğu için yeni sonuç doğrudan eklenir.`}</p></section>` : '';
    set(`${band}<div class="page-hd">${hd}<div style="display:flex;gap:8px;align-items:center">${K.seg([[50, 'İlk 50'], [100, 'İlk 100'], [200, 'İlk 200']], hedef, 'KXS.simH')}</div></div>
      <div class="grid-auto">
        ${K.tile({ label: `ŞU AN · ${kl.year}/${kl.week}`, value: base + ' puan', meaning: ranks[base] ? `#${M.intTR(ranks[base].rank)} / ${M.intTR(tot)} (hesaplanan)` : 'sıra hesaplanamadı' })}
        ${K.tile({ label: 'SİLİNECEK PUAN', value: exp ? '−' + exp.pts : '—', meaning: exp ? `${M.dlong(expDay)} civarı · ${esc(exp.name.replace(/^12 Yaş /, ''))}; yeni sonuç gelmezse puan ${base - exp.pts}'a iner` : 'puan detayı yok' })}
        <div class="tile" style="background:var(--fill);color:var(--fill-txt)"><span class="lbl" style="color:#9AA7B8">İLK ${hedef} İÇİN EN AZ</span><div class="kpi" style="color:var(--lime)">${n1 || n2 || '—'}</div><span class="small" style="color:#D5DCE5">${n1 && n2 && n1 !== n2 ? `Kat.1'de ${n1}, Kat.2'de ${n2}` : n1 || n2 ? 'elemeden gelerek' : 'tek turnuvayla ulaşılmıyor'}</span></div>
        ${K.tile({ label: 'SAYILAN SONUÇ', value: C ? `${Math.min(C.length, SIM_SLOTS)} / ${SIM_SLOTS}` : '—', meaning: C ? (C.length >= SIM_SLOTS ? `en düşük sayılan ${lo} puan` : 'boş hak var') : 'puan detayı yok' })}
      </div>
      <div class="grid-wide">${tbl('Kat.1')}${tbl('Kat.2')}</div>
      <p class="small muted" style="margin:0">Elemeden gelen oyuncu eleme puanının üstüne tur puanını alır; ana tabloda ilk maçını kaybederse tur puanı 0'dır. Diğer oyuncuların puanları sabit varsayılır; sıra ${first}'in cinsiyetindeki ${kl.year}/${kl.week} listesinden hesaplanır, resmi değildir.</p>
      <div class="grid-wide">
        <section class="card p24" style="gap:10px"><div class="hd"><h2 class="h2">Hafta sonu turnuvası puanları</h2><span class="small muted">sıra × grup</span></div>
          <div class="tbl-wrap"><table class="t"><thead><tr><th>Sıra</th><th class="r">Grup 1</th><th class="r">Grup 2</th><th class="r">Grup 3</th><th class="r">Grup 4+</th></tr></thead><tbody>${SIM_WE.map((r, i) => `<tr><td class="num"><b>${i + 1}.</b></td>${r.map(x => `<td class="r num">${x}</td>`).join('')}</tr>`).join('')}</tbody></table></div></section>
        ${hist}</div>
      ${slots}
      <section class="card dash" style="gap:8px"><h2 class="h2" style="font-size:17px">Açılış koşulları</h2><p class="small t2" style="margin:0;line-height:1.7">✓ Kademe ve tura göre puan tablosu (2026 listeleriyle doğrulandı) · ✓ 52 hafta sonra silinme · ✓ En iyi 6 tekler sonucu, her hafta sonu ayrı hak · ○ Yayınlanan listelerin ≥%95'inin yeniden üretilmesi · ○ Sahip onayı · ○ 14 yaş tablosu</p>
        <span class="small muted">Kaynaklar: TTF Performans Genel Klasman Sistemi (tur puanları) · TTF 2026 Ulusal Müsabakaları Puan Talimatı, Madde 9 (sayma kuralları).</span></section>`);
  }
  function simH(h) { const q = new URLSearchParams(location.hash.split('?')[1] || ''); q.set('h', h); location.hash = '#/simulator?' + q; }

  // ---------- GELECEK: Bildirimler (F-503) — built from real followed-player data, shown as preview ----------
  async function bildirimler() {
    const s = ++seq;
    const band = K.future('F-503', 'Kullanıma sunulmadı. Hesap veya iletişim bilgisi, bir gönderici ve gizlilik incelemesi gerektirir. Bugün değişiklikler “Son ziyaretinizden beri” bölümünde görünür.');
    const hd = header('', 'Bildirimler', 'Önizleme: takip ettiğiniz oyuncuların son 7 gündeki gerçek sonuçlarından üretilir.');
    if (!K.store.follows.length) { set(band + hd + K.empty('Takip ettiğiniz oyuncu yok', 'Bildirimler yalnızca takip ettiğiniz oyuncular için hazırlanır.', '<a class="btn2" href="#/takip">Takip listesi</a>')); return; }
    set(band + hd + K.skelCard(5));
    const R = await loadFollows(); if (!live(s)) return;
    const today = (R.find(x => !x.err) || {}).d ? R.find(x => !x.err).d.today : K.today();
    const N = [];
    R.filter(x => !x.err).forEach(x => {
      const G = x.d.G.filter(g => g.d > today - 7); if (!G.length) return;
      const byT = {}; G.forEach(g => (byT[g.tid] = byT[g.tid] || []).push(g));
      Object.values(byT).forEach(L => { const w = L.filter(g => g.won).length, up = L.filter(g => g.upset).length, dl = L.reduce((a, g) => a + (g.delta || 0), 0);
        N.push({ d: L[L.length - 1].d, who: x.d.name, mine: x.f.role === 'mine', t: `${esc(x.d.name.split(' ')[0])}: ${esc(K.tShort(L[0]))} sonuçları işlendi`, s: `${L.length} maç · ${w}G ${L.length - w}M · Elo ${M.sgn(dl)}${up ? ` · ${up} sürpriz` : ''}`, h: `#/player/${x.d.id}/maclar` }); });
    });
    N.sort((a, b) => b.d - a.d);
    set(`${band}${hd}<div style="max-width:640px;display:flex;flex-direction:column;gap:10px">
      ${N.length ? N.map(n => `<a class="card" href="${n.h}" style="flex-direction:row;align-items:center;gap:12px;padding:14px;text-decoration:none;color:inherit">${K.av(n.who, n.mine)}<div style="flex:1;min-width:0"><b>${n.t}</b><div class="small muted">${n.s}</div></div><span class="small muted num">${dsd(n.d)}</span></a>`).join('') : K.empty('Bu hafta bildirim yok', 'Takip ettiğiniz oyuncuların son 7 günde işlenmiş maçı yok.')}
      <div class="card dash" style="gap:4px"><b>Örnek: açık turnuva kaydı kapanıyor</b><span class="small muted">Temsili · açık turnuva verisi geldiğinde görünür</span></div>
      <p class="small muted" style="margin:0">Bildirimler yalnızca takip ettiğiniz oyuncular için; çocuklar hakkında herkese açık bildirim yoktur.</p></div>`);
  }

  // ---------- GELECEK: AI asistan (F-502) — answers are the real computed figures ----------
  async function asistan() {
    const s = ++seq, id = +K.store.mine;
    const band = K.future('F-502', 'Kullanıma sunulmadı. Önce kanıt etiketli profil yorumu (F-106) kanıtlanmalı; her yanıt hazır analiz fonksiyonlarını çağırır, serbest SQL yok.');
    if (!id) { set(band + header('', 'Kortex\'e sor', '') + K.empty('Oyuncu seçilmedi', 'Asistan seçtiğiniz oyuncu hakkında yanıt verir.', '<a class="btn-acc" href="#/">Oyuncunuzu seçin</a>')); return; }
    set(band + K.skelCard(5));
    let d; try { d = await K.player(id); } catch (e) { if (live(s)) set(band + K.errBox('Oyuncu verisi alınamadı.', 'route()')); return; }
    if (!live(s)) return;
    const f = esc(d.name.split(' ')[0]), W12 = M.windowStats(d.G, 12, d.today, d.adj), W3 = M.windowStats(d.G, 3, d.today, d.adj);
    const g12 = W12.bands.g, g3 = W3.bands.g, n3 = g3[0] + g3[1];
    const cl = d.G.filter(g => g.close && g.d > d.today - 365), clw = cl.filter(g => g.won).length;
    const q = t => `<div style="align-self:flex-end;max-width:85%;background:var(--fill);color:var(--fill-txt);border-radius:14px 14px 4px 14px;padding:10px 14px">${t}</div>`;
    const a = (h, tags) => `<div class="card" style="max-width:92%;gap:8px;padding:14px">${h}${tags ? `<div style="display:flex;gap:6px;flex-wrap:wrap">${tags.map(t => `<span class="chip">${t}</span>`).join('')}</div>` : ''}</div>`;
    set(`${band}${header(esc(d.name.toLocaleUpperCase('tr')), 'Kortex\'e sor', 'Önizleme: yanıtlardaki sayılar gerçek; soru-cevap akışı temsilidir.')}
      <div style="max-width:640px;display:flex;flex-direction:column;gap:12px">
        ${q(`${f} güçlü rakiplere karşı gelişiyor mu?`)}
        ${a(`${K.obs(`12 ayda kendinden ≥80 güçlü rakiplere ${g12[0]}–${g12[1]} (${g12[0] + g12[1]} maç). Son 3 ayda ${g3[0]}–${g3[1]} (${n3} maç).`)}${K.yorum(n3 ? `${n3 < 10 ? `${n3} maç küçük bir örneklem (${K.confOf(n3).label.toLocaleLowerCase('tr')}); ` : ''}son 3 aydaki oran ${g3[0] / n3 > (g12[0] / Math.max(1, g12[0] + g12[1])) ? '12 aylık orandan iyi' : '12 aylık orandan iyi değil'}.` : 'Son 3 ayda kendinden güçlü rakiple maç yok.')}`, ['rakip seviyesi · 12 ay', 'rakip seviyesi · 3 ay', '✓ sayılar hesaplandı'])}
        ${q('Forehand\'i zayıf mı?')}
        ${a(`<p style="margin:0">Kortex yalnızca maç sonuçlarını görür; vuruş veya teknik hakkında bilgi veremem. Bunun yerine uzayan maçlardaki sonuçlara bakabilirim.</p>`)}
        ${q('Uzayan maçlarda nasıl?')}
        ${a(K.obs(cl.length ? `Son 12 ayda uzayan ${cl.length} maçta ${clw}G ${cl.length - clw}M.` : 'Son 12 ayda uzayan maç yok.'), ['skor özelliği · 12 ay'])}
        <div style="display:flex;gap:8px"><input disabled placeholder="Soru (yakında)" style="flex:1;height:44px;border-radius:10px;border:1px solid var(--ctl);padding:0 12px;background:var(--surface)"><button class="btn" disabled>Sor</button></div></div>`);
  }

  // ---------- GELECEK: Sezon planı (F-305) — temsili ----------
  function sezon() {
    ++seq;
    const band = K.future('F-305', 'Kullanıma sunulmadı. Güvenilir bir İ-KORT takvim kaynağı gerekir. Aşağıdaki plan <b>temsilidir</b>: turnuva adları ve saha güçleri örnektir.');
    const P = [['Ocak', 'Örnek Kat.1', 'Hedef', '~1550'], ['Ocak', 'Örnek hafta sonu', 'Seçenek', '~1420'], ['Şubat', 'Örnek Kat.2 · üst yaş', 'Üst yaş', '~1700'], ['Mart', 'Örnek Kat.1', 'Hedef', '~1590'], ['Nisan', 'Örnek Kat.2', 'Seçenek', '~1530'], ['Haziran', 'Örnek şampiyona', 'Hedef', '~1680']];
    const mons = ['Ocak', 'Şubat', 'Mart', 'Nisan', 'Mayıs', 'Haziran'];
    set(`${band}${header('TEMSİLİ', 'Sezon planı', '')}
      <div class="grid-auto">${K.tile({ label: 'PLANLANAN', value: '6 turnuva', meaning: 'temsili' })}${K.tile({ label: 'GÜÇLÜ SAHA', value: '4 / 6', meaning: 'temsili · geçen yılki aynı turnuvadan tahmin' })}${K.tile({ label: 'YOĞUNLUK UYARISI', value: 'Ocak', meaning: 'temsili · üst üste hafta sonları' })}</div>
      <section class="card p24" style="gap:12px"><div style="display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:8px">${mons.map(m => `<div style="display:flex;flex-direction:column;gap:6px"><span class="lbl">${m.toLocaleUpperCase('tr')}</span>${P.filter(p => p[0] === m).map(p => `<div class="inset" style="${p[2] === 'Hedef' ? 'background:var(--fill);color:var(--fill-txt)' : 'border:1.5px dashed var(--ctl);background:transparent'}"><b class="small">${p[1]}</b><span class="small" style="opacity:.75">${p[2]} · saha ${p[3]}</span></div>`).join('')}</div>`).join('')}</div>
        <span class="small muted">■ Hedef ┅ Seçenek ┅ Üst yaş · Yalnızca rekabet takvimi; antrenman planı içermez.</span></section>`);
  }

  // ---------- GELECEK: Benzer gelişim yolları (F-209) + Zemine göre Elo (F-506) — temsili ----------
  function benzer(id) {
    ++seq;
    const band = K.future('F-209', 'Kullanıma sunulmadı. Yöntem doğrulanmadı: yalnızca doğum yılı kullanılabilir ve bırakan oyuncular kaybolur (hayatta kalma yanlılığı). Tahmin değildir. Aşağıdaki değerler <b>temsilidir</b>.');
    const B = [['Elo +150 ve üstü', 4], ['+50 ile +150 arası', 6], ['+50\'den az', 2], ['Maç vermeyi bıraktı', 2]];
    set(`${band}${header('TEMSİLİ', 'Benzer gelişim yolları', '12 ay önce bugünkü seviyeye benzer olan, aynı doğum yılından oyuncular: şimdi neredeler?')}
      <div class="cols"><div class="c-main"><section class="card p24" style="gap:10px"><h2 class="h2">Benzer başlangıç, farklı yollar</h2>
        <div style="height:180px;border-radius:12px;background:repeating-linear-gradient(135deg,var(--bg) 0 10px,transparent 10px 20px);display:flex;align-items:center;justify-content:center"><span class="small muted">Grafik yöntem doğrulanınca gösterilir</span></div>
        <span class="small muted">Gri çizgiler başka oyuncuların geçmişidir, bu oyuncunun geleceği değildir.</span></section></div>
      <div class="c-side"><section class="card p24" style="gap:8px"><h2 class="h2">14 benzer oyuncu, 12 ay sonra</h2><span class="small muted">temsili</span>${B.map(([l, n]) => `<div class="prow"><span>${l}</span><b class="num">${n}</b></div>`).join('')}<span class="small muted">Küçük havuz (n=14): düşük güven.</span></section></div></div>
      ${K.future('F-506', 'Kullanıma sunulmadı. Model kararı: yalnızca backtest test kaybını iyileştirirse.')}
      <section class="card dash" style="gap:8px"><h2 class="h2">Zemine göre Elo (araştırma)</h2><div class="grid-auto">${K.tile({ label: 'TOPRAK · TEMSİLİ', value: '—', meaning: 'model doğrulanırsa' })}${K.tile({ label: 'SERT · TEMSİLİ', value: '—', meaning: 'model doğrulanırsa' })}</div><span class="small muted">Şu an tek Elo kullanılır.</span>${id ? `<a href="#/seviye/${+id}" style="font-size:13px;font-weight:600">← Seviyemdekiler</a>` : ''}</section>`);
  }

  // ---------- placeholders (filled screen by screen) ----------

  window.KXS = {
    home, ilk, ilkSearch, followAs, setPer, toggleDigest, tinfo, tourList, klasmanOf, header, rangeTxt, tTitle, SURF, ymd, live: s => live(s), next: () => ++seq,
    seviye, rakip, rakipOpen, yardim, ayarlar, setTheme, clearAsk, rapor, insights, turnuvalar, turnuva, pickSheetT, compare, pickSheet, cmpSearch, maclar, mac, keepScroll, performans, perfPer, profil, prK, prMenu, statusTiles, fillKlasmanRank, takip, tkSel, tkFilter, tkMenu, redraw, copyCode, codeSheet, applyCode, addSheet, addSearch, addAs, takim, 
    simulator, simH, bildirimler, asistan, sezon, benzer,
  };
})();
