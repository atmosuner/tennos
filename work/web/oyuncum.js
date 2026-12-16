// Oyuncum + Takip, in the classic Kortex look (cards, tables, palettes of index.html).
// Follow list lives on this device only (localStorage 'kx-store-v1'); numbers come from
// metrics.js (KxM). Vanilla JS, no build step. Routes: #/oyuncum, #/takip.
(function () {
  'use strict';
  const M = window.KxM;
  const esc = s => (s == null ? '' : String(s)).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const api = p => window.dbApi(p);
  const app = () => document.getElementById('app');
  const set = h => { app().innerHTML = h; };
  let seq = 0;
  const live = s => s === seq;

  // ---------- local store: on this device only, nothing is sent to a server ----------
  const KEY = 'kx-store-v1';
  let storageOk = true;
  function load() { try { return JSON.parse(localStorage.getItem(KEY) || 'null') || {}; } catch (e) { storageOk = false; return {}; } }
  let S = Object.assign({ follows: [], mine: null, snaps: {}, settings: {} }, load());
  function save() {
    try { localStorage.setItem(KEY, JSON.stringify(S)); storageOk = true; return true; }
    catch (e) { storageOk = false; toast('Takip listesi bu cihazda saklanamadı (tarayıcı depolaması kapalı).'); return false; }
  }
  const store = {
    get follows() { return S.follows; },
    get mine() { return S.mine; },
    get ok() { return storageOk; },
    isFollowed: id => S.follows.some(f => +f.id === +id),
    get: id => S.follows.find(f => +f.id === +id) || null,
    follow(f, quiet) {
      if (store.isFollowed(f.id)) return;
      S.follows.push({ id: +f.id, name: f.name, by: f.by || null, club: f.club || '', role: f.role || 'other', at: Date.now() });
      if (f.role === 'mine' || !S.mine) store.setMine(f.id, true);
      if (save() && !quiet) toast(`${f.name} takip listesine eklendi`, () => store.unfollow(f.id, true));
    },
    unfollow(id, quiet) {
      const f = store.get(id); if (!f) return;
      const i = S.follows.indexOf(f), wasMine = +S.mine === +id;
      S.follows.splice(i, 1);
      if (wasMine) S.mine = S.follows.length ? S.follows[0].id : null;
      if (save() && !quiet) toast(`${f.name} takipten çıkarıldı`, () => { S.follows.splice(i, 0, f); if (wasMine) S.mine = f.id; save(); rerender(); });
      rerender();
    },
    setMine(id, quiet) {
      const f = store.get(id); if (!f) return;
      S.follows.forEach(x => { if (x.role === 'mine') x.role = 'team'; });
      f.role = 'mine'; S.mine = +id; save(); if (!quiet) rerender();
    },
    setRole(id, role) { const f = store.get(id); if (f) { f.role = role; save(); rerender(); } },
  };

  // ---------- small UI pieces in the classic style ----------
  function toast(msg, undo) {
    let t = document.querySelector('.oy-toast'); if (t) t.remove();
    t = document.createElement('div'); t.className = 'oy-toast'; t.setAttribute('role', 'status');
    t.innerHTML = `<span>${esc(msg)}</span>${undo ? '<button type="button">Geri al</button>' : ''}`;
    if (undo) t.querySelector('button').onclick = () => { undo(); t.remove(); };
    document.body.append(t);
    setTimeout(() => t.remove(), 5000);
  }
  function modal(title, html) {
    closeModal();
    const o = document.createElement('div'); o.className = 'oy-ov'; o.id = 'oyOv';
    o.innerHTML = `<div class="oy-pop" role="dialog" aria-modal="true" aria-label="${esc(title)}"><button class="elo-x" aria-label="Kapat" onclick="Oy.closeModal()">✕</button><h2 style="margin:0 0 14px">${esc(title)}</h2>${html}</div>`;
    o.addEventListener('click', e => { if (e.target === o) closeModal(); });
    document.body.append(o);
    const f = o.querySelector('input,textarea'); if (f) setTimeout(() => f.focus(), 30);
  }
  function closeModal() { const o = document.getElementById('oyOv'); if (o) o.remove(); }
  const rerender = () => { if (/^#\/(oyuncum|takip)/.test(location.hash)) window.route(); };
  const loading = () => '<div class="loading">yükleniyor…</div>';
  const errMsg = m => `<div class="an-warn">${esc(m)} <a href="javascript:route()">Tekrar dene</a></div>`;
  const delta = (v, suf = '') => v == null ? '<span class="muted">—</span>' : `<span class="${v >= 0 ? 'w' : 'l'}">${v >= 0 ? '▲' : '▼'} ${M.intTR(Math.abs(v))}${suf}</span>`;
  const confChip = c => `<span class="an-chip ${c.key === 'yuksek' ? 'pos' : c.key === 'yetersiz' ? 'dim' : ''}">${esc(c.label)}</span>`;
  const roleTxt = { mine: 'Benim oyuncum', team: 'Takım arkadaşı', other: 'Takipte' };
  const rolePill = r => `<span class="pill ${r === 'mine' ? 'age' : ''}">${r === 'mine' ? 'Benim' : r === 'team' ? 'Takım' : 'Takipte'}</span>`;

  // ---------- data ----------
  const cache = {};
  function meta() { try { return JSON.parse((window.kxMeta && window.kxMeta()) || '{}'); } catch (e) { return {}; } }
  const today = () => M.versionDay(meta().version);
  async function player(id) {
    id = +id;
    if (cache['p' + id]) return cache['p' + id];
    const pr = (async () => {
      const [p, e] = await Promise.all([api('/player/' + id), api('/elo_report/' + id).catch(() => null)]);
      if (!p || p.error) throw new Error('Oyuncu verisi alınamadı');
      const r = p.rating || {}, b = p.player || {};
      const G = e && e.rows ? M.buildGames(e.rows, p.recentMatches || []) : [];
      const adj = r.adj_rating != null ? r.adj_rating : r.rating;
      return { id, p, G, r, adj, name: b.name || r.name || '', by: b.birth_year || r.birth_year, club: b.club_name || r.club_name || '',
        gender: b.gender || r.gender, ag: r.age_group, today: today() };
    })();
    cache['p' + id] = pr; pr.catch(() => { delete cache['p' + id]; });
    return pr;
  }
  // klasman: 12/14 yaş list (own age group first), else the genel list (8–10 yaş)
  function klasmanOf(d) {
    const H = d.p.klasmanHistory || [];
    const rows = H.filter(r => r.type === 'KLASMAN_12' || r.type === 'KLASMAN_14');
    let last;
    if (rows.length) {
      const own = rows.filter(r => r.type === (d.ag >= 13 ? 'KLASMAN_14' : 'KLASMAN_12')), L = own.length ? own : rows;
      last = L[L.length - 1];
    } else {
      const g = H.filter(r => r.type === 'KLASMAN_GENEL');
      if (!g.length) return null;
      last = g[g.length - 1];
    }
    const genel = last.type === 'KLASMAN_GENEL';
    return { type: last.type, genel, ag: genel ? null : last.type === 'KLASMAN_14' ? 14 : 12, year: last.year, week: last.week, puan: last.puan };
  }
  // official points/rank from the player's İ-KORT profile page (worker /ikort/{id}/klasman,
  // serve.py /api/ikort locally): rank always, points when our lists have none. Cached a day.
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
  // fill [data-oyik] (points when missing) and [data-oysira] (İ-KORT rank) after drawing
  function fillIkort() {
    document.querySelectorAll('[data-oyik]').forEach(el => ikortKlasman(+el.dataset.oyik).then(k => {
      el.removeAttribute('data-oyik'); el.textContent = k && k.puan != null ? M.intTR(k.puan) : '—';
    }));
    document.querySelectorAll('[data-oysira]').forEach(el => ikortKlasman(+el.dataset.oysira).then(k => {
      el.removeAttribute('data-oysira'); el.textContent = k && k.sira ? `İ-KORT sırası #${M.intTR(k.sira)}` : 'İ-KORT sırası alınamadı';
    }));
  }

  // ---------- match line (classic .matchline) ----------
  function matchLine(g, withP) {
    return `<div class="matchline" style="padding:8px 0;gap:8px">
      <span class="badge ${g.won ? 'WF' : 'LF'}" style="flex-shrink:0;min-width:22px;text-align:center">${g.won ? 'G' : 'M'}</span>
      <span class="ml-stage" style="color:var(--dim);font-size:11px;min-width:80px;flex-shrink:0">${esc(M.stageTR(g.stage) || '—')}</span>
      <span style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap"><a href="#/player/${g.opp}">${esc(g.oname)}</a>${g.orb != null ? ` <span class="muted" style="font-family:var(--font-mono);font-size:12px">${Math.round(g.orb)}</span>` : ''}${g.upset ? ' <span class="an-chip pos">sürpriz</span>' : ''}</span>
      ${withP && g.exp != null ? `<span title="Maç öncesi kazanma olasılığı (Elo)" style="flex-shrink:0;width:38px;text-align:right;font-family:var(--font-mono);font-size:12px;color:var(--dim)">%${Math.round(g.exp * 100)}</span>` : ''}
      <span class="score" style="flex-shrink:0">${esc(M.scoreTxt(g.score))}</span>
      <span style="flex-shrink:0;width:44px;text-align:right;font-family:var(--font-mono);font-weight:700" class="${g.delta >= 0 ? 'w' : 'l'}">${M.sgn(g.delta)}</span>
    </div>`;
  }
  // Gelişim tables share one shape: label · G–M · Kazanma (bar red→green by win %) · Elo from matches
  const gRow = (label, w, l, de) => {
    const n = w + l, p = n ? Math.round(100 * w / n) : 0;
    return `<tr><td>${label}</td><td class="score" style="text-align:right">${w}–${l}</td>
      <td><div style="display:flex;align-items:center;gap:8px"><span style="flex:1;min-width:20px;height:6px;border-radius:3px;background:var(--line);overflow:hidden"><i style="display:block;height:100%;width:${n ? Math.max(p, 3) : 0}%;background:hsl(${Math.round(p * 1.2)} 58% 46%)"></i></span><span style="width:34px;text-align:right;font-family:var(--font-mono);font-size:12.5px">${n ? '%' + p : '—'}</span></div></td>
      <td class="score ${!n ? '' : de >= 0 ? 'w' : 'l'}" style="text-align:right">${n ? M.sgn(de) : '—'}</td></tr>`;
  };
  const gTable = (head, rows) => `<table style="font-size:13px;width:100%;display:table;margin-top:12px;table-layout:fixed">
    <colgroup><col style="width:31%"><col style="width:15%"><col style="width:36%"><col style="width:18%"></colgroup>
    <thead><tr><th>${head}</th><th style="text-align:right;white-space:nowrap">G–M</th><th>Kazanma</th><th style="text-align:right">Elo</th></tr></thead><tbody>${rows}</tbody></table>`;

  const skel = () => `<div class="row" style="margin-bottom:14px;gap:14px" aria-busy="true" aria-label="Yükleniyor">${[3, 2].map(f => `<div class="card" style="flex:${f} 1 ${f === 3 ? 420 : 300}px;min-width:0;padding:20px 22px;display:flex;flex-direction:column;gap:12px">
    <span class="oy-skel" style="width:45%;height:20px"></span><span class="oy-skel" style="width:70%;height:34px"></span>${'<span class="oy-skel" style="height:14px"></span>'.repeat(6)}</div>`).join('')}</div>`;

  // ---------- Sözlük: what the numbers mean (#/sozluk, #/sozluk?k=elo) ----------
  const GLOSS = [
    ['elo', 'Elo', `Kimi yendiğine göre güç puanı. Her maçtan sonra sonuca ve rakibin gücüne göre değişir: güçlü rakibi yenmek çok, zayıf rakibe kaybetmek çok puan oynatır. Turnuvanın kademesi ağırlığı artırır (Haftasonu ×1,30 · Kategori 2 ×1,35 · Kategori 1 ×1,38 · MTB/Süper ×1,40). W.O. sayılmaz; yarıda bırakılan maç bırakan için yarım ağırlıklı mağlubiyettir. Ayrıntılar oyuncunun <b>Elo raporu</b> sekmesinde.`],
    ['yas', 'Yaş gelişimi', `Çocuklar maç yapmasalar da büyüdükçe güçlenir; bu yüzden Elo her gün biraz artar: 12,5 yaşa kadar yılda 120, sonra 96 puan. Son 12 ayda 8+ maç yapan için ×1,5'e kadar artar, hiç maç yapmayan için ×0,85; üst yaş kategorisinde oynayan için ×1,3'e kadar. Profildeki Elo bu gelişimi bugüne kadar içerir; maç tablolarındaki “Elo” sütunu ise yalnızca maç sonuçlarıdır.`],
    ['seviye', 'Yaşına göre seviye', `Aynı cinsiyetten, ±6 ay içinde doğmuş ve son 1 yılda maç yapmış oyuncular arasındaki yer. %93: yaşıtlarının %93'ünden iyi. Elo mutlak gücü ölçer; yaşıtlarla kıyas bu sayıdır.`],
    ['klasman', 'Klasman puanı', `İ-KORT'un resmi puanı. Turnuvalara katılım ve ulaşılan tura göre birikir; kimi yendiğini göstermez. 12 ve 14 yaş listeleri vardır; listede olmayan oyuncular için genel liste ya da İ-KORT profili kullanılır.`],
    ['olasilik', 'Kazanma olasılığı', `Maç başındaki Elo farkından hesaplanır. %25: dört benzer maçtan yaklaşık birini kazanmak. Tek maç için kesinlik değildir.`],
    ['beklenen', 'Beklenen ve gerçek', `Maçların kazanma olasılıkları toplanır (beklenen galibiyet) ve gerçek galibiyetle karşılaştırılır. +3,5: beklenenden 3,5 maç fazla kazanmış; seviyesi Elo'sunun önünde gidiyor olabilir.`],
    ['surpriz', 'Sürpriz galibiyet', `Maç başında en az 50 Elo daha güçlü rakibe karşı kazanılan maç.`],
    ['saha', 'Sahadaki sıra', `Turnuvada aynı kategorideki oyuncular, ilk maçlarına girdikleri Elo'ya göre sıralanır. “88 oyuncuda 76.” turnuvaya altlardan başladığını, sonuçların buna göre okunması gerektiğini söyler. Eleme olasılığı: eleme maçlarının hepsini kazanma olasılığı.`],
    ['rakip', 'Rakip seviyesi', `Maç başındaki Elo farkına göre: rakip en az 80 puan güçlüyse “Kendinden güçlü”, en az 80 puan zayıfsa “Zayıf”, arası “Denk”.`],
    ['kademe', 'Turnuva kademesi', `Haftasonu turnuvaları, Kategori 2, Kategori 1 ve MTB/Süper/TŞ (Milli Takım Belirleme, Türkiye Şampiyonası, Süper kategori). Kademe yükseldikçe saha güçlenir ve Elo ağırlığı artar.`],
    ['tiebreak', 'Tie-break', `Set: 7-6 biten set (4 oyunluk kısa sette 5-4). Maç: üçüncü set yerine oynanan 10 sayılık tie-break (kısa set formatında 7 sayılık). Skorda tie-break sayıları yok; yalnızca kimin aldığı bilinir. Örneklem küçüktür; tek başına karakter yorumu yapılmamalı.`],
    ['guven', 'Güven etiketleri', `Seçilen dönemdeki maç sayısına göre: <b>Yüksek</b> 30+ maç · <b>Orta</b> 10–29 · <b>Düşük</b> 5–9 maç ya da reyting belirsizliği yüksek · <b>Yetersiz</b> 5'ten az.`],
  ];
  const help = k => `<a href="#/sozluk?k=${k}" class="oy-help" title="Bu ne demek?" aria-label="Sözlük: bu ne demek?">?</a>`;
  function sozluk(q) {
    ++seq;
    set(`<div style="font-family:var(--font-mono);font-size:11.5px;font-weight:600;letter-spacing:.16em;text-transform:uppercase;color:var(--accent-ink);margin-bottom:4px">SÖZLÜK</div>
      <h1>Bu sayılar ne demek?</h1>
      <p class="sub">Kortex yalnızca İ-KORT'taki resmi maç sonuçlarını kullanır. Vuruş, teknik ya da oyun stili hakkında yorum yapmaz.</p>
      <div class="an-groups" style="margin:14px 0 18px;flex-wrap:wrap">${GLOSS.map(([k, t]) => `<a href="#/sozluk?k=${k}" class="${q && q.k === k ? 'on' : ''}">${t}</a>`).join('')}</div>
      <div style="display:flex;flex-direction:column;gap:12px;max-width:820px">${GLOSS.map(([k, t, b]) => `<section class="card" id="sz-${k}" style="padding:18px 22px;${q && q.k === k ? 'border-color:var(--accent)' : ''}"><h2 style="margin:0 0 8px">${t}</h2><p style="margin:0;line-height:1.6">${b}</p></section>`).join('')}</div>`);
    if (q && q.k) setTimeout(() => { const el = document.getElementById('sz-' + q.k); if (el) el.scrollIntoView({ block: 'center' }); }, 30);
  }

  // ---------- player screen tabs: Profil · Elo raporu ----------
  function tabs(id, on) {
    id = +id;
    const f = store.get(id), who = +store.mine === id ? 'Benim oyuncum' : f ? roleTxt[f.role] : '';
    return `<nav class="pf-tabs" aria-label="Oyuncu sayfası">${[['profil', 'Profil', `#/player/${id}`], ['elo', 'Elo raporu', `#/player/${id}/elo`]]
      .map(([k, l, h]) => `<a href="${h}" class="${k === on ? 'on' : ''}" ${k === on ? 'aria-current="page"' : ''}>${l}</a>`).join('')}${who ? `<span class="pf-who">${esc(who)}</span>` : ''}</nav>`;
  }

  // ---------- Profil extras: what the classic profile lacked ----------
  // "Son turnuva" (the last tournament's matches) and
  // "Gelişim" (3/6/12 months vs the age expectation, expected vs actual, opponent levels).
  let per = 3, curId = null;
  // menu "Oyuncum": my player's profile, or the first-visit search
  function oyuncum() {
    ++seq;
    if (store.mine) { location.replace('#/player/' + store.mine); return; }
    ilk();
  }
  // F-104 status strip, tiles 2–4 (tile 1, level for age, is drawn by index.html player()):
  // plain sentence + n + confidence (A-00) each; numbers equal the Gelişim card's.
  function strip(d) {
    const box = document.getElementById('pfStrip'); if (!box) return;
    const tile = (k, v, l, cs) => { const t = box.querySelector(`[data-st="${k}"]`); if (t) t.innerHTML = `<div class="v">${v}</div><div class="l">${l}</div><div class="cs">${cs}</div>`; };
    const rd = d.r.rating_rd, cf = n => `<span class="tag">${M.conf(n, rd).label.toLowerCase()}</span>`;
    // split the 3-month change: matches (Σ match deltas) vs age growth (the rest)
    const W = M.windowStats(d.G, 3, d.today, d.adj), mde = Math.round(W.games.reduce((a, g) => a + (g.ra - g.rb), 0));
    const age = W.delta == null ? null : W.delta - mde;
    const split = W.delta == null ? '' : `maçlardan <b>${M.sgn(mde)}</b>, yaş gelişiminden ${M.sgn(age)}`;
    if (W.n < 5) tile('elo', W.delta == null ? '—' : M.sgn(W.delta), `Elo · son 3 ay ${help('yas')}`,
      `Yeterli veri yok: son 3 ayda ${W.n} maç.${split ? ' ' + split.charAt(0).toUpperCase() + split.slice(1) + '.' : ''}<br>${cf(W.n)}`);
    else tile('elo', `<span class="${W.delta >= 0 ? 'w' : 'l'}">${M.sgn(W.delta)}</span>`, `Elo · son 3 ay ${help('yas')}`,
      `${W.n} maçta ${W.w}G ${W.l}M; ${split}.<br>${cf(W.n)}`);
    const F = M.form(d.G, 10);
    if (F.n < 5) tile('form', '—', `Form · son 10 maç ${help('beklenen')}`, `Yeterli veri yok: ${F.n} maç.<br>${cf(F.n)}`);
    else tile('form', `${F.w}G ${F.l}M`, `Form · son ${F.n} maç ${help('beklenen')}`,
      `Elo'ya göre beklenen ${M.decTR(F.exp)} galibiyet; ${F.xa >= 0.5 ? `<b class="up">${M.sgn(F.xa, 1)}</b> üstünde` : F.xa <= -0.5 ? `<b class="dn">${M.sgn(F.xa, 1)}</b> altında` : 'beklenen düzeyde'}.<br>${cf(F.n)}`);
    const k = klasmanOf(d);
    const kl = k ? (k.genel ? 'Genel klasman' : `${k.ag} yaş klasmanı`) : null;
    tile('resmi', '<span data-stsira>…</span>', `Resmi sıralama ${help('klasman')}`,
      `${k ? `${kl} · <b data-stpuan>${M.intTR(k.puan)}</b> puan.` : 'Sıra İ-KORT profilinden.'}<br><span class="tag">İ-KORT</span>`);
    ikortKlasman(d.id).then(x => {
      const el = box.querySelector('[data-stsira]'); if (!el) return;
      if (x && x.sira) { el.textContent = '#' + M.intTR(x.sira); const pu = box.querySelector('[data-stpuan]'); if (pu && x.puan != null) pu.textContent = M.intTR(x.puan); }
      else { el.textContent = '—'; const c = box.querySelector('[data-st="resmi"] .cs'); if (c && !k) c.innerHTML = 'Bu yaş için resmi sıralama yok ya da İ-KORT\'a ulaşılamadı.'; }
    });
  }
  async function profileExtra(id) {
    const s = ++seq; id = +id; curId = id;
    const qp = +new URLSearchParams(location.hash.split('?')[1] || '').get('p'); if ([3, 6, 12].includes(qp)) per = qp;
    const el = document.getElementById('oyExtra'); if (!el) return;
    if (!el.firstElementChild) el.innerHTML = skel();
    let d;
    try { d = await player(id); } catch (e) { el.innerHTML = ''; const b = document.getElementById('pfStrip'); if (b) b.querySelectorAll('[data-st] .v').forEach(v => { v.textContent = '—'; }); return; }
    if (!live(s) || !document.getElementById('oyExtra')) return;
    strip(d);
    if (!d.G.length) { el.innerHTML = ''; return; }
    const rd = d.r.rating_rd;
    const W = M.windowStats(d.G, per, d.today, d.adj);
    const last = d.G[d.G.length - 1];
    const shown = d.G.filter(g => g.tid === last.tid);
    const sw = shown.filter(g => g.won).length;
    const dg = { n: shown.length, w: sw, l: shown.length - sw, elo: last.ra - shown[0].rb, upsets: shown.filter(g => g.upset).length };
    const recent = shown.slice().reverse();
    const texp = shown.reduce((a, g) => a + (g.exp || 0), 0);
    // desktop: earlier tournaments fill the card next to the taller Gelişim card
    const lim = Math.max(3, 9 - Math.min(recent.length, 8)), byT = new Map();
    for (let i = d.G.length - 1; i >= 0; i--) {       // newest first; a tournament may interleave with another
      const g = d.G[i]; if (g.tid === last.tid) continue;
      let t = byT.get(g.tid);
      if (!t) { if (byT.size >= lim) continue; t = { tid: g.tid, name: g.tname || '', date: g.date, w: 0, l: 0, de: 0 }; byT.set(g.tid, t); }
      t[g.won ? 'w' : 'l']++; t.de += g.ra - g.rb; t.date = g.date;
    }
    const prevT = [...byT.values()];
    const b = W.bands, dr = M.drift(per);
    // by tournament level (metrics.js windowStats)
    const TIER = [['Haftasonu', 'Haftasonu'], ['Kat.2', 'Kategori 2'], ['Kat.1', 'Kategori 1'], ['Süper/MTB/TŞ', 'MTB/Süper/TŞ'], ['Diğer', 'Diğer']];
    // tie-breaks in the period (won/lost tie-breaks; Elo = change of the matches that had one),
    // career totals in the footnote
    const tbW = { set: [0, 0, 0], match: [0, 0, 0] };
    for (const g of W.games) {
      const T = M.tiebreaks(g.score);
      for (const t of T) tbW[t.kind][t.won ? 0 : 1]++;
      for (const k of ['set', 'match']) if (T.some(t => t.kind === k)) tbW[k][2] += g.delta;
    }
    const tbC = M.tbStats(d.G), tbAny = r => r.set[0] + r.set[1] + r.match[0] + r.match[1];
    const tbRows = tbAny(tbC) ? gRow('Set', ...tbW.set) + gRow('Maç', ...tbW.match) : '';
    const tierRows = TIER.filter(([k]) => W.tiers[k]).map(([k, l]) => gRow(l, ...W.tiers[k])).join('');
    const note = W.delta == null ? 'Bu dönemde maç yok.' : `Yaş artışı ${per} ayda ~${dr} Elo getirir; ${M.sgn(W.delta)} ${W.delta > dr * 1.5 ? 'bunun belirgin şekilde üstünde.' : W.delta >= dr * .5 ? 'yaş artışına yakın.' : 'yaş artışının altında; rakip seviyesi ve maç sayısıyla birlikte okuyun.'}`;
    const sinceTitle = `Son turnuva <span class="muted" style="font-size:13px;font-weight:400">${esc(last.tname || '')} · ${M.dshort(shown[0].date)}${shown[0].date !== last.date ? '–' + M.dshort(last.date) : ''}</span>`;
    el.innerHTML = `<div class="row" style="margin-bottom:14px;gap:14px">
      <div class="card" style="flex:3 1 420px;min-width:0;padding:20px 22px">
        <h2 style="margin:0 0 12px">${sinceTitle} ${help('saha')}</h2>
        <div class="flex" style="gap:26px">
          <div><div class="rating">${dg.n}</div><div class="tag">maç · ${dg.w}G ${dg.l}M</div></div>
          <div><div class="rating ${dg.elo >= 0 ? 'w' : 'l'}">${M.sgn(dg.elo)}</div><div class="tag">Elo</div></div>
          <div><div class="rating">${dg.upsets}</div><div class="tag">sürpriz galibiyet</div></div>
          <div><div class="rating">${dg.w}<span class="muted" style="font-size:15px"> / ${M.decTR(texp)}</span></div><div class="tag">galibiyet / beklenen</div></div>
        </div>
        <div id="oyField" class="tag" style="margin-top:10px;line-height:1.5"></div>
        <div style="margin-top:6px">${recent.slice(0, 8).map(g => matchLine(g, true)).join('')}</div>
        <p class="tag" style="margin:6px 0 0">%: maç öncesi kazanma olasılığı (maç günündeki Elo'lara göre).${recent.length > 8 ? ` +${recent.length - 8} maç daha · aşağıdaki Maçlar bölümünde.` : ''}</p>
        ${prevT.length ? `<div class="oy-dk"><div class="tag" style="margin:16px 0 4px;text-transform:uppercase;letter-spacing:.07em;font-weight:700">Önceki turnuvalar</div>
          ${prevT.map(t => `<div class="matchline" style="padding:7px 0;gap:10px"><span class="tag" style="width:52px;flex-shrink:0">${M.dshort(t.date)}</span>
            <a href="#/tournament/${t.tid}" style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(t.name)}</a>
            <span class="score" style="flex-shrink:0">${t.w}G ${t.l}M</span>
            <span style="flex-shrink:0;width:44px;text-align:right;font-family:var(--font-mono);font-weight:700" class="${t.de >= 0 ? 'w' : 'l'}">${M.sgn(t.de)}</span></div>`).join('')}</div>` : ''}
        ${recent.length > 8 ? `<p class="tag" style="margin:6px 0 0">+${recent.length - 8} maç daha · aşağıdaki Maçlar bölümünde</p>` : ''}
      </div>
      <div class="card" style="flex:2 1 300px;min-width:0;padding:20px 22px">
        <div class="flex" style="justify-content:space-between;margin-bottom:12px"><h2 style="margin:0">Gelişim ${help('rakip')}</h2>
          <div class="an-groups" style="margin:0">${[3, 6, 12].map(m => `<a class="${m === per ? 'on' : ''}" href="javascript:Oy.setPer(${m})">${m} ay</a>`).join('')}</div></div>
        <div class="flex" style="align-items:baseline;gap:10px"><span class="rating ${W.delta == null ? '' : W.delta >= 0 ? 'w' : 'l'}" style="font-size:28px">${M.sgn(W.delta)}</span><span class="tag">Elo · ${W.n} maç · ${W.w}G ${W.l}M</span> ${confChip(M.conf(W.n, rd))}</div>
        <div class="matchline"><span>Beklenen vs gerçek</span><b style="margin-left:auto">${W.n >= 5 ? M.sgn(W.xa, 1) + ' galibiyet' : 'Yetersiz veri'}</b></div>
        ${gTable('Rakip', gRow('Kendinden güçlü', b.g[0], b.g[1], W.bdelta.g) + gRow('Denk', b.d[0], b.d[1], W.bdelta.d) + gRow('Zayıf', b.z[0], b.z[1], W.bdelta.z))}
        ${tierRows ? gTable('Kademe', tierRows) : ''}
        ${tbRows ? gTable('<span lang="en">Tie-break</span>', tbRows) : ''}
        <p class="tag" style="margin:8px 0 0">Elo: maç sonuçlarından (yaş gelişimi hariç). Rakip: maç başındaki Elo farkına göre (denk ±80).${tbRows ? ` Tie-break kariyer: set ${tbC.set[0]}–${tbC.set[1]}, maç ${tbC.match[0]}–${tbC.match[1]}.` : ''}</p>
        <div class="ca-note" style="margin-top:12px"><p>${note}</p></div>
      </div></div>`;
    fieldInfo(s, id, last.tid, shown);
  }
  // where the player stood in the tournament's field (Elo going into each player's first match
  // of the event), and the eleme outcome; one /tournament call (dbcore route)
  async function fieldInfo(s, pid, tid, mine) {
    let T; try { T = await api('/tournament/' + tid); } catch (e) { return; }
    const el = document.getElementById('oyField'); if (!live(s) || !el || !T || T.error) return;
    const ms = T.matches || [], ev = (ms.find(m => +m.winnerId === pid || +m.loserId === pid) || {}).event;
    const dk = m => M.dayOf(m.date) || 0, start = {};
    ms.filter(m => m.event === ev && m.resultType === 'completed').sort((a, b) => dk(a) - dk(b)).forEach(m => {
      [[m.winnerId, m.winnerRating], [m.loserId, m.loserRating]].forEach(([p, r]) => { if (r != null && !(p in start)) start[p] = r; });
    });
    const F = Object.entries(start).map(([p, r]) => ({ p: +p, r })).sort((a, b) => b.r - a.r), n = F.length;
    if (n < 3) return;
    const rank = F.findIndex(x => x.p === pid) + 1, rs = F.map(x => x.r).sort((a, b) => a - b);
    const med = n % 2 ? rs[n >> 1] : (rs[n / 2 - 1] + rs[n / 2]) / 2;
    const el2 = mine.filter(g => g.stage === 'Eleme'), qual = el2.length && mine.some(g => g.stage !== 'Eleme');
    const pq = el2.reduce((a, g) => a * (g.exp || 0), 1);
    const lastG = mine[mine.length - 1];
    const parts = [`<b>${n}</b> oyunculu sahaya Elo ile <b>${rank || '—'}.</b> sıradan girdi (saha medyanı ${M.intTR(med)})`];
    if (qual) parts.push(`elemeden çıktı: ${el2.length} eleme maçının hepsini kazanma olasılığı <b>%${pq < .01 ? M.decTR(pq * 100) : Math.round(pq * 100)}</b> idi`);
    const LOC = { 'Ana Tablo': 'ana tabloda', 'Eleme': 'elemede', 'Haftasonu Grup': 'grupta', 'Final': 'final grubunda', 'Teselli': 'teselli tablosunda' };
    parts.push(`${LOC[lastG.stage] || 'turnuvada'} ${esc(lastG.oname)}${lastG.orb != null ? ` (${Math.round(lastG.orb)})` : ''} ile oynadığı son maçı ${lastG.won ? 'kazandı' : 'kaybetti'}`);
    el.innerHTML = parts.join('; ') + '.';
  }
  function setPer(m) {
    per = +m; if (!curId) return;
    // keep the choice in the address (reload, back, shared link) without re-running the route
    const h = location.hash.split('?')[0], q = new URLSearchParams(location.hash.split('?')[1] || '');
    if (per === 3) q.delete('p'); else q.set('p', per);
    history.replaceState(null, '', h + (q.toString() ? '?' + q : ''));
    profileExtra(curId);
  }

  // first visit: nothing followed yet → find your player
  function ilk() {
    set(`
      <div style="font-family:var(--font-mono);font-size:11.5px;font-weight:600;letter-spacing:.16em;text-transform:uppercase;color:var(--accent-ink);margin-bottom:4px">OYUNCUM</div>
      <h1>Oyuncunuzu seçin</h1>
      <p class="sub">Her turnuvadan sonra çocuğunuzun nerede olduğunu ve neyin değiştiğini tek ekranda görün. Hesap gerekmez; liste yalnızca bu cihazda saklanır.</p>
      <div class="picker" style="max-width:560px"><input id="oyIlkQ" placeholder="Oyuncu ara (en az 2 harf)…" autocomplete="off" oninput="Oy.search(this.value,'oyIlkR')"></div>
      <div id="oyIlkR" style="max-width:560px;margin-top:12px"></div>
      <p class="muted" style="margin-top:24px">Listeniz başka bir cihazda mı? <a href="javascript:Oy.codeModal()">Kod girin</a>. Seçtiğiniz oyuncu menüdeki Oyuncum'dan tek dokunuşla açılır. Genel istatistikler için <a href="#/">Özet</a>.</p>`);
    setTimeout(() => { const i = document.getElementById('oyIlkQ'); if (i) i.focus(); }, 30);
  }

  // ---------- search + follow ----------
  let st = null;
  function search(v, box) {
    clearTimeout(st); const el = document.getElementById(box); if (!el) return; v = v.trim();
    if (v.length < 2) { el.innerHTML = ''; return; }
    st = setTimeout(async () => {
      const r = await api('/search?q=' + encodeURIComponent(v)).catch(() => null);
      if (!r) { el.innerHTML = errMsg('Arama yapılamadı.'); return; }
      const P = (r.players || []).slice(0, 8);
      el.innerHTML = P.length ? `<table><tbody>${P.map(p => {
        const fol = store.isFollowed(p.player_id);
        const info = JSON.stringify({ id: p.player_id, name: p.name, club: p.club_name || '' }).replace(/"/g, '&quot;');
        return `<tr><td style="white-space:normal"><a href="#/player/${p.player_id}"><b>${esc(p.name)}</b></a><div class="tag">${[p.club_name, p.age_group ? p.age_group + ' yaş' : '', p.rating ? 'Elo ' + M.intTR(p.adj_rating || p.rating) : ''].filter(Boolean).map(esc).join(' · ')}</div></td>
          <td style="text-align:right;white-space:nowrap">${fol ? '<span class="muted">Takipte</span>' : `${store.mine ? '' : `<button class="btn an-go" style="padding:7px 12px" onclick="Oy.addAs(${info},'mine')">Benim oyuncum</button> `}<button class="btn" style="padding:7px 12px" onclick="Oy.addAs(${info},'team')">Takım arkadaşı</button> <button class="btn" style="padding:7px 12px" onclick="Oy.addAs(${info},'other')">Takip et</button>`}</td></tr>`;
      }).join('')}</tbody></table>` : '<p class="muted">Sonuç yok. Adı farklı yazmayı deneyin.</p>';
    }, 200);
  }
  function addAs(f, role) {
    store.follow(Object.assign({}, f, { role: role === 'mine' || !store.mine ? 'mine' : role }));
    closeModal(); rerender();
  }
  async function followFromPage(id) {
    try { const d = await player(id); store.follow({ id, name: d.name, by: d.by, club: d.club, role: store.mine ? 'other' : 'mine' }); }
    catch (e) { toast('Oyuncu eklenemedi.'); }
    rerender(); syncFollowBtn();
  }
  // profile page button (classic player())
  function followBtn(id, name) {
    const on = store.isFollowed(id);
    return `<button class="cmp-btn ${on ? 'in-slot' : ''}" id="oyFollowBtn" data-pid="${id}" data-name="${esc(name)}" onclick="Oy.toggleFollow(this.dataset.pid,this.dataset.name)" title="${on ? 'Takipten çıkar' : 'Takip et'}" aria-pressed="${on}" style="margin-bottom:10px;font-size:13px;font-weight:700">${on ? '★ Takipte' : '☆ Takip et'}</button>`;
  }
  function toggleFollow(id, name) {
    id = +id;
    if (store.isFollowed(id)) store.unfollow(id); else store.follow({ id, name, role: store.mine ? 'other' : 'mine' });
    syncFollowBtn();
  }
  function syncFollowBtn() {
    const b = document.getElementById('oyFollowBtn'); if (!b) return;
    const on = store.isFollowed(+b.dataset.pid);
    b.classList.toggle('in-slot', on); b.textContent = on ? '★ Takipte' : '☆ Takip et'; b.title = on ? 'Takipten çıkar' : 'Takip et'; b.setAttribute('aria-pressed', on);
  }

  // ---------- Takip ----------
  const tk = { filter: 'all', sel: [], L: null };
  async function loadFollows() {
    const R = await Promise.all(store.follows.map(f => player(f.id).then(d => ({ f, d })).catch(() => ({ f, d: null }))));
    return R.map(({ f, d }) => {
      if (!d) return { f, err: true };
      return { f, d, w3: M.windowStats(d.G, 3, d.today, d.adj), kl: klasmanOf(d), last: d.G.length ? d.G[d.G.length - 1] : null };
    });
  }
  function pairInfo(a, b) {
    const ab = a.d.G.filter(g => +g.opp === +b.f.id);
    const oa = new Set(a.d.G.map(g => +g.opp)), ob = new Set(b.d.G.map(g => +g.opp));
    let common = 0; oa.forEach(o => { if (ob.has(o) && o !== +a.f.id && o !== +b.f.id) common++; });
    const w = ab.filter(g => g.won).length;
    return { w, l: ab.length - w, n: ab.length, common };
  }
  const head = sub => `<div style="font-family:var(--font-mono);font-size:11.5px;font-weight:600;letter-spacing:.16em;text-transform:uppercase;color:var(--accent-ink);margin-bottom:4px">TAKİP LİSTESİ</div>
    <div class="flex" style="justify-content:space-between;align-items:flex-end"><div><h1>Takip</h1><p class="sub" style="margin:0">${sub}</p></div>
    <button class="btn an-go" onclick="Oy.addModal()">+ Oyuncu ekle</button></div>`;
  async function takip(q) {
    if (q && q.k) setTimeout(() => linkAsk(q.k), 0);
    const s = ++seq;
    if (!store.follows.length) {
      set(head('Liste yalnızca bu cihazda saklanır.') + `<div class="card" style="margin-top:22px;text-align:center;padding:36px"><b>Henüz kimseyi takip etmiyorsunuz</b>
        <p class="muted">Oyuncu arayıp “Benim oyuncum”, “Takım arkadaşı” ya da “Takip et” ile ekleyin. Oyuncu profilindeki ☆ ile de eklenebilir.</p>
        <div class="flex" style="justify-content:center"><button class="btn an-go" onclick="Oy.addModal()">+ Oyuncu ekle</button><button class="btn" onclick="Oy.codeModal()">Kod gir</button></div>
        <p class="muted" style="margin:14px 0 0;font-size:13px">Listeniz başka bir cihazda mı? Orada Takip › “Kodu kopyala”, burada “Kod gir”.</p></div>`);
      return;
    }
    set(head(`${store.follows.length} oyuncu`) + loading());
    const L = await loadFollows();
    if (!live(s)) return;
    tk.L = L; tk.sel = tk.sel.filter(id => store.isFollowed(id));
    draw();
  }
  function draw() {
    const L = tk.L || [], ok = L.filter(x => !x.err);
    const team = L.filter(x => x.f.role !== 'other').length;
    const rows = L.filter(x => tk.filter === 'all' || x.f.role !== 'other').sort((a, b) => (b.d ? b.d.adj : -1) - (a.d ? a.d.adj : -1));
    const bys = [...new Set(ok.map(x => x.d.by))];
    const selN = tk.sel.length;
    const row = x => {
      if (x.err) return `<tr><td colspan="9">${esc(x.f.name)} · <span class="l">veri alınamadı</span></td></tr>`;
      const { f, d, w3, kl, last } = x, on = tk.sel.includes(+f.id);
      return `<tr${f.role === 'mine' ? ' style="background:var(--accent-soft)"' : ''}>
        <td style="width:34px"><input type="checkbox" aria-label="${esc(d.name)} karşılaştırmaya ekle" ${on ? 'checked' : ''} ${!on && selN >= 2 ? 'disabled' : ''} onchange="Oy.sel(${f.id})" style="width:17px;height:17px;accent-color:var(--accent)"></td>
        <td><a href="#/player/${f.id}"><b>${esc(d.name)}</b></a><div class="tag">${esc(d.club)}${d.by ? ' · ' + d.by : ''}</div></td>
        <td>${rolePill(f.role)}</td>
        <td class="rating">${M.intTR(d.adj)}</td>
        <td>${delta(w3.delta)} <span class="tag">· ${w3.n} maç</span></td>
        <td>${M.pctTR(d.r.adj_pct)}</td>
        <td>${kl ? M.intTR(kl.puan) : `<span data-oyik="${f.id}">…</span>`}</td>
        <td>${last ? M.dshort(last.date) : '—'}</td>
        <td style="text-align:right"><button class="cmp-btn" aria-label="${esc(d.name)} seçenekleri" onclick="Oy.menu(${f.id})">⋯</button></td></tr>`;
    };
    // phones: one card per player instead of the wide table
    const mcard = x => {
      if (x.err) return `<div class="card">${esc(x.f.name)} · <span class="l">veri alınamadı</span></div>`;
      const { f, d, w3, kl, last } = x, on = tk.sel.includes(+f.id);
      return `<div class="card" style="padding:14px 16px;${f.role === 'mine' ? 'background:var(--accent-soft);' : ''}${on ? 'border-color:var(--accent)' : ''}">
        <div class="flex" style="flex-wrap:nowrap;align-items:flex-start"><a href="#/player/${f.id}" style="flex:1;min-width:0"><b>${esc(d.name)}</b><div class="tag">${esc(d.club)}${d.by ? ' · ' + d.by : ''}</div></a>
          <div style="text-align:right"><div class="rating">${M.intTR(d.adj)}</div><div class="tag">${delta(w3.delta)} · 3 ay</div></div></div>
        <div class="flex" style="margin-top:10px;flex-wrap:nowrap">${rolePill(f.role)}<span class="tag" style="flex:1">%${d.r.adj_pct != null ? Math.round(d.r.adj_pct) : '—'} yaşına göre · klasman ${kl ? M.intTR(kl.puan) : `<span data-oyik="${f.id}">…</span>`} · ${last ? M.dshort(last.date) : '—'}</span>
          <button class="cmp-btn ${on ? 'in-slot' : ''}" ${!on && selN >= 2 ? 'disabled' : ''} onclick="Oy.sel(${f.id})" title="Karşılaştırmaya seç" aria-label="Karşılaştırmaya seç">⇄</button><button class="cmp-btn" aria-label="Seçenekler" onclick="Oy.menu(${f.id})">⋯</button></div></div>`;
    };
    const Sx = tk.sel.map(id => L.find(x => +x.f.id === +id)).filter(x => x && !x.err);
    let cmp = `<p class="muted" style="margin:0">İki oyuncu seçin; aralarındaki maçlar ve ortak rakipler burada görünür.</p>`;
    if (Sx.length === 2) {
      const p = pairInfo(Sx[0], Sx[1]);
      cmp = `<b>${esc(Sx[0].d.name)} ↔ ${esc(Sx[1].d.name)}</b><p class="tag" style="margin:6px 0 12px">Aralarındaki maçlar: ${p.n ? `${p.w}–${p.l}` : 'yok'} · ortak rakip ${p.common}</p>
        <a class="btn an-go" href="#/compare?a=${Sx[0].f.id}&b=${Sx[1].f.id}">Karşılaştır</a>`;
    } else if (Sx.length === 1) cmp = `<b>${esc(Sx[0].d.name)}</b><p class="muted" style="margin:6px 0 0">Bir oyuncu daha seçin.</p>`;
    set(`${head(`${L.length} oyuncu · liste yalnızca bu cihazda saklanır`)}
      <div class="an-groups">${[['all', `Tümü ${L.length}`], ['team', `Benim + takım ${team}`]].map(([k, l]) => `<a class="${tk.filter === k ? 'on' : ''}" href="javascript:Oy.filter('${k}')">${l}</a>`).join('')}</div>
      <div class="oy-m" style="flex-direction:column;gap:10px">${rows.map(mcard).join('')}</div>
      <table class="oy-d"><thead><tr><th></th><th>Oyuncu</th><th>Rol</th><th>Elo</th><th>3 ay</th><th>Yaşına göre</th><th>Klasman</th><th>Son maç</th><th></th></tr></thead>
        <tbody>${rows.map(row).join('')}</tbody></table>
      <p class="tag" style="margin-top:8px">${bys.length === 1 && ok.length > 1 ? `Hepsi ${bys[0]} doğumlu: yaşına göre seviye doğrudan karşılaştırılabilir.` : ok.length > 1 ? 'Doğum yılları farklı: yaşına göre seviye her oyuncunun kendi yaş havuzunda hesaplanır.' : ''} Elo'ya göre sıralı; değişim son 3 ay.</p>
      <div class="row" style="margin-top:8px">
        <div class="col"><h2>Karşılaştır · ${Sx.length} / 2</h2><div class="card">${cmp}</div></div>
        <div class="col"><h2>Başka cihaza taşı</h2><div class="card"><p class="muted" style="margin:0 0 12px">Hesap gerekmez, sunucuya gönderilmez. Listeyi bir link ya da kısa bir kodla başka cihaza aktarın.</p>
          <div class="flex"><button class="btn an-go" onclick="Oy.shareLink()">Link paylaş</button><button class="btn" onclick="Oy.copyCode()">Kodu kopyala</button><button class="btn" onclick="Oy.codeModal()">Kod gir</button></div></div></div>
      </div>`);
    fillIkort();
  }
  function sel(id) { id = +id; const i = tk.sel.indexOf(id); if (i >= 0) tk.sel.splice(i, 1); else if (tk.sel.length < 2) tk.sel.push(id); draw(); }
  function filter(k) { tk.filter = k; draw(); }
  function menu(id) {
    const f = store.get(id); if (!f) return;
    const opt = (l, fn, danger) => `<button class="btn" style="width:100%;text-align:left;${danger ? 'color:var(--loss)' : ''}" onclick="${fn};Oy.closeModal()">${l}</button>`;
    modal(f.name, `<p class="tag" style="margin:-8px 0 12px">${roleTxt[f.role] || ''}</p><div style="display:flex;flex-direction:column;gap:8px">
      ${opt('Profilini aç', `location.hash='#/player/${id}'`)}
      ${f.role !== 'mine' ? opt('Benim oyuncum yap', `Oy.store.setMine(${id})`) : ''}
      ${f.role === 'other' ? opt('Takım arkadaşı olarak işaretle', `Oy.store.setRole(${id},'team')`) : ''}
      ${f.role === 'team' ? opt('Yalnızca takipte', `Oy.store.setRole(${id},'other')`) : ''}
      ${opt('Takipten çıkar', `Oy.store.unfollow(${id})`, true)}</div>`);
  }
  function addModal() {
    modal('Oyuncu ekle', `<div class="picker"><input placeholder="Oyuncu ara (en az 2 harf)…" autocomplete="off" oninput="Oy.search(this.value,'oyAddR')" aria-label="Oyuncu ara"></div>
      <div id="oyAddR" style="margin-top:12px;max-height:55vh;overflow:auto"></div>`);
  }
  // move the list to another device: a short code or a link (KxM.packFollows; no server involved)
  const code = () => M.packFollows(store.follows);
  const shareUrl = () => location.origin + location.pathname + '#/takip?k=' + code();
  async function copyCode() {
    const c = code();
    try { await navigator.clipboard.writeText(c); toast('Kod kopyalandı. Diğer cihazda Takip › Kod gir.'); }
    catch (e) { modal('Takip kodu', `<p class="muted">Kopyalayıp diğer cihazda “Kod gir”e yapıştırın.</p><textarea class="oy-code" readonly onclick="this.select()">${esc(c)}</textarea>`); }
  }
  async function shareLink() {
    const u = shareUrl();
    if (navigator.share) { try { await navigator.share({ title: 'Kortex takip listesi', url: u }); return; } catch (e) { if (e && e.name === 'AbortError') return; } }
    try { await navigator.clipboard.writeText(u); toast('Link kopyalandı. Diğer cihazda açınca liste eklenir.'); }
    catch (e) { modal('Takip linki', `<p class="muted">Linki diğer cihazda açın.</p><textarea class="oy-code" readonly onclick="this.select()">${esc(u)}</textarea>`); }
  }
  function codeModal() {
    modal('Kod gir', `<p class="muted">Diğer cihazdaki “Kodu kopyala” ile aldığınız kodu (ya da linki) yapıştırın. Mevcut listeye eklenir.</p>
      <textarea id="oyCode" class="oy-code" placeholder="K2-…"></textarea><div id="oyCodeErr"></div>
      <button class="btn an-go" style="margin-top:10px" onclick="Oy.applyCode()">Ekle</button>`);
  }
  // fetch names for code entries, add the new ones; returns how many were added
  async function importFollows(E) {
    const add = E.filter(e => !store.isFollowed(e.id));
    const R = await Promise.all(add.map(e => player(e.id).then(d => ({ e, d })).catch(() => ({ e, d: null }))));
    let n = 0;
    for (const { e, d } of R) {
      if (!d && !e.name) continue;
      store.follow({ id: e.id, name: d ? d.name : e.name, by: d ? d.by : e.by, club: d ? d.club : '', role: e.r === 'mine' && !store.mine ? 'mine' : e.r === 'other' ? 'other' : 'team' }, true);
      n++;
    }
    return n;
  }
  const codeErr = m => { const el = document.getElementById('oyCodeErr'); if (el) el.innerHTML = `<p class="l">${m}</p>`; };
  async function applyCode() {
    let E = null;
    try { E = M.unpackFollows((document.getElementById('oyCode') || {}).value); } catch (e) { E = null; }
    if (!E) { codeErr('Kod okunamadı. Tamamını kopyaladığınızdan emin olun.'); return; }
    codeErr('<span class="muted">Ekleniyor…</span>');
    const n = await importFollows(E);
    closeModal(); toast(n ? `${n} oyuncu eklendi` : 'Bu oyuncular zaten listede'); rerender();
  }
  // opened from a share link: #/takip?k=K2-… → ask, then add
  async function linkAsk(k) {
    history.replaceState(null, '', '#/takip');
    let E = null;
    try { E = M.unpackFollows(k); } catch (e) { E = null; }
    if (!E) { toast('Linkteki liste okunamadı.'); return; }
    const add = E.filter(e => !store.isFollowed(e.id));
    if (!add.length) { toast('Linkteki oyuncular zaten listede'); return; }
    modal('Takip listesi eklensin mi?', `<p class="muted">Linkte ${add.length} yeni oyuncu var. Mevcut listeye eklenir.</p><div id="oyLinkN" class="tag" style="margin-bottom:12px">…</div>
      <div class="flex" style="justify-content:flex-end"><button class="btn" onclick="Oy.closeModal()">Vazgeç</button><button class="btn an-go" id="oyLinkGo">Ekle</button></div>`);
    document.getElementById('oyLinkGo').onclick = async () => { const n = await importFollows(E); closeModal(); toast(`${n} oyuncu eklendi`); rerender(); };
    const names = await Promise.all(add.map(e => player(e.id).then(d => d.name).catch(() => null)));
    const el = document.getElementById('oyLinkN'); if (el) el.textContent = names.filter(Boolean).join(', ');
  }

  window.Oy = { store, tabs, oyuncum, sozluk, profileExtra, takip, setPer, search, addAs, followFromPage, followBtn, toggleFollow, sel, filter, menu, addModal,
    copyCode, shareLink, codeModal, applyCode, closeModal, klasmanOf };
})();
