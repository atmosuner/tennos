// Cloudflare Worker — Groq proxy for the Kortex AI evaluation feature.
//
// Holds the Groq key server-side (as a Secret env var GROQ_API_KEY) so it never
// ships to the browser. Every prompt is built here from fixed templates (/ai/compare from
// numbers, /ai/profile from D1): no endpoint forwards prompt text from the client.
//
// Deploy: CI (.github/workflows/deploy-worker.yml) or `npx wrangler deploy`.
//
// Origin allowlist blocks other websites from spending your Groq quota.

import "./web/dbcore.js"; // defines globalThis.makeDbCore / dbCoreCall / DB_CORE_ROUTES
import "./web/aiprompt.js"; // defines globalThis.buildProfilePrompt

const ALLOWED = new Set([
  "https://atmosuner.github.io",
  "http://localhost:8001",
  "http://127.0.0.1:8001",
]);
// llama-3.3-70b-versatile was retired by Groq (Dec 2026: model_not_found). qwen3.8-27b
// wrote the most natural Turkish in a side-by-side test (gpt-oss-120b leaked English dates
// and did its own arithmetic). Free tier: 1000 requests/day, 8000 tokens/min per model.
const MODEL = "qwen/qwen3.8-27b";
const groqBody = (prompt, maxTokens) => JSON.stringify({
  model: MODEL, messages: [{ role: "user", content: prompt }],
  temperature: 0.3, max_tokens: maxTokens, reasoning_effort: "none",
});

