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
  function klasmanOf(d) {
    const rows = (d.p.klasmanHistory || []).filter(r => r.type === 'KLASMAN_12' || r.type === 'KLASMAN_14');
    if (!rows.length) return null;
    const want = d.ag >= 13 ? 'KLASMAN_14' : 'KLASMAN_12';
    const own = rows.filter(r => r.type === want);
    const last = (own.length ? own : rows)[(own.length ? own : rows).length - 1];
    return { type: last.type, ag: last.type === 'KLASMAN_14' ? 14 : 12, year: last.year, week: last.week, puan: last.puan };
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
    const klTile = kl ? K.tile({ label: `RESMİ KLASMAN · ${kl.ag} YAŞ`, value: M.intTR(kl.puan), unit: 'puan', meaning: `<span id="kxKr">Sıra <b class="num">…</b></span> <span class="calc">hesaplanan, resmi değil</span>` })
      : K.tile({ label: 'RESMİ KLASMAN', value: 'Liste yok', none: true, meaning: 'İ-KORT klasman listeleri yalnızca 12 ve 14 yaş için yayınlanıyor.' });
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
      <div class="tile" style="padding:12px;gap:4px"><span class="lbl">${kl ? 'KLASMAN · ' + kl.ag : 'KLASMAN'}</span><span class="kpi" style="font-size:22px">${kl ? M.intTR(kl.puan) + ' puan' : '—'}</span><span class="small muted" id="kxKrM">${kl ? '# … · hesaplanan' : 'liste yok'}</span></div>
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
    if (kl) K.klasmanRank(kl.type, kl.year, kl.week, d.gender, kl.puan).then(r => {
      const a = document.getElementById('kxKr'), b = document.getElementById('kxKrM');
      if (a) a.innerHTML = r && r.rank ? `Sıra <b class="num">#${r.rank}</b> / ${M.intTR(r.total)}` : 'Sıra —';
      if (b) b.textContent = r && r.rank ? `#${r.rank} · hesaplanan` : 'sıra — · hesaplanan';
    });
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
  function drawTakip() {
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
        <td class="r num">${kl ? M.intTR(kl.puan) : '—'}</td>
        <td class="r num">${last ? M.dshort(last.date) : '—'}</td>
        <td class="r"><button class="icbtn" aria-label="${esc(f.name)} seçenekleri" onclick="KXS.tkMenu(${f.id})">${K.icon('more', 18)}</button></td></tr>`;
    };
    const card = x => {
      if (x.err) return `<div class="card">${esc(x.f.name)} ${K.errBox('Veri alınamadı.', 'route()')}</div>`;
      const { f, d, w3, last } = x, on = tk.sel.includes(+f.id);
      return `<section class="card" style="gap:12px;${on ? 'border:2px solid var(--text)' : ''}">
        <div style="display:flex;gap:12px;align-items:center">${K.av(d.name, f.role === 'mine', 'lg')}
          <a href="#/player/${f.id}" style="flex:1;min-width:0;color:inherit;text-decoration:none"><div style="font-weight:700;font-size:17px">${esc(d.name)} ${roleTag(f.role)}</div><div class="small muted">${esc(d.club.split(' ')[0])} · ${d.by || ''}</div></a>
          <div style="text-align:right"><div class="kpi" style="font-size:22px">${M.intTR(d.adj)}</div><div class="small ${K.deltaCls(w3.delta)}" style="font-weight:600">${w3.delta == null ? '—' : (w3.delta >= 0 ? '▲ ' : '▼ ') + M.intTR(Math.abs(w3.delta)) + ' · 3 ay'}</div></div></div>
        <div style="display:flex;align-items:center;gap:10px;border-top:1px solid var(--hair);padding-top:12px">
          <span class="small t2" style="flex:1">Yaşına göre ${M.pctTR(d.r.adj_pct)} · son maç ${last ? M.dshort(last.date) : '—'}</span>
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

  // ---------- placeholders (filled screen by screen) ----------
  const soon = title => () => { ++seq; set(header('', esc(title), '') + K.empty('Hazırlanıyor', 'Bu ekran yeni tasarıma taşınıyor.')); };

  window.KXS = {
    home, ilk, ilkSearch, followAs, setPer, toggleDigest, tinfo, tourList, klasmanOf, header, rangeTxt, tTitle, SURF, ymd, live: s => live(s), next: () => ++seq,
    takip, tkSel, tkFilter, tkMenu, redraw, copyCode, codeSheet, applyCode, addSheet, addSearch, addAs, takim, seviye: soon('Seviyemdekiler'), mac: soon('Maç detayı'), rakip: soon('Rakip kartı'), yardim: soon('Yardım'),
    ayarlar: soon('Ayarlar'), rapor: soon('Rapor'), simulator: soon('Sıralama simülatörü'), bildirimler: soon('Bildirimler'), asistan: soon('AI asistan'),
    sezon: soon('Sezon planı'), benzer: soon('Benzer yollar'), performans: soon('Performans ve gelişim'), maclar: soon('Maçlar'),
  };
})();
