# Tennos — Product Gap Analysis

Status: Phase 1–2 output, 15 Dec 2026. Labels: VERIFIED / INFERRED / PROPOSED / NEEDS
INVESTIGATION ([PRODUCT_VISION.md](PRODUCT_VISION.md#tennos--product-vision)).
Feature IDs (`F-…`) refer to [PRODUCT_FEATURE_CATALOG.md](PRODUCT_FEATURE_CATALOG.md).

## 1. Method

**Sources read:**
- `README.md`, `CLAUDE.md`, every file in `docs/`;
- `work/web/index.html` (3,700 lines, the SPA), `work/web/dbcore.js` (shared match routes),
  `work/web/aiprompt.js`, `work/cloudflare-worker.js`, `work/serve.py`;
- `work/build_ratings.py`, `work/build_web_db.py`;
- the tests in `tests/`;
- the 15 Dec 2026 `outputs/tennos.db` (counts below).

No application code was changed.

## 2. Current-state inventory

### 2.1 Baseline infrastructure (already implemented — not roadmap items)

| Area | State | Evidence |
|---|---|---|
| Daily refresh with data-loss guards (backup → check → guarded upload) | VERIFIED | `.github/workflows/daily-refresh.yml`, `work/check_outputs.py`, `work/release_backup.py` |
| Static SPA on GitHub Pages; core DB in sql.js; match-level routes on D1 via worker, browser fallback | VERIFIED | `docs/ARCHITECTURE.md`, `index.html` `dbApi`, `cloudflare-worker.js` `dbRoute` |
| Python ↔ JS mirrors with tests (constants, same-day order, matchup/h2h/common end to end) | VERIFIED | `tests/test_mirrors.py`, `tests/test_matchup_e2e.py` |
| AI endpoints build prompts server-side only (`/ai/compare`, `/ai/profile`), rate-limited, edge-cached | VERIFIED | `cloudflare-worker.js`, `tests/test_ops.py` |
| Monitoring: daily live health check, freshness check, identity report | VERIFIED | `.github/workflows/health.yml`, `work/health_check.py`, `work/identity_check.py` |
| Backtest tool for rating constants | VERIFIED | `work/backtest.py` |
| Birth-date privacy (formula-only, encrypted, year on screen; one accepted back-calculation gap) | VERIFIED | `docs/SECURITY.md` |

### 2.2 Capability inventory

| ID | Capability | Where | Data | Functional? | User problem solved | Limitations | Action |
|---|---|---|---|---|---|---|---|
| F-001 | Rankings (Elo), filters by category / gender / birth year / club / city, active-only | `#/rankings`, `rankTable` | `player_ratings`, `players` (core DB) | Yes | "Who is strongest in a category?" | Elo-centric labels; no "around my child" view | UX UPGRADE (link from dashboard) |
| F-002 | Player directory and search | `#/players` (`players_dir`), `/search` | `players`, `clubs` | Yes | Find a player | Search is the only entry point; no memory of who you follow | Reuse |
| F-003 | Player profile: photo, rank-in-category gauge (`/cat_stats`), win % career vs 12 months, played vs W.O. split, last-tournament card | `#/player/{id}` (`player()`) | `/player` (dbcore on D1), worker `/ikort/{id}` | Yes | "Where is the player today?" | Dense, analyst layout; no summary sentence; long page on mobile | UX UPGRADE (F-104) |
| F-004 | Elo + klasman puanı chart (toggles; "Klasman birikimi" step line) | profile | `player_rating_history`, `klasman_puan` | Yes | Progress over time; official vs real level | Two axes are confusing for families; klasman only for 12/14 yaş lists (§4) | UX UPGRADE |
| F-005 | Elo raporu: per-match Elo change, K, tier, margin, waterfall, periods, results vs stronger / equal / weaker opponents (±80) with expected and Δ | profile `?elo=1` (`openEloReport`, `elo_report`) | `player_rating_history`, ELO_RPT | Yes | "Why did the Elo move?" | Expert-level; no plain summary | No action (analyst depth) |
| F-006 | Matches list (same-day order), Son Form Bandı (last 30), Yıllık G/M, stage record, most-met opponents | profile | `/player` | Yes | "What happened recently?" | No grouping by tournament weekend; no expected-vs-actual per match on profile | ENHANCEMENT (F-202) |
| F-007 | Klasman puan dökümü (counted rows, live from ikort) | profile, Analiz "Puan kaynağı" | worker `/ikort/{id}/klasman` | Yes | "Where do the points come from?" | Live scrape; 24 h localStorage cache; no expiry dates | Input to F-304 (investigate) |
| F-008 | Profile AI evaluation ("Değerlendir") | profile (`analyzeWithGemini`, `aiprompt.js`) | dbcore `player` → prompt → Groq | Yes | Narrative summary | Asks the model for a "Seviye" label, "Milli takım adayı" option and a 6-month action plan; no number check (compare has one); prompt is a long mixed list | ENHANCEMENT (F-106) |
| F-009 | Compare: H2H, common opponents, combined chart, rule-based "Karşılaştırma analizi" (data caveats, Bugün, G-M with expected wins and opponent-Elo bands, H2H, Gidişat, ortak rakipler, model summary) | `#/compare` (`cmpAnalysisHtml`) | `/elo_report`, `/matchup`, `/common`, `/h2h` | Yes | "How do these two compare?" | Two players at a time; needs knowing the rival's name | Reuse for scouting (F-303) |
| F-010 | Compare AI commentary (numbers in, text out, number check `cmpAiCheck`) + PDF (`cmpPdf`) | compare | worker `/ai/compare` | Yes | Shareable narrative | Not a general assistant | Pattern for F-106, F-501 |
| F-011 | Analiz: win probability vs every entrant (leakage-safe `asof`), field strength vs last-365-day fields, KS-vs-Elo mismatch chip, points source, bracket path simulation ("Tablo yolu") | `#/analysis` | `/matchup`, worker `/ikort/tournament`, `/participants`, `/fixture`, `fieldStrength` precompute | Yes | "How strong is this field? How far can we go?" | Hidden behind its own route; user must pick the tournament and group; no list of upcoming tournaments relevant to my player | UX UPGRADE + ENHANCEMENT (F-301) |
| F-012 | Tournaments directory (years, cities, age groups; ongoing badge) + detail (days, rounds, champions/finalists, upset badges, per-match Elo going in) | `#/tournaments`, `#/tournament/{id}` | `tournaments` (core), `/tournament` (dbcore) | Yes | "What happened at this tournament?" | "Upcoming" = ikort "güncel" tab: 6 rows on 15 Dec 2026, **all cancelled** ("İPTAL EDİLMİŞTİR") | Reuse; upcoming source gap (§4) |
| F-013 | Clubs directory, club detail, club-vs-club compare, club opponents | `#/clubs`, `#/club/{id}`, compare clubs tab | `clubs`, `/club_vs_club`, `/club_opponents` | Yes | Club strength | Not a family priority | No action |
| F-014 | Home insights: records, club power ranking, youngest talents, surprise results, birth-year cohorts | `#/` (`home()`), `build_web_db.compute_home_insights` | precomputed `web_precomputed` | Yes | Discovery, engagement | Generic: the same for every visitor | Reposition below the dashboard (F-101) |
| F-015 | Age-fair percentile (±6 months, same gender, active 365 d, n ≥ 15) | profile, compare "Bugün", AI prompts | `player_ratings.adj_pct` | Yes | "Good for their age?" | Under-exposed; the key family metric is shown as a small text | UX UPGRADE (F-104) |
| F-016 | Themes (light/dark × 4 palettes), unified tooltips | global | — | Yes | Comfort | — | No action |

**Not present (VERIFIED by searching `index.html`):**
- following or watchlist;
- "since last visit";
- dashboard;
- milestones;
- notifications;
- ranking simulator;
- usage analytics (no analytics script);
- accounts.

The compare basket (`cmpSlots`) is in memory only. `localStorage` holds only theme/palette,
cached AI answers (`ai_analysis_{id}`), points-source caches (`kpsrc:{id}`), `kxLocalDb` and
the menu label cache.

### 2.3 Documentation ↔ code discrepancies

| # | Discrepancy | Evidence | Severity |
|---|---|---|---|
| D-1 | `docs/AI_ANALYSIS.md` (profile section) says the compare screen has no number check either. It does: `cmpAiCheck` in `index.html` flags numbers absent from the prompt. | `index.html` `cmpAiCheck`, `cmpAiRun` | Low (doc wording); fix outside this exercise's scope |
| D-2 | The profile AI prompt states "11 yaşındaki yeni oyuncu 1500" and computes age as `currentYear − birthYear`, while ratings use exact ages. This is consistent with year-only display, but the prompt calls the displayed Elo `adj_rating` "Güncel Elo"; the profile header shows the same number. | `aiprompt.js` | Informational |
| D-3 | `docs/UI.md` lists serve.py endpoints but not `homeInsights` as a dbApi route name (`api('/homeInsights')` in `home()`). The serve.py equivalent is `/api/home`. | `index.html` `home()`, `CLAUDE.md` table | Informational |

No case was found where the documentation describes a feature that does not exist.

## 3. Opportunity evaluation (§6 of the brief)

| Area | Current state | Gap | Classification | Verdict |
|---|---|---|---|---|
| 6.1 Family Dashboard | Profile answers most questions but is long; home is generic | No personal entry point, no summary layer, no "what changed" | NEW FEATURE (mostly reuse) | **Must** (F-101, F-103, F-104) |
| 6.2 Watchlist / following | None | Cannot remember players; no change digest | NEW FEATURE, localStorage | **Must** (F-102), Should (F-103) |
| 6.3 Performance analytics | Many pieces exist: Elo raporu (opponent-level bands ±80 with expected and Δ), compare (12-month expected vs actual, absolute Elo bands), the AI prompt (score quality), the tournament page (upsets ≥ 50 Elo) — but behind expert screens, without consistent sample-size labels | Not reusable on one player's page; no sample-size rules shown | ENHANCEMENT | **Should** (F-201…F-204) |
| 6.4 GameZone / opponent discovery | Rankings filters; compare | No "players around my child" by Elo and birth year | NEW FEATURE | **Should** (F-208); trajectory matching Not now (F-209, method unverified) |
| 6.5 Player development | Elo chart, `adj_pct`, Gidişat (compare) | No 3/6/12-month development card; no milestones | ENHANCEMENT + NEW | **Should** (F-205, F-206) |
| 6.6 Player DNA | AI prompt computes score-quality counts | No structured, evidence-labelled profile | NEW FEATURE | **Could** (F-207), after F-201…F-204 |
| 6.7 Tournament intelligence | Analiz is strong | Discovery (which tournaments), history in similar events | ENHANCEMENT | **Should** (F-301, F-302) |
| 6.8 Ranking simulator | Klasman history per week; live counted rows; tier weights in `TIER_WEIGHT` | No verified points table per round/category; no expiry rules in data; lists only for 12/14 yaş | ARCHITECTURE REQUIRED + NEEDS INVESTIGATION | **Not now** (F-304) |
| 6.9 Family reports | Compare PDF pattern exists | No periodic single-player report | NEW FEATURE | **Could** (F-501), Phase 5 |
| 6.10 Coach experience | All analytics exist per player/pair | No multi-player view | NEW FEATURE (on F-102) | **Could** (F-401, F-402) |
| 6.11 AI assistant | Two template endpoints | No question answering | ARCHITECTURE REQUIRED | **Not now** (F-502) until F-106 proves evidence-labelled output |

## 4. Data limitations (VERIFIED on 15 Dec 2026 data unless noted)

| Limitation | Impact | Evidence |
|---|---|---|
| Results and scores only. No point-, shot- or serve-level data. | No style or technique analytics; Player DNA must stay competitive-only | `matches.sets_json`; brief §4.4 |
| Klasman lists exist only as `KLASMAN_12` (246,873 rows) and `KLASMAN_14` (191,900), 2023–2026, 203 list weeks, plus `KLASMAN_GENEL` (1,556) | Official-ranking features cover 12 and 14 yaş only; 8–10 yaş have none | `klasman_puan` counts |
| İ-KORT lists hold only the two birth years of each category | Younger players playing up are missing; partly patched by profile scrape | `docs/PIPELINE.md` "Klasman puanı" |
| No verified points table per round/tier and no expiry rules in the data. The 2014 TTF talimat says 52 weeks with the best 10 (+4 weekend) results; a 2026 version was not found. | Ranking simulator cannot be built reliably yet | Web research §5; `ikort.com.tr/assets/pdf/TTF_Performans_Genel_Klasman_Sistemi.pdf` (NEEDS INVESTIGATION) |
| No usable upcoming-tournament data. The ikort "güncel" tab yields 6 rows in the web DB, all cancelled; open tournaments apparently move to "geçmiş" once scraped with matches. Entry lists only live via the worker. Deadlines (`reg_close_date`, `withdraw_date`) ARE in the web DB. | Tournament opportunities (F-301) need a reliable live upcoming source first | `tennos-web.db.gz` `tournaments` (source_tab='guncel'), `refresh_current.py` `GUNCEL_PANE` |
| Identity: 45 same-name/birth-year id pairs that never met (possible duplicates), 6 two-gender players, 1 inconsistent birth year | A child's history may be split; dashboards would show half a career | `work/identity_check.py`, `docs/PIPELINE.md` |
| Start times are often empty or "müteakip" | Within-day order partly inferred | `docs/ELO_MODEL.md` |
| No usage data | All product metrics start as TO BE MEASURED | no analytics in `index.html` |
| Minors' data is public on İ-KORT, but aggregation raises privacy expectations | Following and notifications must stay private (device-local) | `docs/SECURITY.md`; owner rule "show birth year only" |

## 5. Competitor benchmark

| Product | Audience and core value (verified source) | Relevant features | Tennos already has | What to learn | Relevance / realism |
|---|---|---|---|---|---|
| **ITF World Tennis Number (WTN)** | All players, global rating 40 (recreational) → 1 (pro), recalculated weekly. Recent results weigh more. A **confidence level** (juniors need ≥ 50) shows whether there is enough match data. Used for ITF junior acceptance when there is no junior ranking. [ITF WTN FAQ Jan 2025](https://www.itftennis.com/media/14001/wtn-faq-january-2025.pdf), [ITF junior entry](https://www.itftennis.com/en/news-and-media/articles/international-tennis-federation-announces-adoption-of-world-tennis-number-as-entry-criterion-for-junior-tournaments/), [USTA junior WTN](https://customercare.usta.com/hc/en-us/articles/6006416325268-WTN-Information-for-Junior-Players) | Rating, confidence level, rating history | Elo with RD (`rating_rd`), `confidence` label in Analiz, data caveats in compare | Show a single, plain **confidence indicator** on the family view (F-104) | High; low effort (data exists) |
| **UTR Sports** | Global 16-point rating. A projected "(P)" rating is shown until it becomes reliable after ~5 matches. Saved lists of players and colleges to follow, a social feed, junior circuits and college pathways. [How UTR works](https://www.utrsports.net/pages/how-utr-works), [College pathways](https://utrsports.net/pages/college-pathways), [player rankings](https://support.myutr.com/support/solutions/articles/9000184789-player-rankings) | Following / saved lists, projected rating flag, "find opponents at your level" (UTR events) | Rankings; no following | **Saved lists** (F-102); a "provisional" flag for few-match players; level-matched discovery (F-208) | High for following; college pathway not relevant at 8–14 |
| **Tennis Abstract** | Pro-tour analytics: weekly Elo reports, surface Elos, Elo "credits who you play, not the round". Player pages are the heart of the site. [Elo reports](https://www.tennisabstract.com/blog/?p=1985), [ATP Elo](https://tennisabstract.com/reports/atp_elo_ratings.html) | Deep player pages, Elo vs rank framing | Elo raporu, KS-vs-Elo chip — already comparable or deeper | The "Elo vs official rank" story as a **headline** for families (F-104). Surface Elo: NEEDS INVESTIGATION (`tournaments.surface` exists); would need a backtest | Medium |
| **SwingVision** | Camera-based AI: shot speed, depth, accuracy, rally length, line calls, highlights, AI coaching feedback; free + Pro. [App Store](https://apps.apple.com/us/app/swingvision-tennis-pickleball/id989461317), [Apple developer spotlight](https://developer.apple.com/news/?id=nmvtcltj) | Stroke analytics | None (by design) | Respect the boundary: Tennos does not claim technique insight; it could later **link** video-derived data if a family provides it (Not now) | Low; out of scope |
| **TennisPath** | "Junior tennis, organized": one dashboard per player combining rankings, ratings, tournaments, draws and deadlines; dashboards shared only with approved families; built by a tennis parent. [tennispath.app](https://tennispath.app/) (landing page only; feature depth NEEDS INVESTIGATION) | Per-player family dashboard, deadlines | Data for most of it; no per-player dashboard | Strong validation of the **Family Dashboard** concept, and of **tournament deadlines** (VERIFIED: `reg_close_date`, `withdraw_date` are in the web DB `tournaments` table) | High |

Adjacent products seen in the search: TennisLocker (coach + parent development app),
AceTraq (parent match charting), Tennis Journey (competition organiser)
([App Store results](https://apps.apple.com/ca/app/tennis-locker/id1262740891)). INFERRED: they
confirm that parents want an organised, per-child view. Their data comes from manual entry,
while Tennos' comes from the complete official record.

**Interpretation (INFERRED).** No benchmarked product combines a complete national junior
record, an age-aware rating and draw-level win probabilities. Tennos' gap is not analytics but
*packaging*: a personal entry point, plain language, continuity and confidence indicators.

## 6. Critical product gaps (ranked)

1. **No personal entry point** (G-1). Every session starts with search. → F-101, F-102.
2. **No translation layer for families** (G-2). The key facts exist (`adj_pct`, 12-month form,
   expected vs actual) but are scattered and technical. → F-104, F-105.
3. **No continuity** (G-3): nothing says what changed since the last visit. → F-103.
4. **Evidence labelling is inconsistent** (G-4). Rule-based compare text has caveats, but the
   profile AI asks for level labels and plans without confidence rules or a number check.
   → F-106.
5. **Tournament intelligence is hidden** (G-5). Analiz is the most differentiated feature but
   needs prior knowledge to reach. → F-301.
6. **Identity duplicates** (G-6) could split a child's history; families would notice first.
   → F-505 (owner decisions).
7. **No measurement** (G-7): success cannot be shown. → F-504.

## 7. Prioritised opportunities

Scores and the full list are in [PRODUCT_ROADMAP.md §2](PRODUCT_ROADMAP.md#2-prioritisation-model).
In short:
- **Must:** F-101 Family Dashboard, F-102 Follow (local), F-104 Plain-language summary,
  F-504 Measurement.
- **Should:** F-103 Since-last-visit, F-105 Glossary, F-106 Evidence-labelled AI,
  F-201–F-205, F-208, F-301 (after the upcoming-source investigation), F-303, F-505.
- **Could:** F-206 Milestones, F-207 Player DNA, F-302, F-401, F-402, F-501.
- **Not now:** F-209 Similar trajectories, F-304 Ranking simulator, F-305 Season planning,
  F-502 AI assistant, F-503 Push notifications, F-506 Surface Elo.