// ---- /ai/compare: compare-screen AI commentary ----
// Takes only the numbers the rule-based analysis computed (never free text), builds the
// prompt here, and edge-caches the answer per hash of those numbers for a day, so the same
// pair on the same data costs one Groq call for everyone and nobody can spend the key on
// arbitrary prompts or poison another pair's cache.
const cs = (v, n = 60) => String(v ?? "").replace(/[\u0000-\u001f<>`]/g, " ").slice(0, n).trim();
const cn = v => { const x = Number(v); return Number.isFinite(x) ? Math.round(x * 100) / 100 : null; };
const pct = v => v == null ? "—" : "%" + Math.round(v * 100);
const sgn = v => v == null ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(Math.round(v));
const dec = v => v == null ? "—" : String(Math.round(v * 10) / 10).replace(".", ",");
function cleanFacts(f) {
  const side = x => ({ n: cn(x?.n), w: cn(x?.w), l: cn(x?.l), opp: cn(x?.opp), exp: cn(x?.exp),
    elo: cn(x?.elo), by: cn(x?.by), pct: cn(x?.pct), d90: cn(x?.d90), d365: cn(x?.d365),
    up: x?.up ? { name: cs(x.up.name, 90), d: cn(x.up.d), ups: (x.up.ups || []).slice(0, 6).map(cn) } : null,
    down: x?.down ? { name: cs(x.down.name, 90), d: cn(x.down.d) } : null });
  return {
    nameA: cs(f?.nameA, 30), nameB: cs(f?.nameB, 30), A: side(f?.A), B: side(f?.B),
    p: cn(f?.p), pElo: cn(f?.pElo), adj: cs(f?.adj, 40), adjTo: f?.adjTo === "B" ? "B" : f?.adjTo === "A" ? "A" : "",
    bands: (f?.bands || []).slice(0, 4).map(b => [cs(b[0], 12), cn(b[1]), cn(b[2]), cn(b[3]), cn(b[4])]),
    h2h: (f?.h2h || []).slice(-6).map(m => ({ date: cs(m.date, 10), win: m.win === "B" ? "B" : "A",
      eloA: cn(m.eloA), eloB: cn(m.eloB), pA: cn(m.pA), ls: cn(m.ls) })),
    sinceA: cn(f?.sinceA), sinceB: cn(f?.sinceB), gap90: cn(f?.gap90), gapNow: cn(f?.gapNow),
    common: f?.common ? { n: cn(f.common.n), aw: cn(f.common.aw), al: cn(f.common.al), bw: cn(f.common.bw), bl: cn(f.common.bl) } : null,
    notes: (f?.notes || []).slice(0, 5).map(x => cs(x, 160)),
  };
}
function comparePrompt(f) {
  const A = f.nameA || "A", B = f.nameB || "B", L = [];
  L.push(`- Bugünkü Elo: ${A} ${f.A.elo}, ${B} ${f.B.elo} (fark ${Math.abs(Math.round((f.A.elo || 0) - (f.B.elo || 0)))}). Yalnızca Elo farkına göre ${A} için kazanma ihtimali ${pct(f.pElo)}. Birleşik Elo modeli (son sonuçlar, oyun payı, deneyim, ara süresi ve kalibrasyonla) ${A} için ${pct(f.p)}${f.adj ? `; en büyük düzeltme: ${f.adj} (${f.adjTo === "A" ? A : B} lehine)` : ""}.`);
  if (f.A.by && f.B.by) L.push(`- Doğum yılı: ${A} ${f.A.by}, ${B} ${f.B.by}. Yaşıtlarına göre (±6 ay) yüzdelik: ${A} ${f.A.pct ?? "—"}, ${B} ${f.B.pct ?? "—"}.`);
  for (const [n, x] of [[A, f.A], [B, f.B]]) if (x.n)
    L.push(`- Son 12 ay ${n}: ${x.n} maç, ${x.w}-${x.l}; rakiplerin ortalama Elo'su ${Math.round(x.opp)}; modelin beklediği galibiyet ${dec(x.exp)} (gerçek ${sgn((x.w || 0) - (x.exp || 0))} fark).`);
  if (f.bands.length) L.push(`- Rakip Elo bandına göre galibiyet (${A} / ${B}): ` + f.bands.map(b => `${b[0]}: ${b[2] ? b[1] + "/" + b[2] : "yok"} / ${b[4] ? b[3] + "/" + b[4] : "yok"}`).join("; ") + ".");
  if (f.h2h.length) {
    const wa = f.h2h.filter(m => m.win === "A").length;
    L.push(`- Aralarındaki maçlar (${A} ${wa} – ${B} ${f.h2h.length - wa}): ` + f.h2h.map(m => `${m.date} ${m.win === "A" ? A : B} kazandı (o gün ${A} ${m.eloA}, ${B} ${m.eloB}; ${A} için ihtimal ${pct(m.pA)}; kaybeden oyunların ${pct(m.ls)}'ini aldı)`).join("; ") + `. Son maçtan bu yana ${A} ${sgn(f.sinceA)}, ${B} ${sgn(f.sinceB)}.`);
  } else L.push(`- Aralarında hiç maç yok.`);
  L.push(`- Elo değişimi: son 3 ay ${A} ${sgn(f.A.d90)}, ${B} ${sgn(f.B.d90)}; son 12 ay ${A} ${sgn(f.A.d365)}, ${B} ${sgn(f.B.d365)} ("—" = o dönemde maç yok).` + (f.gap90 != null ? ` Aradaki fark 3 ay önce ${Math.round(Math.abs(f.gap90))} puandı, bugün ${Math.round(Math.abs(f.gapNow))}.` : ""));
  for (const [n, x] of [[A, f.A], [B, f.B]]) {
    if (x.up) L.push(`- ${n} son dönemdeki en büyük sıçrama: ${x.up.name} (${sgn(x.up.d)})${x.up.ups.length ? `, sürpriz galibiyetler ${x.up.ups.map(pct).join(", ")} ihtimalle` : ""}.`);
    if (x.down) L.push(`- ${n} son dönemdeki en büyük düşüş: ${x.down.name} (${sgn(x.down.d)}).`);
  }
  if (f.common?.n) L.push(`- Ortak rakipler: ${f.common.n}; ${A} ${f.common.aw}-${f.common.al}, ${B} ${f.common.bw}-${f.common.bl}.`);
  for (const x of f.notes) L.push(`- Not: ${x}`);
  return `Sen junior tenis (8-14 yaş) verilerini yorumlayan bir analistsin. Aşağıda iki oyuncunun Elo modelinden hesaplanmış SAYILAR var. Bunları bir veli/antrenör için Türkçe, akıcı bir karşılaştırmaya dönüştür.

KURALLAR:
- Yalnızca verilen sayıları kullan. Yeni sayı, tarih, turnuva, yüzde UYDURMA ve hesap yapma. Tarihleri verildiği gibi (gg.aa.yyyy) yaz.
- Model yalnızca maç sonuçlarını görür; antrenman, sakatlık, motivasyon hakkında varsayımda bulunma. Taktik tavsiyesi verme.
- Verilen olasılıklar kalibre edilmiştir. Elo farkından yeniden hesaplama. Elo yaşla artar (yılda ~120); büyük olanın Elo'sunun yüksek olması doğaldır, yaşa göre kıyas yüzdeliktir.
- Birleşik Elo son sonuçları da hesaba katar. Ortak rakip ve kulüp verilerini tahminin nedeni olarak gösterme.
- Biçim: başlıklar "## " ile, 4 bölüm: "Kısa sonuç", "Seviye ve ihtimal", "Sonuçlar ve aralarındaki maçlar", "Gidişat". En fazla 300 kelime. Oyunculara isimleriyle hitap et.

VERİ:
${L.join("\n")}`;
}
async function aiCompare(req, env, ctx, cors) {
  let body; try { body = await req.json(); } catch { body = null; }
  if (!body || !body.facts) return new Response(JSON.stringify({ error: { message: "facts required" } }), { status: 400, headers: { ...cors, "Content-Type": "application/json" } });
  const facts = cleanFacts(body.facts), prompt = comparePrompt(facts);
  const hash = [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(MODEL + prompt)))].map(b => b.toString(16).padStart(2, "0")).join("");
  const key = new Request("https://ai-cache.kortex/compare/" + hash), cache = caches.default;
  const hit = await cache.match(key);
  const send = (text, cached) => new Response(JSON.stringify({ text, prompt, cached, model: MODEL }), { status: 200, headers: { ...cors, "Content-Type": "application/json" } });
  if (hit) return send((await hit.json()).text, true);
  const g = await fetch("https://api.groq.com/openai/v1/chat/completions", { method: "POST",
    headers: { "Content-Type": "application/json", "Authorization": "Bearer " + env.GROQ_API_KEY }, body: groqBody(prompt, 1400) });
  const d = await g.json().catch(() => ({}));
  const text = d?.choices?.[0]?.message?.content;
  if (!g.ok || !text) return new Response(JSON.stringify({ error: { message: d?.error?.message || ("groq " + g.status) } }), { status: g.status === 429 ? 429 : 502, headers: { ...cors, "Content-Type": "application/json" } });
  ctx.waitUntil(cache.put(key, new Response(JSON.stringify({ text }), { headers: { "Cache-Control": "public, max-age=86400" } })));
  return send(text, false);
}

