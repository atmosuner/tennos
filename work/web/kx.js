// Kortex shell, local store and shared components (design/kortex Bileşenler board).
// Screens live in kx-screens.js; metrics in metrics.js. Vanilla JS, no build step.
(function () {
  'use strict';
  const M = window.KxM;
  const esc = s => (s == null ? '' : String(s)).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const $ = s => document.querySelector(s);

  // ---------- icons (stroke 2, 24 grid; from the boards) ----------
  const I = {
    home: '<path d="M4 11l8-7 8 7v9H4z"/>',
    star: '<path d="M12 17l-5 3 1.5-5.5L4 10.5l5.7-.4L12 5l2.3 5.1 5.7.4-4.5 4L17 20z"/>',
    list: '<path d="M4 6h16M4 12h16M4 18h10"/>',
    cal: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16"/>',
    cmp: '<path d="M8 4v16M16 4v16M4 8h4M16 16h4"/>',
    bars: '<path d="M4 20V10M10 20V4M16 20v-7"/>',
    club: '<path d="M4 20V8l8-4 8 4v12M9 20v-6h6v6"/>',
    more: '<circle cx="5" cy="12" r="1.5"/><circle cx="12" cy="12" r="1.5"/><circle cx="19" cy="12" r="1.5"/>',
    help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 0 1 4.8 1c0 1.7-2.3 2-2.3 3.5M12 17h.01"/>',
    gear: '<circle cx="12" cy="12" r="3"/><path d="M19 12a7 7 0 0 0-.1-1.2l2-1.6-2-3.4-2.4 1a7 7 0 0 0-2-1.2L14 3h-4l-.5 2.6a7 7 0 0 0-2 1.2l-2.4-1-2 3.4 2 1.6a7 7 0 0 0 0 2.4l-2 1.6 2 3.4 2.4-1a7 7 0 0 0 2 1.2L10 21h4l.5-2.6a7 7 0 0 0 2-1.2l2.4 1 2-3.4-2-1.6c.1-.4.1-.8.1-1.2z"/>',
    down: '<path d="M7 10l5 5 5-5"/>',
    back: '<path d="M15 6l-6 6 6 6"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    search: '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4 4"/>',
    check: '<path d="M5 12l5 5 9-10"/>',
    x: '<path d="M6 6l12 12M18 6L6 18"/>',
    moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
    bell: '<path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4z"/><path d="M10 20h4"/>',
  };
  const icon = (n, sz = 18, sw = 2) => `<svg width="${sz}" height="${sz}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${sw}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${I[n] || ''}</svg>`;
  const LOGO = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#0E1A2B" stroke-width="2.6" stroke-linecap="round" aria-hidden="true"><path d="M5 3v18M5 12l9-9M5 12l9 9M14 12h6"/></svg>';

  // ---------- local store (F-102: on this device only, nothing sent to a server) ----------
  const KEY = 'kx-store-v1';
  let storageOk = true;
  function load() {
    try { return JSON.parse(localStorage.getItem(KEY) || 'null') || {}; } catch (e) { storageOk = false; return {}; }
  }
  let S = Object.assign({ follows: [], mine: null, snaps: {}, visits: {}, settings: {} }, load());
  function save() {
    try { localStorage.setItem(KEY, JSON.stringify(S)); storageOk = true; return true; }
    catch (e) { storageOk = false; toast('Takip listesi bu cihazda saklanamadı (tarayıcı depolaması kapalı).', null, 'err'); return false; }
  }
  const store = {
    get follows() { return S.follows; },
    get mine() { return S.mine; },
    get ok() { return storageOk; },
    // re-spell saved names once the İ/ı repair map is known (names saved before it stay wrong otherwise)
    renorm() { let ch = false; S.follows.forEach(f => { const n = M.titleTR(f.name); if (n && n !== f.name) { f.name = n; ch = true; } }); if (ch) save(); },
    isFollowed: id => S.follows.some(f => +f.id === +id),
    get: id => S.follows.find(f => +f.id === +id) || null,
    // f: {id,name,by,club,role:'mine'|'team'|'other'}
    follow(f, quiet) {
      if (store.isFollowed(f.id)) return;
      S.follows.push({ id: +f.id, name: f.name, by: f.by || null, club: f.club || '', role: f.role || 'other', at: Date.now() });
      if (f.role === 'mine' || !S.mine) S.mine = +f.id;
      if (save() && !quiet) toast(`${f.name} takip listesine eklendi`, () => store.unfollow(f.id, true));
      shell();
    },
    unfollow(id, quiet) {
      const f = store.get(id); if (!f) return;
      const i = S.follows.indexOf(f);
      S.follows.splice(i, 1);
      if (+S.mine === +id) S.mine = S.follows.length ? S.follows[0].id : null;
      if (save() && !quiet) toast(`${f.name} takipten çıkarıldı`, () => { S.follows.splice(i, 0, f); save(); shell(); rerender(); });
      shell(); rerender();
    },
    setMine(id) { const f = store.get(id); if (!f) return; S.follows.forEach(x => { if (x.role === 'mine') x.role = 'team'; }); f.role = 'mine'; S.mine = +id; save(); shell(); },
    setRole(id, role) { const f = store.get(id); if (f) { f.role = role; save(); } },
    // last-visit snapshot per player: {day, adj, pct, kp, n}
    snap: id => S.snaps[id] || null,
    putSnap(id, v) { S.snaps[id] = v; save(); },
    visit: id => S.visits[id] || null,
    putVisit(id, day) { S.visits[id] = day; save(); },
    setting: (k, d) => (k in S.settings ? S.settings[k] : d),
    putSetting(k, v) { S.settings[k] = v; save(); },
    clear() { S = { follows: [], mine: null, snaps: {}, visits: {}, settings: {} }; save(); shell(); },
  };

  // ---------- data ----------
  const cache = {};
  const api = p => window.dbApi(p);
  function meta() {
    try { return JSON.parse((window.kxMeta && window.kxMeta()) || '{}'); } catch (e) { return {}; }
  }
  const today = () => M.versionDay(meta().version);
  // one player: /player + /elo_report + derived games (cached per data version)
  async function player(id) {
    id = +id;
    if (cache['p' + id]) return cache['p' + id];
    const pr = (async () => {
      const [p, e] = await Promise.all([api('/player/' + id), api('/elo_report/' + id).catch(() => null)]);
      if (!p || p.error) throw new Error(p && p.error ? 'Oyuncu bulunamadı' : 'Veri alınamadı');
      const r = p.rating || {}, b = p.player || {};
      const G = e && e.rows ? M.buildGames(e.rows, p.recentMatches || []) : [];
      const adj = r.adj_rating != null ? r.adj_rating : r.rating;
      const name = M.titleTR(b.name || r.name || '');
      return { id, p, e, G, r, b, adj, name, by: b.birth_year || r.birth_year, club: clubName(b.club_name || r.club_name), gender: b.gender || r.gender,
        ag: r.age_group, cohort: e && e.cohort, today: today() };
    })();
    cache['p' + id] = pr;
    pr.catch(() => { delete cache['p' + id]; });
    return pr;
  }
  // club display name: "TED TENİS ESKRİM DAĞCILIK" etc. → title case; "SPOR KULÜBÜ" kept readable
  function clubName(n) { return M.titleTR(n || '').replace(/\bSk\b/g, 'SK'); }
  // computed klasman rank (A-11). The worker learns the route only after the next deploy:
  // a failure here never switches the rest of the app to the local DB, the tile shows "—".
  // official klasman points/rank from the player's İ-KORT profile page (worker /ikort/{id}/klasman,
  // serve.py /api/ikort locally). Used when our lists have nothing for the player. Cached a day.
  function ikortKlasman(id) {
    const k = 'kxik:' + id;
    try { const c = JSON.parse(localStorage.getItem(k) || 'null'); if (c && Date.now() - c.ts < 864e5) return Promise.resolve(c.v); } catch (e) { }
    if (cache[k]) return cache[k];
    return cache[k] = (async () => {
      let v = null;
      try {
        const local = location.hostname === 'localhost' || location.hostname === '127.0.0.1';
        const base = local ? '/api' : (typeof AI_PROXY_URL !== 'undefined' ? AI_PROXY_URL : '');
        const ctl = new AbortController(), tm = setTimeout(() => ctl.abort(), 15000);
        const j = await fetch(`${base}/ikort/${+id}/klasman`, { signal: ctl.signal }).then(r => r.json());
        clearTimeout(tm);
        if (j && !j.error && j.summary) v = { puan: j.summary.puan, sira: j.summary.sira };
      } catch (e) { v = null; }
      if (v) try { localStorage.setItem(k, JSON.stringify({ ts: Date.now(), v })); } catch (e) { }
      else delete cache[k];
      return v;
    })();
  }
  async function klasmanRank(type, year, week, gender, points) {
    const k = ['kr', type, year, week, gender, points].join('|');
    if (k in cache) return cache[k];
    let v = null;
    try {
      const d = await window.dbApiSoft('/klasman_rank?' + new URLSearchParams({ type, year, week, gender, points }).toString());
      if (d && !d.error) v = d;
    } catch (e) { v = null; }
    cache[k] = v; return v;
  }

  // ---------- small components ----------
  const confOf = (n, rd, active) => M.conf(n, rd, active);
  const conf = c => `<span class="conf ${c.key}">${esc(c.label)}</span>`;
  const cpill = c => `<span class="cpill ${c.key}">${esc(c.label)}</span>`;
  const av = (name, me, cls = '') => `<span class="av ${me ? 'me' : ''} ${cls}">${esc(M.initials(name))}</span>`;
  function tile({ label, confc, value, unit, meaning, dark, href, none }) {
    const tag = href ? 'a' : 'div';
    return `<${tag} class="tile ${dark ? 'dark' : ''} ${none ? 'none' : ''}" ${href ? `href="${href}"` : ''}>
      <div class="th"><span>${label}</span>${confc ? conf(confc) : ''}</div>
      <div class="tv num">${value}${unit ? ` <small>${unit}</small>` : ''}</div>
      ${meaning ? `<div class="tm">${meaning}</div>` : ''}</${tag}>`;
  }
  const formRow = list => `<div class="formrow" aria-label="${list.filter(Boolean).length} galibiyet ${list.filter(x => !x).length} mağlubiyet">${list.map(w => w ? '<span class="fw">G</span>' : '<span class="fl">M</span>').join('')}</div>`;
  const deltaCls = d => d > 0 ? 'pos' : d < 0 ? 'neg' : 'muted';
  // match row: G/M · opponent + pre-match Elo · score · Elo Δ · SÜRPRİZ
  function matchRow(g, opts = {}) {
    const sub = [opts.showT ? esc(g.tname ? tShort(g) : '') : '', esc(M.stageTR(g.stage)), opts.scoreInSub ? esc(M.scoreTxt(g.score)) : '', opts.date ? M.dshort(g.date) : ''].filter(Boolean).join(' · ')
      + (opts.scoreInSub ? '' : `<span class="msc"> · ${esc(M.scoreTxt(g.score))}</span>`);
    const href = opts.href === false ? null : (g.matchId ? `#/mac/${g.matchId}?p=${opts.pid || ''}` : null);
    const tag = href ? 'a' : 'div';
    return `<${tag} class="mrow" ${href ? `href="${href}"` : ''}>
      <span class="${g.won ? 'rw' : 'rl'}">${g.won ? 'G' : 'M'}</span>
      <div class="who"><div class="n">${esc(M.titleTR(g.oname))}${g.orb != null ? ` <span class="r num">${Math.round(g.orb)}</span>` : ''}${g.upset ? ' <span class="tag lime">SÜRPRİZ</span>' : ''}</div>
        <div class="s">${sub}</div></div>
      ${opts.scoreInSub ? '' : `<span class="sc num">${esc(M.scoreTxt(g.score))}</span>`}
      <span class="dl num ${deltaCls(Math.round(g.delta))}">${M.sgn(g.delta)}</span></${tag}>`;
  }
  function tShort(g) {
    const n = g.tname || '', c = M.titleTR(g.city || '');
    if (/Milli Takım/i.test(n)) return 'MTB ' + c;
    if (/Haftasonu/i.test(n)) return (c + ' Haftasonu').trim();
    if (/Türkiye Serisi/i.test(n)) return (c + ' ' + (g.tier === 'Kat.2' ? 'Kat.2' : 'Kat.1')).trim();
    return (c + ' ' + n.slice(0, 22)).trim();
  }
  const seg = (items, cur, onpick, cls = '') => `<div class="seg ${cls}" role="group">${items.map(([k, l]) => `<button type="button" aria-pressed="${String(k) === String(cur)}" onclick="${onpick}('${k}')">${esc(l)}</button>`).join('')}</div>`;
  const tabs = (items, cur) => `<div class="tabs" role="tablist">${items.map(([k, l, h]) => `<a role="tab" href="${h}" aria-selected="${k === cur}">${esc(l)}</a>`).join('')}</div>`;
  const empty = (title, text, action) => `<div class="empty"><h3>${esc(title)}</h3><p>${text}</p>${action || ''}</div>`;
  const errBox = (msg, retry) => `<div class="errbox" role="alert"><span class="msg">${esc(msg)}</span>${retry ? `<button class="btn2 sm" onclick="${retry}">Tekrar dene</button>` : ''}</div>`;
  const skelTiles = n => `<div class="grid-auto">${Array.from({ length: n }, () => '<div class="tile"><div class="skel t" style="width:50%"></div><div class="skel k"></div><div class="skel t"></div></div>').join('')}</div>`;
  const skelCard = (lines = 4) => `<div class="card">${Array.from({ length: lines }, (_, i) => `<div class="skel t" style="width:${90 - i * 12}%"></div>`).join('')}</div>`;
  const future = (title, text) => `<div class="future-band" role="note"><span class="ft">GELECEK · NOT NOW · ${esc(title)}</span><span class="fd">${text}</span></div>`;
  const yorum = t => `<div class="note"><span class="yorum">YORUM</span>${t}</div>`;
  const obs = t => `<div class="note"><span class="obs">GÖZLENEN</span>${t}</div>`;
  const bandRow = (label, w, l, opts = {}) => {
    const n = w + l, show = n >= 5;
    return `<div style="display:flex;flex-direction:column;gap:6px">
      <div class="kv"><span>${esc(label)}</span><b class="num" style="color:var(--text)">${w}–${l} (${n})</b></div>
      ${show ? `<div class="bar thick"><i style="width:${n ? Math.round(100 * w / n) : 0}%"></i></div>` : '<span class="lowdata">az veri · n &lt; 5, oran yok</span>'}</div>`;
  };

  // ---------- line chart (Elo, optional second series with own scale) ----------
  function lineChart(series, opts = {}) {
    const W = opts.w || 760, H = opts.h || 190, x0 = opts.x0 || 40, x1 = W - 10, y0 = 24, y1 = H - 46;
    const vals = series.map(p => p.v).filter(v => v != null);
    if (!vals.length) return '<div class="muted small">Grafik için veri yok.</div>';
    if (opts.second && opts.shared) opts.second.forEach(p => { if (p.v != null) vals.push(p.v); });
    let lo = Math.min(...vals), hi = Math.max(...vals);
    const ticks = M.niceTicks(lo, hi, 3); lo = Math.min(lo, ticks[0]); hi = Math.max(hi, ticks[ticks.length - 1]);
    const tk = ticks.filter(t => t >= lo && t <= hi);
    const pts = M.polyline(series.map(p => p.v), x0, x1, y0, y1, lo, hi);
    const ty = v => Math.round(y1 - (v - lo) * (y1 - y0) / ((hi - lo) || 1));
    const last = pts[pts.length - 1];
    const xl = opts.xlabels || [];
    let s2 = '';
    if (opts.second && opts.second.length > 1) {
      const v2 = opts.second.map(p => p.v); const l2 = Math.min(...v2), h2 = Math.max(...v2);
      const p2 = opts.shared ? M.polyline(v2, x0, x1, y0, y1, lo, hi) : M.polyline(v2, x0, x1, y0, y1, l2 - (h2 - l2 || 1) * .1, h2 + (h2 - l2 || 1) * .1);
      s2 = `<polyline class="ln2" points="${p2.map(p => p.join(',')).join(' ')}"/>`;
    }
    const hits = pts.map((p, i) => `<circle class="hit" cx="${p[0]}" cy="${p[1]}" r="10" tabindex="0" data-tip="${esc((series[i].label || '') + ' · Elo ' + M.intTR(series[i].v))}"/>`).join('');
    return `<div class="chart"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(opts.aria || 'Elo grafiği')}">
      <g class="gl">${tk.map(t => `<line x1="${x0}" y1="${ty(t)}" x2="${x1}" y2="${ty(t)}"/>`).join('')}</g>
      <g class="ax">${tk.map(t => `<text x="0" y="${ty(t) + 4}">${Math.round(t)}</text>`).join('')}
        ${xl.map(([i, t]) => `<text x="${pts[i] ? pts[i][0] - (i === pts.length - 1 ? 30 : 0) : 0}" y="${H - 8}">${esc(t)}</text>`).join('')}</g>
      ${s2}<polyline class="ln" points="${pts.map(p => p.join(',')).join(' ')}"/>
      <circle class="pt" cx="${last[0]}" cy="${last[1]}" r="7"/>${hits}</svg></div>`;
  }
  const monthLbl = p => p.m === 0 ? `Oca '${String(p.y).slice(2)}` : M.MON[p.m];
  function seriesXL(series) {
    const n = series.length; if (n < 2) return [];
    const f = series[0], mid = series[Math.floor((n - 1) / 2)];
    return [[0, `${M.MON[f.m]} '${String(f.y).slice(2)}`], [Math.floor((n - 1) / 2), M.MON[mid.m]], [n - 1, M.MON[series[n - 1].m]]];
  }

  // ---------- overlays ----------
  function sheet(html, opts = {}) {
    const L = $('#kxLayer');
    L.innerHTML = `<button class="scrim" aria-label="Kapat" onclick="KX.closeSheet()"></button>
      <section class="sheet ${opts.side ? 'side' : ''}" role="dialog" aria-modal="true" aria-label="${esc(opts.label || '')}"><div class="grab"><span></span></div>${html}</section>`;
    const f = L.querySelector('.sheet button, .sheet a, .sheet input'); if (f) setTimeout(() => f.focus(), 30);
    document.addEventListener('keydown', escClose);
  }
  function escClose(e) { if (e.key === 'Escape') closeSheet(); }
  function closeSheet() { const L = $('#kxLayer'); if (L) L.innerHTML = ''; document.removeEventListener('keydown', escClose); }
  let toastTm = null;
  function toast(msg, undo, kind) {
    let t = document.querySelector('.toast'); if (t) t.remove();
    t = document.createElement('div'); t.className = 'toast' + (kind === 'err' ? ' err' : ''); t.setAttribute('role', 'status');
    t.innerHTML = `<span>${esc(msg)}</span>${undo ? '<button type="button">Geri al</button>' : ''}`;
    if (undo) t.querySelector('button').onclick = () => { undo(); t.remove(); };
    document.body.append(t);
    clearTimeout(toastTm); toastTm = setTimeout(() => t.remove(), 5000);
  }

  // ---------- shell: sidebar (≥1024), rail (600–1023), header + bottom nav (<600) ----------
  const NAV = [
    ['oyuncum', 'Oyuncum', '#/', 'home'],
    ['takip', 'Takip', '#/takip', 'star'],
    ['oyuncular', 'Oyuncular', '#/rankings', 'list'],
    ['turnuvalar', 'Turnuvalar', '#/tournaments', 'cal'],
    ['karsilastir', 'Karşılaştır', '#/compare', 'cmp'],
    ['analiz', 'Analiz', '#/analysis', 'bars'],
    ['kulupler', 'Kulüpler', '#/clubs', 'club'],
  ];
  function section() {
    const h = (location.hash.slice(1) || '/').split('?')[0], p = h.split('/').filter(Boolean);
    const mine = store.mine;
    if (!p.length) return 'oyuncum';
    if (p[0] === 'player' && mine && +p[1] === +mine && p[2]) return 'oyuncum';
    if (p[0] === 'seviye') return 'oyuncum';
    if (['takip', 'rapor'].includes(p[0])) return 'takip';
    if (['rankings', 'players', 'player', 'mac', 'rakip', 'benzer'].includes(p[0])) return 'oyuncular';
    if (['tournaments', 'sezon'].includes(p[0])) return 'turnuvalar';
    if (['compare', 'h2h', 'compare-clubs'].includes(p[0])) return 'karsilastir';
    if (['analysis', 'tournament', 'simulator'].includes(p[0])) return 'analiz';
    if (['clubs', 'club'].includes(p[0])) return 'kulupler';
    if (['yardim', 'ayarlar', 'bildirimler', 'asistan'].includes(p[0])) return 'daha';
    return '';
  }
  function shell() {
    const sec = section(), mine = store.get(store.mine);
    const side = $('#kxSide'); if (!side) return;
    const sw = mine
      ? `<button class="kx-switch" aria-label="Oyuncu değiştir" aria-haspopup="dialog" onclick="KX.switcher()">${av(mine.name, true)}
          <span style="flex:1;min-width:0"><span class="t1">${esc(mine.name)}</span><span class="t2">Benim oyuncum${mine.by ? ' · ' + mine.by : ''}</span></span>
          <span style="color:var(--rail-sub)">${icon('down', 16)}</span></button>`
      : `<a class="kx-switch" href="#/" style="text-decoration:none"><span class="av me">${icon('plus', 16)}</span><span style="flex:1"><span class="t1">Oyuncunuzu seçin</span><span class="t2">Takip listesi bu cihazda</span></span></a>`;
    side.innerHTML = `<a class="kx-brand" href="#/"><span class="mk">${LOGO}</span><span class="wm">KORTEX</span></a>${sw}
      <nav class="kx-nav" aria-label="Ana menü">${NAV.map(([k, l, h]) => `<a href="${h}" ${k === sec ? 'class="on" aria-current="page"' : ''}>${l}</a>`).join('')}</nav>
      <div class="foot"><div class="kx-nav"><a href="#/yardim" ${sec === 'daha' && /yardim/.test(location.hash) ? 'class="on"' : ''}>Yardım</a><a href="#/ayarlar" ${/ayarlar/.test(location.hash) ? 'class="on"' : ''}>Ayarlar</a></div>
        <span id="kxCred">İ-KORT 8–14 yaş verisi${meta().version ? ' · ' + M.dlong(today()) : ''}</span></div>`;
    $('#kxRail').innerHTML = `<a href="#/" aria-label="Kortex" style="background:var(--lime);width:36px;height:36px;border-radius:9px;margin-bottom:16px">${LOGO}</a>
      ${NAV.slice(0, 6).map(([k, l, h, ic]) => `<a href="${h}" aria-label="${l}" title="${l}" ${k === sec ? 'class="on" aria-current="page"' : ''}>${icon(ic, 20)}</a>`).join('')}
      <span class="sep"></span><button type="button" aria-label="Daha fazla" title="Daha fazla" onclick="KX.moreSheet()">${icon('more', 20)}</button>`;
    const BOT = [['oyuncum', 'Oyuncum', '#/', 'home'], ['takip', 'Takip', '#/takip', 'star'], ['turnuvalar', 'Turnuvalar', '#/tournaments', 'cal'], ['analiz', 'Analiz', '#/analysis', 'bars']];
    const moreOn = !BOT.some(b => b[0] === sec);
    $('#kxBottom').innerHTML = BOT.map(([k, l, h, ic]) => `<a href="${h}" ${k === sec ? 'class="on" aria-current="page"' : ''}><span class="ic">${icon(ic)}</span>${l}</a>`).join('')
      + `<a role="button" tabindex="0" onclick="KX.moreSheet()" ${moreOn ? 'class="on"' : ''}><span class="ic">${icon('more')}</span>Daha fazla</a>`;
    // the Oyuncum screen draws its own dark mobile header; other screens get a light one
    const top = $('#kxTop');
    const dark = sec === 'oyuncum' && !location.hash.replace(/^#\/?/, '') && !!(window.KXcur || store.mine);
    top.className = 'kx-mtop' + (dark ? '' : ' plain');
    top.innerHTML = dark ? '' : `<a class="wm" href="#/">KORTEX</a><a class="ic" href="#/yardim" aria-label="Yardım">${icon('help', 20)}</a>`;
    top.style.display = dark ? 'none' : '';
  }
  function moreSheet() {
    const items = [['Karşılaştır', '#/compare', 'cmp'], ['Oyuncular', '#/rankings', 'list'], ['Kulüpler', '#/clubs', 'club'], ['Ayarlar', '#/ayarlar', 'gear'], ['Yardım', '#/yardim', 'help']];
    sheet(`<div class="hd" style="padding:0 4px 4px"><h2 class="h2">Daha fazla</h2></div>
      ${items.map(([l, h, ic]) => `<a class="pick" href="${h}" onclick="KX.closeSheet()" style="text-decoration:none"><span class="av" style="background:var(--inset);color:var(--text)">${icon(ic)}</span><span style="flex:1;font-weight:600;font-size:15px">${l}</span></a>`).join('')}`, { label: 'Daha fazla' });
  }
  // player switcher: followed players; picking one opens its dashboard
  async function switcher() {
    const F = store.follows;
    sheet(`<div class="hd" style="padding:0 4px 4px"><h2 class="h2">Oyuncu seç</h2><a href="#/takip" onclick="KX.closeSheet()" style="font-size:13px;font-weight:600">Takip listesi</a></div>
      <div id="kxSwList">${F.map(f => swItem(f, null)).join('') || '<p class="muted">Takip listeniz boş.</p>'}</div>
      <a class="btn2" href="#/takip?ekle=1" onclick="KX.closeSheet()">${icon('plus', 16)} Oyuncu ekle</a>`, { label: 'Oyuncu seç' });
    for (const f of F) player(f.id).then(d => {
      const el = document.querySelector(`#kxSwList [data-id="${f.id}"]`); if (!el) return;
      const w = M.windowStats(d.G, 3, d.today, d.adj);
      el.outerHTML = swItem(f, { elo: M.intTR(d.adj), delta: w.delta });
    }).catch(() => { });
  }
  function swItem(f, d) {
    const cur = window.KXcur === +f.id || (!window.KXcur && +f.id === +store.mine);
    const role = f.role === 'mine' ? 'Benim oyuncum' : f.role === 'team' ? 'Takım arkadaşı' : 'Takipte';
    return `<button class="pick" data-id="${f.id}" aria-pressed="${cur}" onclick="KX.pick(${f.id})">${av(f.name, f.role === 'mine')}
      <span style="flex:1;min-width:0"><span style="display:block;font-weight:600;font-size:15px">${esc(f.name)}</span>
      <span class="num" style="display:block;font-size:12px;color:var(--muted)">${role}${d ? ' · Elo ' + d.elo : ''}</span></span>
      ${d && d.delta != null ? `<span class="num ${deltaCls(Math.round(d.delta))}" style="font-size:12px;font-weight:600">${M.sgn(d.delta)} · 3 ay</span>` : ''}</button>`;
  }
  function pick(id) { closeSheet(); window.KXcur = +id; if ((location.hash.replace(/^#\/?/, '') || '') === '') rerender(); else location.hash = '#/'; }
  function rerender() { if (window.route) window.route(); }

  window.KX = {
    M, esc, icon, I, store, player, klasmanRank, ikortKlasman, today, meta, clubName, conf, cpill, confOf, av, tile, formRow, matchRow, tShort, seg, tabs,
    empty, errBox, skelTiles, skelCard, future, yorum, obs, bandRow, lineChart, seriesXL, monthLbl, sheet, closeSheet, toast, shell,
    moreSheet, switcher, pick, rerender, deltaCls, cache,
  };
})();
