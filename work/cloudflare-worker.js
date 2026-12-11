// Cloudflare Worker — Groq proxy for the Kortex AI evaluation feature.
//
// Holds the Groq key server-side (as a Secret env var GROQ_API_KEY) so it never
// ships to the browser. The static site POSTs {prompt} here; the Worker forwards
// a fixed model/params request to Groq and returns the response.
//
// Deploy: paste into the Cloudflare Worker editor, then add the secret:
//   Settings -> Variables and Secrets -> Add -> Secret -> GROQ_API_KEY = <your-key>
//
// Origin allowlist blocks other websites from spending your Groq quota.

import "./web/dbcore.js"; // defines globalThis.makeDbCore / dbCoreCall / DB_CORE_ROUTES

const ALLOWED = new Set([
  "https://atmosuner.github.io",
  "http://localhost:8001",
  "http://127.0.0.1:8001",
]);
const MODEL = "llama-3.3-70b-versatile";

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

export default {
  async fetch(req, env, ctx) {
    const origin = req.headers.get("Origin") || "";
    const cors = {
      "Access-Control-Allow-Origin": ALLOWED.has(origin) ? origin : "null",
      "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type",
      "Vary": "Origin",
    };
    const json = (obj, status) =>
      new Response(JSON.stringify(obj), { status, headers: { ...cors, "Content-Type": "application/json" } });

    if (req.method === "OPTIONS") return new Response(null, { headers: cors });
    if (!ALLOWED.has(origin)) return json({ error: { message: "origin not allowed" } }, 403);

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
        }, 200);
      } catch (e) {
        return json({ error: { message: e.message } }, 502);
      }
    }

    if (req.method !== "POST") return json({ error: { message: "method not allowed" } }, 405);

    let body;
    try { body = await req.json(); } catch { return json({ error: { message: "bad json" } }, 400); }
    const prompt = (body && typeof body.prompt === "string") ? body.prompt.slice(0, 8000) : "";
    if (!prompt) return json({ error: { message: "prompt required" } }, 400);

    const groq = await fetch("https://api.groq.com/openai/v1/chat/completions", {
      method: "POST",
      headers: { "Content-Type": "application/json", "Authorization": "Bearer " + env.GROQ_API_KEY },
      body: JSON.stringify({
        model: MODEL,
        messages: [{ role: "user", content: prompt }],
        temperature: 0.4,
        max_tokens: 1200,
      }),
    });
    const text = await groq.text();
    return new Response(text, { status: groq.status, headers: { ...cors, "Content-Type": "application/json" } });
  },
};