// ---- /ai/profile: profile "Değerlendir" ----
// Body {id}. Reads the player from D1 with the same dbcore route the site uses and builds the
// prompt with the same aiprompt.js, so the text equals what the profile shows under
// "Promptu Kopyala". Cached for a day per hash of the prompt (= per player per data version).
async function aiProfile(req, env, ctx, cors) {
  const out = (o, status) => new Response(JSON.stringify(o), { status, headers: { ...cors, "Content-Type": "application/json" } });
  let body; try { body = await req.json(); } catch { body = null; }
  const id = Number(body && body.id);
  if (!Number.isInteger(id) || id <= 0) return out({ error: { message: "id required" } }, 400);
  const core = globalThis.makeDbCore({ all: async (sql, p) => (await env.DB.prepare(sql).bind(...p).all()).results });
  let d; try { d = await globalThis.dbCoreCall(core, ["player", String(id)], {}); }
  catch (e) { return out({ error: { message: String(e && e.message || e) } }, 500); }
  if (!d || d.error) return out({ error: { message: "oyuncu bulunamadı" } }, 404);
  const prompt = globalThis.buildProfilePrompt(id, d);
  const hash = [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(MODEL + prompt)))].map(b => b.toString(16).padStart(2, "0")).join("");
  const key = new Request("https://ai-cache.kortex/profile/" + hash), cache = caches.default;
  const hit = await cache.match(key);
  if (hit) return out({ text: (await hit.json()).text, cached: true, model: MODEL }, 200);
  const g = await fetch("https://api.groq.com/openai/v1/chat/completions", { method: "POST",
    headers: { "Content-Type": "application/json", "Authorization": "Bearer " + env.GROQ_API_KEY }, body: groqBody(prompt, 1500) });
  const r = await g.json().catch(() => ({}));
  const text = r?.choices?.[0]?.message?.content;
  if (!g.ok || !text) return out({ error: { message: r?.error?.message || ("groq " + g.status) } }, g.status === 429 ? 429 : 502);
  ctx.waitUntil(cache.put(key, new Response(JSON.stringify({ text }), { headers: { "Cache-Control": "public, max-age=86400" } })));
  return out({ text, cached: false, model: MODEL }, 200);
}

