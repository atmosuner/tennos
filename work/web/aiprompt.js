// Profile "Değerlendir" prompt, shared by the browser (shown under "Promptu Kopyala") and the
// worker (POST /ai/profile builds it from D1, so the browser never sends prompt text).
// Input: the dbcore `player` route result. Keep it pure: no DOM, no window.
//
// F-106 (evidence-labelled): only cleaned numbers go in (no player, opponent or club names);
// every fact carries its n and the A-00 confidence label (CONF below = metrics.js conf());
// the answer has five fixed sections: Gözlenen, İstatistiksel bulgu, Yorum, Öneri, Güven.
(function (root) {
'use strict';
const DAY = 864e5;
// A-00: n<5 yetersiz · 5–9 (or RD>85) düşük · 10–29 orta · ≥30 yüksek (tests check = KxM.conf)
const CONF = { min: 5, low: 10, mid: 30, rd: 85 };
function confLabel(n, rd) {
  if (n == null || n < CONF.min) return 'yetersiz veri';
  if (n < CONF.low || (rd != null && rd > CONF.rd)) return 'düşük';
  if (n < CONF.mid) return 'orta';
  return 'yüksek';
}
const dayOf = s => { const x = /(\d{1,2})\.(\d{1,2})\.(\d{4})/.exec(s || ''); return x ? Date.UTC(+x[3], x[2] - 1, +x[1]) / DAY : null; };
const r0 = x => Math.round(x);
const sg = x => (x > 0 ? '+' : '') + r0(x);
const sets = s => (s || '').trim().split(/\s+/).map(t => t.split('-').map(Number)).filter(p => p.length === 2 && p.every(v => !isNaN(v)));

// facts from the player route; today = UTC day number (browser and worker agree on the day)
function profileFacts(d, today) {
  const r = d.rating || {}, b = d.player || {};
  const rd = r.rating_rd;
  const C = (d.recentMatches || []).filter(m => m.resultType === 'completed').map(m => Object.assign({ day: dayOf(m.date) }, m));
  const H = (d.ratingHistory || []).map(h => ({ day: dayOf(h.match_date), de: h.rating_after - h.rating_before }));
  const win = months => {
    const start = today - Math.floor(months * 30.44);
    const M = C.filter(m => m.day != null && m.day > start), w = M.filter(m => m.won).length;
    const de = H.filter(h => h.day != null && h.day > start).reduce((a, h) => a + h.de, 0);
    return { n: M.length, w, l: M.length - w, de: r0(de), M };
  };
  const w3 = win(3), w12 = win(12);
  // opponent level by match-day Elo (±80, as the Gelişim card)
  const band = { g: [0, 0], d: [0, 0], z: [0, 0] };
  for (const m of w12.M) {
    if (m.opponentRating == null || m.viewerRating == null) continue;
    const diff = m.opponentRating - m.viewerRating, k = diff >= 80 ? 'g' : diff <= -80 ? 'z' : 'd';
    band[k][m.won ? 0 : 1]++;
  }
  // deciding sets and set tie-breaks (7-6) in 12 months
  let dec = [0, 0], tb = [0, 0];
  for (const m of w12.M) {
    const S = sets(m.score); if (!S.length) continue;
    if (S.length >= 3) dec[m.won ? 0 : 1]++;
    for (const [a, c] of S) if ((a === 7 && c === 6) || (a === 6 && c === 7)) tb[a > c ? 0 : 1]++;
  }
  const last10 = C.slice(0, 10), f10w = last10.filter(m => m.won).length;
  const rated10 = last10.filter(m => m.opponentRating != null && m.viewerRating != null);
  const oppGap = rated10.length ? r0(rated10.reduce((a, m) => a + m.opponentRating - m.viewerRating, 0) / rated10.length) : null;
  const all = d.recentMatches || [];
  const wo = all.filter(m => m.resultType !== 'completed').length;
  return {
    by: b.birth_year || r.birth_year || null, gender: b.gender || r.gender || '', ag: r.age_group || null,
    elo: r.adj_rating != null ? r0(r.adj_rating) : r.rating != null ? r0(r.rating) : null,
    peak: r.peak_rating != null ? r0(r.peak_rating) : null, rd: rd != null ? r0(rd) : null,
    pct: r.adj_pct, pctN: r.adj_n, agRank: r.age_group_rank,
    ageGrowth: r.adj_rating != null && r.rating != null ? r0(r.adj_rating - r.rating) : null,
    career: { w: r.wins || 0, l: r.losses || 0, first: (r.first_match_date || '').split('.')[2] || null },
    w3, w12, band, dec, tb, wo,
    f10: { n: last10.length, w: f10w, l: last10.length - f10w, oppGap },
  };
}

function buildPromptFromFacts(F, rd) {
  const c = n => `n=${n}, güven: ${confLabel(n, rd)}`;
  const gm = (w, l) => `${w}G ${l}M`;
  const line = (label, w, l) => { const n = w + l; return n < CONF.min ? `${label}: ${gm(w, l)} (n=${n}, yetersiz veri — bulgu yapma)` : `${label}: ${gm(w, l)} (${c(n)})`; };
  const bandTxt = [['Kendinden güçlü rakip (≥80 Elo üstü)', 'g'], ['Denk rakip (±80)', 'd'], ['Zayıf rakip (≥80 Elo altı)', 'z']]
    .map(([l, k]) => '- ' + line(l, F.band[k][0], F.band[k][1])).join('\n');
  return `Sen Türk junior tenisinde veriye dayalı çalışan bir analistsin. Aşağıdaki SAYILAR dışında bilgi yok: oyuncunun, rakiplerin ve kulübün adı, teknik ya da oyun stili verisi verilmedi. Kısa, dürüst ve temkinli yaz; övgü ve dolgu cümle yok.

## OYUNCU
- ${F.by ? F.by + ' doğumlu' : 'Doğum yılı bilinmiyor'}${F.gender ? ' · ' + F.gender : ''}${F.ag ? ' · ' + F.ag + ' yaş kategorisi' : ''}
- Kariyer: ${gm(F.career.w, F.career.l)} tamamlanan maç${F.career.first ? ', ilk maç ' + F.career.first : ''}; W.O./yarıda kalan ${F.wo} maç (Elo'ya sayılmaz)

## SEVİYE (bugün)
- Elo: ${F.elo ?? '—'}${F.rd != null ? ' (belirsizlik ±' + F.rd + ')' : ''}${F.peak != null ? ' · maçlardan ulaşılan en yüksek ' + F.peak : ''}
- Yaşına göre seviye: ${F.pct != null ? `aynı cinsiyetten ±6 ay yaşıtlarının %${F.pct}'inden iyi${F.pctN ? ' (havuz ' + F.pctN + ' oyuncu)' : ''}` : 'yetersiz veri'}
- Kategori Elo sırası: ${F.agRank != null ? '#' + F.agRank : 'yok (son 12 ayda maç yok)'}
- Yaş gelişimi: çocuklar büyüdükçe güçlenir; Elo maç yapmadan da yılda ~120 artar. Son maçtan bu yana yaş katkısı ${F.ageGrowth != null ? sg(F.ageGrowth) : '—'}.

## DÖNEMLER (tamamlanan maçlar; Elo = yalnızca maçlardan gelen değişim, yaş katkısı hariç)
- Son 3 ay: ${gm(F.w3.w, F.w3.l)} · maçlardan Elo ${sg(F.w3.de)} (${c(F.w3.n)})
- Son 12 ay: ${gm(F.w12.w, F.w12.l)} · maçlardan Elo ${sg(F.w12.de)} (${c(F.w12.n)})
- Son ${F.f10.n} maç: ${gm(F.f10.w, F.f10.l)}${F.f10.oppGap != null ? ' · rakiplerin maç günü Elo farkı ortalama ' + sg(F.f10.oppGap) : ''} (${c(F.f10.n)})

## RAKİP SEVİYESİNE GÖRE (son 12 ay, maç günü Elo'ları)
${bandTxt}

## YAKIN MAÇLAR (son 12 ay)
- ${line('Üçüncü sete / maç tie-break\'ine giden maçlar', F.dec[0], F.dec[1])}
- ${line('7-6 biten setler', F.tb[0], F.tb[1])}

## KURALLAR
- Yalnızca yukarıdaki sayıları kullan; yeni sayı hesaplama, yüzde türetme, tahmin uydurma.
- "Yetersiz veri" ya da "düşük" güvenli satırlardan kesin sonuç çıkarma; gerekiyorsa "veri az" de.
- Oyuncu, rakip ya da kulüp adı yazma (verilmedi). Teknik, stil, fizik ya da "mental" yorum yapma.
- Seviye etiketi (il düzeyi, milli takım adayı vb.) verme; seviye için yalnızca yaşıt yüzdesini ve Elo sırasını kullan.
- Kendinden güçlü rakibe yenilmek beklenen sonuçtur; zayıflık sayma.
- Kura ve rakip seçilemez; öneriler yalnızca turnuva seçimi (kademe), turnuva/maç sayısı ve hedef üzerinden olsun.

## ÇIKTI (tam olarak bu beş başlık, bu sırada; toplam ~220 kelime)

**Gözlenen**
3–4 madde. Verideki en önemli gerçekler, sayısı ve n'i ile.

**İstatistiksel bulgu**
2–3 madde. İki satırın karşılaştırmasından çıkan örüntü; her maddenin sonunda (n=…, güven: …). Yetersiz veri olan satırdan bulgu yapma.

**Yorum**
2–3 temkinli cümle: bu sayılar ne anlama gelebilir, ne anlama gelmez.

**Öneri**
3 madde, yalnızca rekabet seçimleri: hangi kademede turnuva, kaç turnuva ya da maç, hangi sonuç hedefi. Her biri ölçülebilir (ör. "6 ayda güçlü sahalı 3 Kategori 1 turnuvası; kendinden güçlü rakiple en az 8 maç").

**Güven**
Tek satır: genel güven (yüksek / orta / düşük) ve nedeni (maç sayısı, belirsizlik).`;
}

function buildProfilePrompt(id, d, today) {
  if (today == null) today = Math.floor(Date.now() / DAY);
  const F = profileFacts(d, today);
  return buildPromptFromFacts(F, F.rd);
}
root.buildProfilePrompt = buildProfilePrompt;
root.KxAiPrompt = { CONF, confLabel, profileFacts, SECTIONS: ['Gözlenen', 'İstatistiksel bulgu', 'Yorum', 'Öneri', 'Güven'] };
})(typeof globalThis !== 'undefined' ? globalThis : this);
