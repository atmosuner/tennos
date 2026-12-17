// Kortex metric layer: pure functions shared by every screen (no DOM, no fetch).
// Definitions follow docs/product/ANALYTICS_SPECIFICATION.md (A-00…A-11); the design
// package's reference/extract.py computed the drawn numbers the same way.
// Inputs are the existing routes: /elo_report rows (rating_before/after, expected) and
// /player recentMatches (match-day Elo of both sides, score, tournament).
// Loaded by index.html and by tests/test_metrics.py (node), so keep it DOM-free.
(function (root) {
  'use strict';
  const DAY = 864e5;

  // ---------- number and text formatting (Turkish) ----------
  const intTR = x => (x == null || isNaN(x)) ? '—' : Math.round(x).toLocaleString('de-DE');   // 2.021
  const decTR = (x, d = 1) => (x == null || isNaN(x)) ? '—' : (+x).toFixed(d).replace('.', ',');  // 1,7
  // signed: +274, −1 (U+2212), ±0; with decimals +3,5
  function sgn(x, d = 0) {
    if (x == null || isNaN(x)) return '—';
    const v = d ? Math.round(x * 10 ** d) / 10 ** d : Math.round(x);
    const s = d ? Math.abs(v).toFixed(d).replace('.', ',') : intTR(Math.abs(v));
    return (v > 0 ? '+' : v < 0 ? '−' : '±') + s;
  }
  const pctTR = p => (p == null || isNaN(p)) ? '—' : '%' + Math.round(p);
  // "%93'ünden" — ablative suffix after a Turkish-read percentage
  const ABL_UNIT = { 1: 'inden', 2: 'sinden', 3: 'ünden', 4: 'ünden', 5: 'inden', 6: 'sından', 7: 'sinden', 8: 'inden', 9: 'undan' };
  const ABL_TENS = { 1: 'undan', 2: 'sinden', 3: 'undan', 4: 'ından', 5: 'sinden', 6: 'ından', 7: 'inden', 8: 'inden', 9: 'ından' };
  function pctAbl(p) {
    p = Math.round(p);
    if (p === 100) return "%100'ünden";
    if (p === 0) return "%0'ından";
    const d = p % 10, suf = d === 0 ? ABL_TENS[p / 10] : ABL_UNIT[d];
    return `%${p}'${suf}`;
  }
  const MON = ['Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara'];
  const MON_LONG = ['Ocak', 'Şubat', 'Mart', 'Nisan', 'Mayıs', 'Haziran', 'Temmuz', 'Ağustos', 'Eylül', 'Ekim', 'Kasım', 'Aralık'];
  // 'dd.mm.yyyy' (or dd-mm-yyyy) → UTC day number
  function dayOf(s) {
    const m = /(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{4})/.exec(s || '');
    return m ? Math.round(Date.UTC(+m[3], +m[2] - 1, +m[1]) / DAY) : null;
  }
  const dayToDate = d => new Date(d * DAY);
  const dshort = s => { const d = dayOf(s); if (d == null) return ''; const t = dayToDate(d); return `${t.getUTCDate()} ${MON[t.getUTCMonth()]}`; };
  const dlong = d => { const t = dayToDate(d); return `${t.getUTCDate()} ${MON_LONG[t.getUTCMonth()]} ${t.getUTCFullYear()}`; };
  // data version '20261215104009' → day number (the "today" of every window)
  function versionDay(v) {
    const m = /^(\d{4})(\d{2})(\d{2})/.exec(String(v || ''));
    return m ? Math.round(Date.UTC(+m[1], +m[2] - 1, +m[3]) / DAY) : Math.floor(Date.now() / DAY);
  }
  // "TED TENİS ESKRİM DAĞCILIK" → "Ted Tenis Eskrim Dağcılık" (Turkish i/ı aware)
  const KEEP_UP = new Set(['TED', 'MTB', 'TŞ', 'ODTÜ', 'TOBB', 'ENKA', 'İTÜ', 'ODTU', 'GSK', 'SK', 'TK', 'TSK']);
  // İ-KORT names are upper case and often typed with a plain "I" where Turkish needs "İ"
  // (NEHIR for NEHİR). Per word, the spelling most players in the data use wins; a word
  // nobody writes with "İ" keeps "ı" (YILMAZ). Display only: stored names never change.
  let NAME_FIX = new Map();
  function nameFixMap(counts) {
    const out = new Map();
    counts.forEach((n, w) => {
      const pos = []; for (let i = 0; i < w.length; i++) if (w[i] === 'I') pos.push(i);
      if (!pos.length || pos.length > 6) return;
      let best = w, bestN = n;
      for (let m = 1; m < (1 << pos.length); m++) {
        const ch = w.split(''); pos.forEach((p, k) => { if (m & (1 << k)) ch[p] = 'İ'; });
        const v = ch.join(''), c = counts.get(v) || 0;
        if (c > bestN) { best = v; bestN = c; }
      }
      if (best !== w) out.set(w, best);
    });
    return out;
  }
  function setNameFix(m) { NAME_FIX = m instanceof Map ? m : new Map(); }
  function titleTR(s) {
    return String(s || '').trim().toLocaleUpperCase('tr').split(/\s+/).map(w => {
      w = NAME_FIX.get(w) || w;
      if (KEEP_UP.has(w)) return w;
      const low = w.replace(/İ/g, 'i').replace(/I/g, 'ı').toLowerCase();
      const f = low[0]; if (!f) return '';
      return ({ i: 'İ', ı: 'I' }[f] || f.toUpperCase()) + low.slice(1);
    }).join(' ');
  }
  const initials = name => titleTR(name).split(' ').filter(Boolean).map(w => w[0]).slice(0, 2).join('').toLocaleUpperCase('tr');

  // ---------- A-00 confidence ----------
  // n<5 yetersiz · 5–9 (or RD>85, or idle) düşük · 10–29 orta · ≥30 yüksek
  function conf(n, rd, active) {
    if (n == null || n < 5) return { key: 'yetersiz', label: 'Yetersiz veri', color: '#5A6676' };
    if (n < 10 || (rd != null && rd > 85) || active === false) return { key: 'dusuk', label: 'Düşük güven', color: '#8A5A12' };
    if (n < 30) return { key: 'orta', label: 'Orta güven', color: '#2B5FD9' };
    return { key: 'yuksek', label: 'Yüksek güven', color: '#17704A' };
  }

  // ---------- Player experience (pxp-1) ----------
  // Mirror of work/player_experience.py (tests/test_player_experience.py). Experience = observed
  // completed matches in Kortex: not strength (Elo), not rating reliability (ELO_CONF).
  // Only result_type 'completed' counts (no walkover/bye/retirement/placeholder); no time
  // component, so inactivity never lowers it.
  const EXPERIENCE={VERSION:'pxp-1',COUNTED:['completed'],
    LEVELS:[[50,'highly_experienced','Çok deneyimli'],[30,'experienced','Deneyimli'],[20,'established','Yerleşen'],
      [10,'intermediate','Orta deneyimli'],[5,'developing','Gelişen'],[0,'beginner','Başlangıç']],
    UNAVAILABLE:['unavailable','Bilinmiyor'],
    BANDS:[0,1,5,10,20,30,50,75,100,150,250],
    BAND_LABELS:['0','1-4','5-9','10-19','20-29','30-49','50-74','75-99','100-149','150-249','250+']};
  const expCount = n => (typeof n === 'number' && Number.isInteger(n) && n >= 0) ? n : null;
  // ms: match objects ({resultType} from /player, or {result_type}) or plain result_type strings
  function completedCount(ms) {
    let c = 0;
    for (const m of ms || []) {
      const t = m != null && typeof m === 'object' ? (m.resultType ?? m.result_type) : m;
      if (EXPERIENCE.COUNTED.includes(t)) c++;
    }
    return c;
  }
  function experience(n) {
    const v = expCount(n), E = EXPERIENCE;
    const lv = v == null ? null : E.LEVELS.find(l => v >= l[0]);
    return lv ? { n: v, level: lv[1], label: lv[2], version: E.VERSION }
      : { n: null, level: E.UNAVAILABLE[0], label: E.UNAVAILABLE[1], version: E.VERSION };
  }
  function experienceBand(n) {
    const v = expCount(n); if (v == null) return null;
    let i = 0; while (i + 1 < EXPERIENCE.BANDS.length && v >= EXPERIENCE.BANDS[i + 1]) i++;
    return EXPERIENCE.BAND_LABELS[i];
  }

  // ---------- Elo confidence index (eci-1) ----------
  // Score 0–100 is computed by build_ratings.py (work/elo_confidence.py, shadow RD) and
  // stored as player_ratings.elo_conf as of the build day. Levels, provisional and reason
  // codes are mirrored here (tests/test_mirrors.py). Display only: never feeds Elo or Analiz.
  const ELO_CONF={VERSION:'eci-1',PROV:15,LIMITED:30,LONG_IDLE:180,RECENT:60,
    LEVELS:[[90,'very_high','Çok yüksek'],[75,'high','Yüksek'],[60,'moderate','Orta'],[40,'low','Düşük'],[0,'very_low','Çok düşük']]};
  const ELO_CONF_TEXT = {
    very_high: 'Elo değeri yakın tarihli ve yeterli sayıda maçla destekleniyor.',
    high: 'Elo değeri büyük ölçüde güvenilir; yeni maçlar onu az değiştirir.',
    moderate: 'Elo kullanılabilir ama maç geçmişi ve belirsizlik nedeniyle temkinli okunmalı.',
    low: 'Yakın tarihli maç kanıtı sınırlı; Elo yeni sonuçlarla belirgin değişebilir.',
    very_low: 'Elo şu an zayıf bir tahmin; birkaç maçla çok değişebilir.',
  };
  // sc: elo_conf (0–100 or null); n: rated matches; idle: days since the last match
  function eloConf(sc, n, idle) {
    const C = ELO_CONF;
    if (sc == null || isNaN(sc)) return { score: null, level: 'unavailable', label: 'Hesaplanamadı', provisional: true, reasons: ['NO_RATED_MATCHES'], text: 'Henüz reytingli maç yok.', version: C.VERSION };
    const lv = C.LEVELS.find(l => sc >= l[0]);
    n = n || 0;
    const reasons = [];
    if (n < C.PROV) reasons.push('PROVISIONAL_RATING');
    else if (n < C.LIMITED) reasons.push('LIMITED_MATCH_HISTORY');
    if (idle != null && idle > C.LONG_IDLE) reasons.push('LONG_INACTIVITY');
    else if (idle != null && idle <= C.RECENT) reasons.push('RECENT_MATCH_EVIDENCE');
    if (sc >= C.LEVELS[0][0]) reasons.push('RATING_WELL_ESTABLISHED');
    else if (sc < C.LEVELS[3][0]) reasons.push('HIGH_RATING_UNCERTAINTY');
    const why = [];
    if (n < C.PROV) why.push(`henüz ${n} reytingli maç (geçici reyting, ${C.PROV} maçtan sonra oturur)`);
    if (idle != null && idle > C.LONG_IDLE) why.push(`son maçtan bu yana ${idle} gün geçti`);
    return { score: Math.round(sc), level: lv[1], label: lv[2], provisional: n < C.PROV, reasons, version: C.VERSION,
      text: ELO_CONF_TEXT[lv[1]] + (why.length ? ' Neden: ' + why.join('; ') + '.' : '') };
  }

  // ---------- games: elo_report rows joined with the match list ----------
  function tierOf(cat) {
    cat = cat || '';
    if (cat.startsWith('Haftasonu')) return 'Haftasonu';
    if (cat === 'Kategori 2') return 'Kat.2';
    if (cat === 'Kategori 1') return 'Kat.1';
    if (['Super kategori', 'MTB', 'Milli Takım Belirleme', 'Türkiye Şampiyonası'].includes(cat)) return 'Süper/MTB/TŞ';
    return 'Diğer';
  }
  // sets of a viewer-oriented score string "6-4 7-6(5-3) 10-8"
  function setsOfScore(score) {
    return String(score || '').split(/\s+/).map(p => /^(\d+)-(\d+)/.exec(p)).filter(Boolean).map(m => [+m[1], +m[2]]);
  }
  // close: 3 sets, a match tie-break (always the 3rd set) or a set decided by ≤1 game;
  // dominant: straight sets, each by ≥3 games in a set to 6 (≥2 in a short set to 4, whose
  // winner has ≤5 games); mid: everything else ('')
  function closeness(score) {
    const S = setsOfScore(score);
    if (!S.length) return null;
    if (S.length >= 3 || S.some(([a, b]) => Math.abs(a - b) <= 1)) return 'close';
    if (S.length === 2 && S.every(([a, b]) => Math.abs(a - b) >= (Math.max(a, b) <= 5 ? 2 : 3))) return 'dom';
    return '';
  }
  // tie-breaks in a score (player's view): a set ending 7-6 or, in short sets to 4, 5-4 is a set
  // tie-break; a deciding 3rd set of 10+ (2 clear) is a match tie-break, and so is a 7-point one
  // (7-x, 2 clear) after two short sets. The score has no tie-break points, only who won it.
  function tiebreaks(score) {
    const S = setsOfScore(score), out = [];
    const short = S.length >= 2 && S.slice(0, 2).every(([a, b]) => Math.max(a, b) <= 5);
    S.forEach(([a, b], i) => {
      const hi = Math.max(a, b), lo = Math.min(a, b);
      if (i === 2 && hi - lo >= 2 && (hi >= 10 || (short && hi >= 7))) out.push({ kind: 'match', won: a > b });
      else if ((hi === 7 && lo === 6) || (short && hi === 5 && lo === 4)) out.push({ kind: 'set', won: a > b });
    });
    return out;
  }
  // tie-break record over games G (from a day on): set and match tie-breaks, [won, lost]
  function tbStats(G, fromDay) {
    const r = { set: [0, 0], match: [0, 0] };
    for (const g of G) if (fromDay == null || g.d > fromDay) for (const t of tiebreaks(g.score)) r[t.kind][t.won ? 0 : 1]++;
    return r;
  }
  const scoreTxt = s => String(s || '').replace(/(\d)-(\d)/g, '$1–$2');
  const STAGE = { 'Ana Tablo': 'Ana tablo', 'Eleme': 'Eleme', 'Haftasonu Grup': 'Grup', 'Final': 'Final', 'Teselli': 'Teselli' };
  const stageTR = s => STAGE[s] || s || '';

  // eloRows: /elo_report rows (chronological). matches: /player recentMatches (any order).
  function buildGames(eloRows, matches) {
    const pool = {};
    for (const m of matches || []) (pool[m.date + '|' + m.opponentId] = pool[m.date + '|' + m.opponentId] || []).push(m);
    return (eloRows || []).map((r, i) => {
      const c = pool[r.date + '|' + r.opponentId] || [];
      let j = c.findIndex(m => m.won === !!r.won); if (j < 0) j = 0;
      const m = c.splice(j, 1)[0] || null;
      const g = {
        i, date: r.date, d: dayOf(r.date), won: !!r.won, exp: r.expected, rb: r.before, ra: r.after,
        delta: r.after - r.before, opp: r.opponentId, oname: r.opponentName,
        tid: r.tournamentId, tname: r.tournamentName, cat: r.category, tier: tierOf(r.category),
        stage: r.stage, score: r.score || (m && m.score) || '', ageGroup: r.ageGroup,
      };
      g.orb = m && m.opponentRating != null ? m.opponentRating : null;   // opponent's Elo going into the match day
      g.myrb = m && m.viewerRating != null ? m.viewerRating : null;
      g.matchId = m ? m.matchId : null;
      g.city = m ? m.city : null;
      g.close = closeness(g.score);
      g.upset = g.won && g.orb != null && g.orb - g.rb >= 50;          // won against ≥50 higher
      return g;
    });
  }
  const ratingAt = (G, day) => { let v = null; for (const g of G) if (g.d <= day) v = g.ra; return v; };

  // ---------- A-01…A-06 period window (3 / 6 / 12 months) ----------
  // adj: displayed Elo (adj_rating) replaces the end value, as on every Kortex screen
  function windowStats(G, months, today, adj) {
    const start = today - Math.floor(months * 30.44);
    const inw = G.filter(g => g.d > start && g.d <= today);
    let before = ratingAt(G, start);
    if (before == null && inw.length) before = inw[0].rb;
    let now = ratingAt(G, today);
    if (adj != null && now != null) now = adj;
    const n = inw.length, w = inw.filter(g => g.won).length;
    const exp = inw.reduce((s, g) => s + g.exp, 0);
    const bands = { g: [0, 0], d: [0, 0], z: [0, 0] }, bexp = { g: 0, d: 0, z: 0 }, bdelta = { g: 0, d: 0, z: 0 };
    for (const g of inw) {
      if (g.orb == null) continue;
      const diff = g.orb - g.rb, k = diff >= 80 ? 'g' : diff <= -80 ? 'z' : 'd';
      bands[k][g.won ? 0 : 1]++; bexp[k] += g.exp; bdelta[k] += g.delta;
    }
    const cl = inw.filter(g => g.close === 'close'), clw = cl.filter(g => g.won).length;
    const tiers = {};
    for (const g of inw) { const t = tiers[g.tier] = tiers[g.tier] || [0, 0, 0]; t[g.won ? 0 : 1]++; t[2] += g.delta; }
    const withOrb = inw.filter(g => g.orb != null);
    return {
      months, n, w, l: n - w, exp: Math.round(exp * 10) / 10, xa: Math.round((w - exp) * 10) / 10,
      from: before, to: now, delta: (before != null && now != null) ? now - before : null,
      bands, bexp, bdelta,
      close: [clw, cl.length - clw],
      domw: inw.filter(g => g.close === 'dom' && g.won).length, doml: inw.filter(g => g.close === 'dom' && !g.won).length,
      midw: inw.filter(g => g.close === '' && g.won).length, midl: inw.filter(g => g.close === '' && !g.won).length,
      tiers, oppavg: withOrb.length ? Math.round(withOrb.reduce((s, g) => s + g.orb, 0) / withOrb.length) : null,
      upsets: inw.filter(g => g.upset).length, games: inw,
    };
  }
  // Elo drift from age alone (~120 / year)
  const drift = months => Math.round(120 * months / 12);

  // ---------- form, series, since-last-visit ----------
  function form(G, k = 10) {
    const last = G.slice(-k);
    const w = last.filter(g => g.won).length, e = last.reduce((s, g) => s + g.exp, 0);
    return { list: last.map(g => g.won), n: last.length, w, l: last.length - w, exp: Math.round(e * 10) / 10, xa: Math.round((w - e) * 10) / 10 };
  }
  // 13 month-end points ending today (last point = displayed Elo)
  function monthlySeries(G, today, adj, count = 13) {
    const t = dayToDate(today), out = [];
    for (let k = count - 1; k >= 0; k--) {
      const y = t.getUTCFullYear(), mo = t.getUTCMonth() - k;
      let end = Math.round(Date.UTC(y, mo + 1, 0) / DAY);          // last day of that month
      if (k === 0) end = today;
      const dd = dayToDate(end);
      const v = ratingAt(G, end);
      out.push({ day: end, y: dd.getUTCFullYear(), m: dd.getUTCMonth(), v: v == null ? (G.length ? G[0].rb : null) : v });
    }
    if (adj != null && out.length) out[out.length - 1].v = adj;
    return out;
  }
  // games since a stored snapshot (day number); null snapshot → none
  function sinceVisit(G, sinceDay, adj) {
    if (sinceDay == null) return null;
    const S = G.filter(g => g.d > sinceDay);
    const w = S.filter(g => g.won).length;
    const elo = S.length ? ((adj != null ? adj : S[S.length - 1].ra) - S[0].rb) : 0;
    return { games: S, n: S.length, w, l: S.length - w, elo, upsets: S.filter(g => g.upset).length };
  }

  // ---------- klasman (A-11) ----------
  // weekly list → computed rank: players of the same list/gender with more points + 1
  // ---- klasman simulator (12 yaş, best-6 singles results; docs/UI.md) ----
  // new total after one more counted singles result worth g; the lowest drops out when all slots are full
  function simNew(base, counted, g, slots = 6) {
    if (counted.length < slots) return base + g;
    const lo = Math.min(...counted);
    return g > lo ? base - lo + g : base;
  }
  // İ-KORT "Klasman Puan Detayları" rows → singles results (doubles sections skipped)
  function simDetail(j) {
    const out = []; let sec = '';
    ((j && j.rows) || []).forEach(r => {
      if (r.type === 'header') { sec = r.cells[0] || ''; return; }
      if (/Çift/i.test(sec) || !/Puan/i.test(sec)) return;
      const c = r.cells, pts = +c[5];
      if (c[5] === '' || !Number.isFinite(pts)) return;
      out.push({ day: dayOf(c[1]), wk: (/\((\d+)\)/.exec(c[1]) || [])[1], name: c[2] || '', club: c[3] || '', kat: c[4] || '', pts, counted: !!r.counted, sec });
    });
    return out;
  }

  function klasmanRank(points, list) {
    if (points == null || !list) return null;
    return { rank: list.filter(p => p > points).length + 1, total: list.length };
  }

  // ---------- chart helpers ----------
  // polyline points for values in a box; returns {pts, ticks}
  function niceTicks(lo, hi, n = 3) {
    const span = Math.max(1, hi - lo), raw = span / (n - 1);
    const mag = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map(x => x * mag).find(x => x >= raw) || raw;
    const a = Math.floor(lo / step) * step, out = [];
    for (let v = a; out.length < n + 2 && v <= hi + step; v += step) out.push(v);
    return out;
  }
  function polyline(vals, x0, x1, y0, y1, lo, hi) {
    const n = vals.length;
    return vals.map((v, i) => {
      const x = n === 1 ? x1 : x0 + (x1 - x0) * i / (n - 1);
      const y = y1 - (v - lo) * (y1 - y0) / ((hi - lo) || 1);
      return [Math.round(x), Math.round(y)];
    });
  }

  // Takip move code. K2: ids in base 36, role suffix B (benim) / T (takım), joined by "-":
  // "K2-3u0pB-3jhkT-3k92". Names come from the player data on import. KX1 (older, base64 JSON
  // with names) is still read. Also accepts a pasted share link (…#/takip?k=K2-…).
  function packFollows(F) {
    return 'K2-' + F.map(f => (+f.id).toString(36) + (f.role === 'mine' ? 'B' : f.role === 'team' ? 'T' : '')).join('-');
  }
  function unpackFollows(v) {
    v = String(v || '').trim();
    const m = v.match(/[?&]k=([^&\s]+)/); if (m) v = decodeURIComponent(m[1]);
    if (/^KX1\./.test(v)) {
      const F = JSON.parse(decodeURIComponent(escape(atob(v.slice(4)))));
      return F.map(([id, name, by, r]) => ({ id: +id, name, by: by || null, r: r === 1 ? 'mine' : r ? 'team' : 'other' }));
    }
    const k = v.replace(/\s+/g, '').match(/^K2-(.+)$/i);
    if (!k) return null;
    const out = [], seen = new Set();
    for (const t of k[1].split('-')) {
      const x = t.match(/^([0-9a-z]+?)([BT]?)$/);
      if (!x) return null;
      const id = parseInt(x[1], 36);
      if (!(id > 0) || seen.has(id)) continue;
      seen.add(id); out.push({ id, r: x[2] === 'B' ? 'mine' : x[2] === 'T' ? 'team' : 'other' });
    }
    return out.length ? out : null;
  }

  root.KxM = {
    intTR, decTR, sgn, pctTR, pctAbl, MON, MON_LONG, dayOf, dayToDate, dshort, dlong, versionDay, titleTR, initials,
    conf, ELO_CONF, eloConf, EXPERIENCE, experience, experienceBand, completedCount, tierOf, setsOfScore, closeness, scoreTxt, stageTR, buildGames, ratingAt, windowStats, drift, form,
    tiebreaks, tbStats,
    monthlySeries, sinceVisit, klasmanRank, simNew, simDetail, nameFixMap, setNameFix, niceTicks, polyline,
    packFollows, unpackFollows,
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