// ---- ikort entry lists (Analiz screen) ----
// Best-effort per-isolate cache for fetched ikort pages (CACHE_TTL), so repeat Analiz
// runs don't re-hit ikort.
const CACHE_TTL = 10 * 60 * 1000;
const pageCache = new Map();
const IKORT_HDRS = { "User-Agent": "Mozilla/5.0", "Accept-Language": "tr" };
const strip = s => s.replace(/<[^>]+>/g, " ").replace(/&nbsp;/g, " ").replace(/\s+/g, " ").trim();

async function ikortPage(url) {
  const hit = pageCache.get(url);
  if (hit && Date.now() - hit.ts < CACHE_TTL) return hit.html;
  const resp = await fetch(url, { headers: IKORT_HDRS });
  if (!resp.ok) throw new Error("ikort " + resp.status);
  const html = await resp.text();
  if (pageCache.size > 200) pageCache.clear();
  pageCache.set(url, { ts: Date.now(), html });
  return html;
}

// Singles groups of a tournament: [{groupId, name, count}]. Doubles lists
// (turnuvaya-katilanlar-listesi-ciftler) are skipped.
async function tournamentGroups(tid) {
  const html = await ikortPage(`https://www.ikort.com.tr/turnuva-detay/${tid}`);
  const groups = [], seen = new Set();
  for (const [, row] of html.matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr>/gi)) {
    const link = row.match(/turnuvaya-katilanlar-listesi\/(\d+)/);
    if (!link || seen.has(link[1])) continue;
    seen.add(link[1]);
    const cells = [...row.matchAll(/<(?:th|td)\b[^>]*>([\s\S]*?)<\/(?:th|td)>/gi)].map(m => strip(m[1]));
    const count = parseInt(cells[2], 10);
    groups.push({
      groupId: +link[1], name: cells[0] || "", count: Number.isFinite(count) ? count : null,
      elemeFixture: /turnuvaya-fikstur-eleme\/\d+/.test(row), mainFixture: /turnuva-fikstur\/\d+/.test(row),
    });
  }
  return { tournamentId: +tid, groups };
}

// Entry list of one group. Columns are read by header name: cups have
// KS, Puan, Durum, Ad Soyad, Kulüp, Şehir, Cinsiyet, Doğum; weekend tournaments have no
// Durum column (no eleme), so fixed positions would misread them.
async function participants(gid) {
  const html = await ikortPage(`https://www.ikort.com.tr/turnuvaya-katilanlar-listesi/${gid}`);
  const out = [];
  const head = (html.match(/<thead\b[\s\S]*?<\/thead>/i) || [""])[0];
  const hs = [...head.matchAll(/<th\b[^>]*>([\s\S]*?)<\/th>/gi)].map(m => strip(m[1]).toLocaleLowerCase("tr"));
  const col = (re, def) => { const i = hs.findIndex(h => re.test(h)); return i >= 0 ? i : def; };
  const iKs = col(/^ks$/, 0), iPuan = col(/^puan/, 1), iDurum = col(/^durum/, -1), iName = col(/ad soyad/, hs.length ? -1 : 3),
    iClub = col(/kul[üu]p/, 4), iCity = col(/şehir|sehir/, 5), iGen = col(/cinsiyet/, 6), iDob = col(/do[ğg]um/, 7);
  for (const [, row] of html.matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr>/gi)) {
    const pid = row.match(/oyuncu-profil\/(\d+)/);
    if (!pid) continue;
    const c = [...row.matchAll(/<td\b[^>]*>([\s\S]*?)<\/td>/gi)].map(m => strip(m[1]));
    if (c.length < 5) continue;
    const int = s => { const n = parseInt(s, 10); return Number.isFinite(n) ? n : null; };
    const at = i => (i >= 0 && i < c.length ? c[i] : "");
    out.push({
      playerId: +pid[1], ks: int(at(iKs)), puan: int(at(iPuan)), durum: at(iDurum), name: at(iName),
      club: at(iClub), city: at(iCity), gender: at(iGen), birthYear: int((at(iDob).match(/\d{4}/) || [])[0]),
    });
  }
  return { groupId: +gid, participants: out };
}

// Draw of one group. kind "main" = turnuva-fikstur (one bracket, one tab per round),
// "eleme" = turnuvaya-fikstur-eleme (one small bracket per qualifying group). Each bracket
// is returned as its slots in page order: the n first-round positions, then the n/2
// second-round entrants, ... down to the winner (2n-1 slots; later ones empty until
// played). won = the slot's player won the match that slot entered. Empty pid = bye or
// not yet known.
function parseFixture(html) {
  const blocks = [];
  for (const part of html.split(/id="tournamenttab1"/).slice(1)) {
    const slots = [];
    const segs = part.split(/class="\s*tournament-(?=(?:winner)?divbg)/).slice(1);
    for (const seg of segs) {
      const a = seg.match(/oyuncu-profil\/(\d+)"[^>]*>([\s\S]*?)<\/a>/);
      // a segment runs to the next slot, so only trust a link before the next round label
      slots.push({ pid: a ? +a[1] : null, name: a ? strip(a[2]) : "", won: /^winnerdivbg/.test(seg) });
    }
    if (slots.length) blocks.push({ slots });
  }
  return blocks;
}

async function fixture(gid, kind) {
  const url = kind === "eleme"
    ? `https://www.ikort.com.tr/turnuvaya-fikstur-eleme/${gid}`
    : `https://www.ikort.com.tr/turnuva-fikstur/${gid}`;
  return { groupId: +gid, kind, blocks: parseFixture(await ikortPage(url)) };
}

// GET /db/{route}/...?...&v=VERSION — match-level data from D1 (binding DB), computed by
// the same dbcore.js the browser falls back to. v = the web DB's data version: answers are
// edge-cached for a day only when D1 is on that version (sync_d1.py writes it last), so a
// cached answer never outlives a data refresh and a lagging D1 is never cached.
async function dbRoute(req, env, ctx, cors) {
  const url = new URL(req.url);
  const parts = url.pathname.slice(4).split("/").filter(Boolean);
  const out = (body, status, extra) => new Response(body, {
    status, headers: { ...cors, "Content-Type": "application/json", ...extra } });
  if (!globalThis.DB_CORE_ROUTES.includes(parts[0])) return out('{"error":"not found"}', 404);
  const key = new Request(url.toString(), { method: "GET" });
  const hit = await caches.default.match(key);
  if (hit) return out(hit.body, 200, { "Cache-Control": hit.headers.get("Cache-Control") || "", "X-Cache": "HIT",
    "X-Db-Version": hit.headers.get("X-Db-Version") || "" });
  const q = {};
  for (const [k, v] of url.searchParams) if (k !== "v") q[k] = v;
  const core = globalThis.makeDbCore({ all: async (sql, p) => (await env.DB.prepare(sql).bind(...p).all()).results });
  let body, dbv;
  try {
    [body, dbv] = await Promise.all([
      globalThis.dbCoreCall(core, parts, q),
      env.DB.prepare("SELECT value FROM meta WHERE key='version'").first("value"),
    ]);
  } catch (e) {
    return out(JSON.stringify({ error: { message: String(e && e.message || e) } }), 500);
  }
  const v = url.searchParams.get("v") || "";
  const fresh = v !== "" && dbv === v;
  const headers = { "Cache-Control": fresh ? "public, max-age=3600, s-maxage=86400" : "no-store", "X-Db-Version": dbv || "" };
  const text = JSON.stringify(body);
  if (fresh) ctx.waitUntil(caches.default.put(key, new Response(text, { headers: { "Content-Type": "application/json", ...headers } })));
  return out(text, 200, { ...headers, "X-Cache": "MISS" });
}

export { parseFixture };

// Approximate per-IP, per-minute request counter in the edge cache (see fetch()).
async function overLimit(req, ctx, bucket, limit) {
  const ip = req.headers.get("CF-Connecting-IP") || "unknown";
  const minute = Math.floor(Date.now() / 60000);
  const key = new Request(`https://rl.kortex/${bucket}/${encodeURIComponent(ip)}/${minute}`);
  const hit = await caches.default.match(key);
  const n = (hit ? parseInt(await hit.text(), 10) || 0 : 0) + 1;
  ctx.waitUntil(caches.default.put(key, new Response(String(n), { headers: { "Cache-Control": "max-age=120" } })));
  return n > limit;
}

export default {
  async fetch(req, env, ctx) {
    const origin = req.headers.get("Origin") || "";
    const cors = {
      "Access-Control-Allow-Origin": ALLOWED.has(origin) ? origin : "null",
      "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type",
      "Access-Control-Expose-Headers": "X-Db-Version",
      "Vary": "Origin",
    };
    const json = (obj, status) =>
      new Response(JSON.stringify(obj), { status, headers: { ...cors, "Content-Type": "application/json" } });

    if (req.method === "OPTIONS") return new Response(null, { headers: cors });
    if (!ALLOWED.has(origin)) return json({ error: { message: "origin not allowed" } }, 403);

    // Per-IP rate limits. The Origin check above stops other websites, not scripts (anyone
    // can send an Origin header), so this caps what one client can spend of the Groq quota
    // (1000/day; every POST may be a Groq call: /ai/compare, /ai/profile) or fetch from ikort
    // through us. /db/* is edge-cached and D1-bounded: not limited.
    // Counter = a per-IP, per-minute entry in the colo's edge cache (approximate, not atomic;
    // Cloudflare's rate-limit binding was tried and never limited on this account, Dec 2026).
    {
      const path = new URL(req.url).pathname;
      const lim = (req.method === "POST" || path.startsWith("/ai/")) ? ["ai", 6]
        : path.startsWith("/ikort/") ? ["ikort", 120] : null;
      if (lim && await overLimit(req, ctx, lim[0], lim[1])) {
        return json({ error: { message: "çok fazla istek — biraz sonra tekrar deneyin" } }, 429);
      }
    }

    if (req.method === "GET" && new URL(req.url).pathname.startsWith("/db/")) return dbRoute(req, env, ctx, cors);

    // GET /ikort/tournament/{id} and /ikort/participants/{groupId} — live entry lists
    // for the Analiz screen (ikort sends no CORS headers, so the browser can't fetch
    // them directly).
    if (req.method === "GET") {
      const pathname = new URL(req.url).pathname;
      const mTour = pathname.match(/^\/ikort\/tournament\/(\d+)$/);
      const mPart = pathname.match(/^\/ikort\/participants\/(\d+)$/);
      const mFix = pathname.match(/^\/ikort\/fixture\/(main|eleme)\/(\d+)$/);
      if (mTour || mPart || mFix) {
        try {
          const body = mTour ? await tournamentGroups(mTour[1])
            : mPart ? await participants(mPart[1]) : await fixture(mFix[2], mFix[1]);
          return json(body, 200);
        } catch (e) {
          return json({ error: { message: e.message } }, 502);
        }
      }
    }

    // GET /ikort/{id} and /ikort/{id}/klasman — proxy ikort profile pages
    if (req.method === "GET") {
      const pathname = new URL(req.url).pathname;
      const mKlasman = pathname.match(/^\/ikort\/(\d+)\/klasman$/);
      const mProfile = pathname.match(/^\/ikort\/(\d+)$/);
      if (!mKlasman && !mProfile) return json({ error: { message: "not found" } }, 404);

      const pid = (mKlasman || mProfile)[1];
      const ikortBase = `https://ikort.com.tr/oyuncu-profil/${pid}`;
      const hdrs = { "User-Agent": "Mozilla/5.0", "Accept-Language": "tr" };

      const extract = (html, label) => {
        const rx = new RegExp(label + "(?:[^<\\d]|<[^>]*>)*?(\\d+)", "i");
        const hit = html.match(rx);
        return hit ? parseInt(hit[1], 10) : null;
      };

      if (mKlasman) {
        // GET /ikort/{id}/klasman — fetch genelklasman tab, parse table rows
        try {
          const resp = await fetch(`${ikortBase}?page=genelklasman`, { headers: hdrs });
          if (!resp.ok) return json({ error: { message: "ikort " + resp.status } }, 502);
          const html = await resp.text();

          const summary = {
            puan: extract(html, "Genel Klasman Puan"),
            sira: extract(html, "Genel Klasman S[ıi]ra"),
            ulusal: extract(html, "Ulusal Puan"),
            uluslararasi: extract(html, "Uluslararas[\\u0131i] Puan"),
          };

          const stripTags = s => s.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
          // Collect section headings (h2-h5) and data rows by position, then sort
          const items = [];
          const hRe = /<h[2-5]\b[^>]*>([\s\S]*?)<\/h[2-5]>/gi;
          let hm;
          while ((hm = hRe.exec(html)) !== null) {
            const t = stripTags(hm[1]);
            if (t && t.length < 120) items.push({ pos: hm.index, type: "header", cells: [t] });
          }
          const trRe = /<tr\b([^>]*?)>([\s\S]*?)<\/tr>/gi;
          let trm;
          while ((trm = trRe.exec(html)) !== null) {
            const trAttrs = trm[1], inner = trm[2];
            const ths = [], rawTds = [], tds = [];
            const thRe2 = /<th\b[^>]*>([\s\S]*?)<\/th>/gi;
            const tdRe2 = /<td\b[^>]*>([\s\S]*?)<\/td>/gi;
            let m2;
            while ((m2 = thRe2.exec(inner)) !== null) { const t = stripTags(m2[1]); if (t) ths.push(t); }
            while ((m2 = tdRe2.exec(inner)) !== null) { rawTds.push(m2[1]); tds.push(stripTags(m2[1])); }
            if (ths.length > 0 && tds.length === 0) {
              // skip column-header rows
            } else if (tds.length > 0 && tds.some(c => /\d{2}[-./]\d{2}[-./]\d{4}/.test(c))) {
              const trCls = (trAttrs.match(/class=["']([^"']+)/) || [])[1] || '';
              const sayilanRaw = rawTds[0] || '';
              const counted = /pointsticked/i.test(sayilanRaw);
              items.push({ pos: trm.index, type: "data", cells: tds, sayilan: sayilanRaw.slice(0, 800), counted });
            }
          }
          items.sort((a, b) => a.pos - b.pos);
          const rows = items.map(({ type, cells, sayilan, counted }) =>
            type === "header" ? { type, cells } : { type, cells, sayilan, counted });
          return json({ summary, rows }, 200);
        } catch (e) {
          return json({ error: { message: e.message } }, 502);
        }
      }

      // WTN (World Tennis Number, 40 → 1, lower is better): <div>WTN Puanı</div><div>30.95</div>
      const wtnOf = html => {
        const m = html.match(/WTN Puan[\u0131i]\s*<\/div>\s*<div[^>]*>\s*(\d{1,2}(?:[.,]\d+)?)\s*</i);
        return m ? +m[1].replace(",", ".") : null;
      };
      // GET /ikort/{id} — genelbilgi: klasman puan + sıra
      try {
        const resp = await fetch(`${ikortBase}?page=genelbilgi`, { headers: hdrs });
        if (!resp.ok) return json({ error: { message: "ikort " + resp.status } }, 502);
        const html = await resp.text();
        // profile photo: <img src="/public/profile/{pid}/....png" class="playerp_img">; the
        // placeholder (assets/img/empty_pp.png) means none. The browser loads it with
        // referrerpolicy=no-referrer (ikort refuses foreign referers).
        const ph = html.match(/<img[^>]*src="([^"]+)"[^>]*class="playerp_img/i);
        const photo = ph && !/empty_pp/.test(ph[1]) ? new URL(ph[1], "https://ikort.com.tr").href : null;
        return json({
          playerId: +pid,
          ikortUrl: ikortBase,
          photo,
          klasmanPuan: extract(html, "Genel Klasman Puan"),
          klasmanSira: extract(html, "Genel Klasman S[\\u0131i]ra"),
          wtn: wtnOf(html),
        }, 200);
      } catch (e) {
        return json({ error: { message: e.message } }, 502);
      }
    }

    if (req.method !== "POST") return json({ error: { message: "method not allowed" } }, 405);
    const path = new URL(req.url).pathname;
    if (path === "/ai/compare") return aiCompare(req, env, ctx, cors);
    if (path === "/ai/profile") return aiProfile(req, env, ctx, cors);
    // The old free-prompt POST / was removed (Dec 2026): it let anyone spend the Groq key.
    return json({ error: { message: "not found" } }, 404);
  },
};
