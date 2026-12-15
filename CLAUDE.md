# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Scrapes İ-KORT (ikort.com.tr) Turkish junior tennis (8–14 yaş) data, resolves player
clubs, computes Elo ratings, and serves a web app — all with **Python standard library
only** (no third-party deps). Single source of truth is `outputs/`; `tennos.db` and the
web app are derived views.

## Pipeline (run in order; each step is idempotent / resumable)

```bash
python3 work/extract_tournaments.py          # pasted HTML dump -> outputs/tournaments.json
python3 work/scrape_tournament_details.py    # -> outputs/tournament_details/{id}.json (805 tournaments, ~103k matches)
python3 work/scrape_clubs.py                 # -> outputs/clubs.json + club_abbrev_map.json
python3 work/resolve_clubs.py                # match "(ABBREV)" -> club via player profiles -> player_club_overrides.json
python3 work/scrape_players.py               # player directory by birth year -> outputs/players.json (~31k players)
python3 work/scrape_klasman_puan.py          # İ-KORT klasman puanı history -> klasman_puan table
python3 work/scrape_klasman_profiles.py      # klasman puanı of players missing from the lists (profile pages)
python3 work/build_db.py                     # all JSON -> outputs/tennos.db (SQLite)
python3 work/scrape_birth_dates.py           # full birth dates -> outputs/birth_dates.json (formula only; see below)
python3 work/build_ratings.py                # Elo -> player_ratings table in tennos.db
python3 work/serve.py                        # web app at http://localhost:8001
```

`scrape_players.py` only covers birth years ~2008–2018. For players whose last match
predates that window, run the one-time backfill to fill `birth_year`/`gender` from each
profile page (idempotent — only touches rows where `gender IS NULL`):

```bash
python3 work/backfill_legacy_player_profiles.py   # --dry-run / --workers N / --limit N
```

After the scraper adds new tournaments, re-run `resolve_clubs.py` (incremental — only
fetches newly-unresolved players), then `build_db.py` + `build_ratings.py` to refresh.

### Incremental refresh (ongoing tournaments)

```bash
python3 work/refresh_current.py --no-ssl-verify
```

Fetches ikort.com.tr/turnuvalar, re-scrapes active yaş turnuvaları, fetches any missing
completed weeks of klasman puanı (public page, no login; current week isn't published yet),
rebuilds DB + web DB in one shot. Run manually when tournament results need updating.

**Source union:** scrapes two sets merged:
1. ikort "güncel" tab right now (new + ongoing)
2. `tennos.db` tournaments with `source_tab='guncel'` (previously current, may have moved
   to geçmiş on ikort before we ran the script)

**Filters:** 8–14 yaş only (checks `turnuvaAdi`); drops doubles/takım, drops 15+ yaş.

### Matches only in files (consolation draws)

MTB and Türkiye Şampiyonası consolation (feed-in) draws are not in ikort's match program — the
organisers attach them as PDF/XLS fixtures to the day schedule (`/public/tournamentmatch/*.pdf`; the
day description says "CONSOLATION … DOSYALARDAN"). Cups (Yaz/Kış/…) do list theirs as stage
`Teselli`. Those file-only results are transcribed by hand into **`work/data/manual_matches.json`**
(in the repo, not outputs/; one match per line: tournament, date, ids, winner-first score, result
completed/retired/walkover; null score = only the winner known). `build_db.py` merges them as
stage `Teselli` (winner = p1, deterministic `manual|…` match_id), skipping a row if ikort's program
already has the same pair that day. The scraper stores each day's file links (`files`), and
`build_db` warns (log + GitHub step summary) about tournaments with files + a consolation hint
but no Teselli match and no manual rows — transcribe those. Dec 2026: 292 matches from 10
tournaments (Dec 2024 on); 2016–2024 consolations were played but published nowhere. Backtest:
prediction neutral (log-loss diff within 1 SE, full or half weight), kept at full weight like cup
Teselli; moves the players involved up to ±180.

**Same-day order:** ~21k player-days have 2+ matches (weekend groups + final day, eleme → main
draw, QF loss → consolation). Matches are processed and listed by date, tournament, then
`day_order` = stage rank (Eleme/Haftasonu Grup 0 · Ana Tablo/Final 1 · Teselli 2), start time
(missing/"müteakip" last), match number (numbers restart per stage). Defined in
`build_ratings.day_order`, mirrored by `dayOrder`/`chrono` in dbcore.js (profile matches, son-30
form band, h2h) and `chrono_key` in serve.py. Was md5 match_id order; backtest neutral (Dec 2026),
chosen for correctness of rating_before / Elo raporu / form order. dbcore change → redeploy worker.

**Flags:** `--dry-run` (print plan, no writes), `--no-rebuild` (scrape only), `--no-gzip`,
`--no-ssl-verify` (required on corporate proxy networks with SSL inspection).

## Key concepts

**Club resolution is the hard part.** Player names in match data carry a free-text club
abbreviation, e.g. `ELA ANDIÇ (GTA)`. The same abbreviation can mean different clubs
(`ATA` → 2 clubs, `KSK` → Karşıyaka *and* Kayseri), so resolution is **per-player, not
per-abbreviation**. Resolution order (`resolve_clubs.py` + `build_db.py::resolve_club`):
1. `FERDI` → unaffiliated, club stays null.
2. abbrev in `club_abbrev_map.json` unique set → trusted club id (no fetch).
3. playerId in `player_club_overrides.json` → resolved club (from the player's own
   profile page `kulup-detay` link — the definitive per-player source).

**The public `/kulupler` list (286) is incomplete.** Real club ids go to ~927; many
clubs only surface via player profiles, rosters, or the player directory. `clubs.json`
(539) merges all sources, each tagged with a `source` field.

**Elo** (`build_ratings.py`, reworked Dec 2026): single pool, chronological, `result_type='completed'`
matches plus retirements (loss for the quitter, step × `RETIRE_WEIGHT`=0.5, game share = score when
they quit; backtest test 0.40685 → 0.40644; never counted in W-L). Junior-specific: ratings are *absolute* strength that
grow with age — newcomers start at `1500 + offset(age)` (1500 = 11 yaş) and every player
drifts up between matches by `A_YOUNG`/`A_OLD` Elo per year (120 / 96), scaled by activity
(×0.85 with no match in the last 365 days → ×1.5 with ≥8). Kids who play up grow faster:
growth × (1 + `UP_GROWTH`·share of their last 10 matches played above their natural
category). Natural category = the youngest of `NATURAL_CATEGORIES` (8, 9, 10, 12, 14 — 11
yaş barely exists, so 12 yaş = ages 11–12, 14 yaş = 13–14) that fits *match year − birth
year*: İ-KORT's upper bound is by birth year (verified: nobody plays a category their birth
year is too old for), while the lower bound — when a child may *start* playing up — is the
exact birthday (12 yaş from 10, 14 yaş from 11), which doesn't change the flag. Backtest
(11 Dec 2026): Elo test 0.4088 → 0.4069, Analiz 0.4383 → 0.4354; graded variants (steps
up, exact-age gap), a "younger year of the category" flag, a rust penalty and weekend/
newcomer/cup-share prediction terms did not help on test; neither did a Glicko-2-style
volatility (extra RD for players who keep beating/missing expectation — 24 variants, all worse,
Dec 2026). Tennis Abstract's plain Elo (K=250/(n+5)^0.4, scale 400, no age) on our data: test
log-loss 0.530 vs 0.407 — keep the junior model. Analiz's aging-to-today
(`MU_AGE`) doesn't apply the play-up factor (short gaps; negligible). Step size is Glicko-style:
each player has a rating deviation RD (start 100, floor 60, grows while idle), update =
`KAPPA·q·g(RD_opp)·RD'²` × score-margin multiplier (game share) × tournament-tier
multiplier `TIER_BASE·(w/w_hs)^TIER_GAMMA` (TTF puan talimatı weights; ×1.30 Haftasonu / 1.35 Kat.2 /
1.38 Kat.1 / 1.40 Süper-MTB-TŞ). **Dec 2026 scale/step/tier grid** (150 models, owner asked; chosen on the
fit window, then checked on six 6-month windows since Dec 2023 — better in all six, −0.0035…−0.0062,
each > 2 SE): SCALE 160→190, step ×1.3, TIER_GAMMA 0.3→0.05 (Süper was ×1.58 over weekend). Elo
already credits strong fields through opponents' ratings, so a steep tier factor double-counted; a
field-strength multiplier (mean entry Elo of the event) hurt clearly; no tier at all ties (Tennis
Abstract uses none). Owner kept a small tier factor on principle. The match
*score* is part continuous: `0.5·won + 0.5·clip(0.5 + 1.25·(own game share − 0.5))`, and
the step is bounded — winner never loses, loser never gains, and each moves at least
`SCORE_FLOOR` (20%) of the plain win/loss step (owner rejected both UTR/WTN-style "loser
gains" and zero-cost close losses). `player_rating_history.game_share` = own game share.
`player_ratings.rating_rd` = RD as of build day (shown as ± on the profile).
**One number everywhere (Dec 2026, owner's call):** the displayed Elo is the model rating
itself — `player_ratings.adj_rating` = rating aged to today with the activity-scaled drift (same
formula as Analiz `ratingNow`), `eloOf()` falls back to `rating`. No separate age-adjusted "Elo"
vs absolute "güç" anywhere in the UI (owner found two numbers confusing; Tennis Abstract-style).
Age comparison lives only in `adj_pct`/`adj_n` = percentile among active (365 d) same-gender
players born within ±6 months, computed on the age-adjusted value (rating − `age_offset`, never
stored). Profile chart and Elo report plot `rating_after`; the report's waterfall is start
(1500 + offset(age at first match)) + wins + losses + "Yaş gelişimi" (drift). **Ranks** (`overall/gender/age_group_rank`)
are ordered by `adj_rating` (the displayed Elo) and given only to players with a match in the last 365 days
(`RANK_ACTIVE_DAYS`); inactive players get NULL ranks and list after ranked ones as "pasif". Rating scale
is `SCALE=190`, not 400 (100 pts ≈ 77%, 190 ≈ 91%; test-window calibration: worst 5% bin off by ~2 pts; 400 is far worse, 160 was 3.7 pts).
SCALE alone is a unit choice — what matters is its ratio to the other rating-unit constants (age growth,
RD), so re-tune step size with it (bigger SCALE shrinks the Glicko step ∝ 1/SCALE). All constants were picked by backtest (fit 18–6 months ago, test
last 6 months; log-loss 0.552 → 0.403 → 0.397 with score-aware Elo; Dec 2026 grid 0.4064 → 0.4026). If you touch them, re-run a backtest.
Missing `birth_year` is inferred from age groups played; full birth dates (see below)
refine ages. `player_rating_history` stores `rating_before` (incl. age drift), `rating_after` and
`expected` per player per match (retirements included, so Analiz's residual-based corrections
see them too — not separately backtested). `age_group`
per player is the category they currently play in (`current_category`: most of their matches
in the last 365 days, tie → most recent; no recent match → last match's group). Owner rejected
both "highest ever played" (one 14 yaş match made MTB-12 kids '14') and birth-year categories
(younger kids routinely play up). Rankings give `overall_rank`,
`age_group_rank` (per gender+category), and `gender_rank`. The rankings UI has separate
category and gender selects; category-only lists are ordered by `overall_rank` and numbered 1..n.
İ-KORT's klasman lists only hold the two birth years of each category (KLASMAN_12 = the 12-yaş
years), so younger kids playing up are missing there; `scrape_klasman_profiles.py` reads their
"Genel Klasman Puanı/Sırası" from profile pages (same numbers as the lists) into
`type='KLASMAN_GENEL'` rows for the latest list week (players with a 12/14 yaş match in 365 d
and no list row; refresh runs it, ~800 fetches once per published week).
When the rankings API is called with `age_group` filter, `wins`/`losses` are the
player's matches in that age group only (not career totals) — precomputed as
`player_ratings.ag_wins/ag_losses` (W-L in the player's current `age_group`, which is what the
filter selects). The rankings `kp` column is `players.kp` (latest klasman puanı), also written by
`build_ratings.py` — so rankings/players run on the core web DB alone. Filter option lists (birth years,
age groups) come from `web_precomputed` key `facets` (`build_web_db.compute_facets`), not
`SELECT DISTINCT` scans; serve.py still runs the DISTINCT queries (same output).

**Rankings list (`/api/rankings`) is driven from the `players` table**, LEFT JOINing
`player_ratings` — so unrated players (no Elo yet) still appear, sorted last. Filters
(`club_id`, `gender`, `birth_year`, `city`, `q`) hit `players` columns, not `pr.*`.
`active_only` is **opt-in** (last 6 months); default shows everyone. Each row also carries
`club_abbrev` (from `clubs.abbrev`) and `kp` (latest İ-KORT klasman puanı).

**Backfilled players' gender:** players missing from the directory (added from match data by
`build_db.backfill_missing_players`) get `gender` = majority of the singles events they played,
so gender-filtered lists don't drop them.

**`clubs.abbrev`** (populated by `build_db.py::populate_club_abbrev`): trusted unique
abbrev from `club_abbrev_map.json` first, else the most common non-FERDI abbrev seen in
that club's match data. Used as the inline club tag in rankings.

**klasman puanı** (`scrape_klasman_puan.py` → `klasman_puan` table): official İ-KORT
ranking points, keyed by `player_id, year, week, type`. Rankings show the latest value;
player profiles chart the history.

**match_id** is `md5(tournament|dayId|court|matchCode|rawText)[:16]` — deterministic, so
rebuilds are idempotent.

## Web app

`work/serve.py` is a stdlib `http.server` JSON API + static SPA (`work/web/index.html`,
vanilla JS, hash routing). Endpoints: `/api/stats`, `/api/rankings`, `/api/player/{id}`,
`/api/h2h/{a}/{b}`, `/api/common/{a}/{b}`, `/api/players`, `/api/tournaments`,
`/api/tournament/{id}`, `/api/clubs`, `/api/search`, `/api/matchup`, `/api/field_strength`, `/api/elo_report/{id}`. Opens DB read-only. Port 8001.
Static files under `work/web/` are served by `send_file`, which sets MIME from a small
extension map (`.html/.js/.css/.svg/.png/.json`) — anything else is `octet-stream`, so a
new static asset type that must render in-browser (e.g. `.svg`) needs adding there.

**`index.html` always uses `dbApi` (in-browser sql.js, split across two DBs).** The
`serve.py` JSON API endpoints exist for direct testing (curl etc.) but the UI never hits
them — `const api=p=>window.dbApi(p)` is hardcoded. Keep the two in sync: any endpoint
change in `serve.py` must be mirrored in the `dbApi` block, and vice versa.
`work/build_web_db.py` produces the browser DBs; see `work/web/DEPLOY.md`.
After data changes: run `build_web_db.py` + `gzip -9 -f work/web/tennos-web.db
work/web/tennos-web-detail.db` to refresh both browser DBs.

**Match-level data comes from Cloudflare D1 (Dec 2026).** Routes in `DB_CORE_ROUTES`
(player, elo_report, h2h, common, tournament, club_opponents, club_vs_club, matchup) are
implemented once in `work/web/dbcore.js` (async, `db.all(sql, params)`), loaded by
index.html *and* imported by the worker. The browser calls the worker's
`/db/{route}?…&v=<data version>`; the worker runs dbcore on D1 (binding `DB`, database
`tennos`, smart placement) and edge-caches the answer for a day when D1's `meta.version`
equals `v` (version = `web_precomputed` key `meta`, written by build_web_db). If the worker
fails (or `localStorage.kxLocalDb='1'`), the browser falls back to downloading the detail db
and running the same dbcore code on sql.js — so a first visit normally never downloads the
~50 MB file. D1 free plan: 50 queries per request (dbcore endpoints use ~6, ids passed via
`json_each`, never one query per row), 5M rows read and 100k written per day, 10 ms CPU.
**D1 sync:** `work/sync_d1.py build` makes the snapshot (only the tables/indexes dbcore
uses); the daily workflow diffs it against the last synced one (release asset
`d1-synced.db.gz`) and applies only changed rows with `wrangler d1 execute` (secret
`CLOUDFLARE_API_TOKEN`). A full load (`sync_d1.py full`) reads/writes millions of rows —
it uses up a free-plan day; avoid it. `field_strength` is precomputed (`web_precomputed`
key `fieldStrength`), not a D1 route.
The browser detail db is slimmed for the fallback (`build_web_db.slim_detail`):
klasman_puan keeps only player_id/year/week/type/puan, matches drops day_id and the
match_id PK index (rowid order kept) — ~51 → ~34 MB gz. `sync_d1.py build` therefore
reads matches/klasman_puan from `outputs/tennos.db` (`--full-src`), so D1's schema and
diff keys stay unchanged.

**Browser DB is split core/detail for fast first paint.** `tennos-web.db.gz` ("core":
clubs/players/tournaments/player_ratings + a `web_precomputed` table holding the home
page's stats, computed once in `build_web_db.py` rather than via live correlated
subqueries) loads eagerly in `bootDB`. `tennos-web-detail.db.gz` (matches/
klasman_puan/player_rating_history, plus a self-contained copy of the core tables since
sql.js can't ATTACH a second DB from bytes) loads lazily via `window.ensureDetail()`,
only as the fallback for `DB_CORE_ROUTES` (see above). A new endpoint that queries
matches/klasman_puan/player_rating_history belongs in dbcore.js (+ `DB_CORE_ROUTES`), or it
will throw "no such table" against the core-only DB.

**Cache-busting:** `bootDB`/`ensureDetail` fetch `tennos-web(-detail).db.gz?v=<DB_SCHEMA_VER>`.
When either web DB's shape changes (new column/table/index), **bump `DB_SCHEMA_VER`** —
otherwise returning visitors run new SQL against a browser-cached old DB and get
`no such column ...`. Data-only refreshes (no schema change) don't need a bump.

**Theming / palettes:** light + dark theme × four palettes, one per Grand Slam court
surface — `ausopen` (cyan), `clay` (Roland-Garros), `grass` (Wimbledon), `hard`
(US Open). Each is a `[data-palette=...]` CSS-var block (and a `[data-theme="dark"]...`
variant); both attributes are set on `<html>` from `localStorage` before first paint.
`PAL_ORDER` (cycle order) and `PAL_META` (slam name, host-city label, logo `<img>`) live
in the head `<script>`. Palettes are labelled by **host city** (Paris/Londra/New York/
Melbourne) since two are hard court. Controls: 4-swatch row in the sidebar + topbar
(desktop), single tap-to-cycle button on mobile (`cyclePalette`). Emblems are the real
tournament logos in `work/web/logos/*.svg` on a white chip — trademarked, kept at the
owner's request.

**Tooltips:** one pattern app-wide. Write hints as plain `title="…"` (or `data-tip`); a
delegated handler (top of the app script) moves them to `data-tip` and shows the `.tt`
bubble on hover/focus/tap — never add another tooltip style. Chart.js tooltips use
`chartTip({...})` for the same look.

**Profile page:** photo = worker `/ikort/{id}` → `photo` (ikort `playerp_img`; null for the
empty placeholder), loaded with `referrerpolicy=no-referrer` (ikort 403s foreign referers),
click → full-size overlay. Stat cards: rank (age group + gender), win % career vs last 12
months (played matches only), total matches split into played vs W.O./retired (W.O. and
retirements never count toward W-L; retirements move Elo at half weight). Rank card has a
gauge of the category's Elo spread (`/cat_stats`: min · median · 10th-best · max). One Chart.js
chart holds Elo (`rating_after`, left axis) and klasman puanı (right axis), with
İkisi/Elo/Klasman toggles; players with no list history (only a few `KLASMAN_GENEL` weeks) get a
"Klasman birikimi" step line = döküm rows ikort marks as counted (`counted`, their sum = Genel
Klasman Puanı, checked 25/25), cumulated by date — not the real value of past weeks.

**Elo raporu** (profile → click the Elo box, or `#/player/{id}?elo=1`): popup built from
`/elo_report/{id}` (`api_elo_report` in serve.py ↔ `elo_report` in dbApi). Per match it
recomputes the tier and score-margin multipliers (`ELO_RPT` constants — keep equal to
build_ratings, incl. `RETIRE`=`RETIRE_WEIGHT`; margin uses the *winner's* game share) and recovers
K = Δ / ((won−exp)·tier·margin·retire). Retirement rows carry `retired` (chip "çekildi · ×0,5").
Age drift = `rating_before` − previous `rating_after`. Shows the model rating (no age adjustment);
the waterfall is start (1500 + offset(age at first match)) + wins + losses + "Yaş gelişimi".

**Karşılaştırma analizi** (compare screen, `cmpAnalysisHtml` in index.html): rule-based text,
no AI tokens — built from `/elo_report` of both players (pre-match expected, opponent Elo, game
share, tournament), `/matchup?p=a&opps=b` (Analiz p, pElo, `adj` → which correction moved it) and
`/common`. Sections: data caveats (unrated, idle >365 d, <10 matches, RD >85, different gender) ·
Bugün (Elo gap → başa baş <55% / hafif <65% / favori <80% / açık favori; birth-year gap; ±6-month
percentiles) · G-M (12-month table, expected vs actual wins, opponent-Elo bands; explains when
win % and Elo disagree) · aralarındaki maçlar (Elo and p at the time, upsets, close losses ≥45%
games, rating change since the last meeting ≥80 apart) · gidişat (3/12-month change only over
periods with matches, gap closing/opening ±40, biggest ±60 single-tournament move, caution when
≥60% of a ≥100 rise came from one event) · ortak rakipler · modelin özeti. Turkish suffixes via
`trGen`/`trDat` (vowel harmony + palatal-l names like Alp'in).
Below it (Dec 2026): **YZ ile yorumla** — `cmpFacts` sends only numbers to worker `POST /ai/compare`,
which builds the prompt itself (`comparePrompt`; never forwards free text), calls Groq
(`MODEL` = `qwen/qwen3.8-27b`; llama-3.3-70b was retired by Groq) and edge-caches the answer a day
per SHA-256 of model+prompt. The UI flags any number in the answer that isn't in the prompt
(`cmpAiCheck`). Groq free tier: 1000 req/day, 8000 tokens/min per model (~1700 tokens per
answer). **PDF olarak kaydet** (`cmpPdf`) opens a print-styled window (template + AI text) and
calls `print()` — no PDF library.

**Analiz screen (`#/analysis?p=&t=&g=&run=1`)** — player + tournament → win probability
vs every entrant. Entry lists come live from ikort through the Cloudflare Worker
(`work/cloudflare-worker.js`: `/ikort/tournament/{id}` → singles groups,
`/ikort/participants/{groupId}` → entrants), because ikort sends no CORS headers. Deploy
the worker with `npx wrangler deploy` (`wrangler.toml` at repo root; worker `kortex-groq`
lives on the bahadiruner82 Cloudflare account; `GROQ_API_KEY` is a secret there, kept
across deploys). Scoring is `/matchup?p=&opps=` — `matchup_model()` in `serve.py`,
mirrored by `matchupModel()` in `dbApi` (keep `MU_*`/`MU` constants identical). It is
Elo probability (ratings aged forward to today with the same activity-scaled drift;
no-history players start at `1500 + offset(age)` — `MU_AGE`/`MU_SCALE` must equal
build_ratings' constants) + capped
log-odds corrections (H2H, common opponents, vs opponent's club, last-10 form), all built
from Elo *residuals* (`won − expected`, read from `player_rating_history`), so results Elo
already counts aren't double-counted. H2H, common-opponent and form use *score-aware* residuals
(`sres = MU_SHARE_C·(game_share − MU_GEXP[expected bin])`, i.e. games won vs expected);
club keeps win/loss. `MU_GEXP`/`MU_SHARE_C` identical in serve.py and dbApi.
No shrink toward 50% for few-match players (only `idle > 180 d` → ×0.95; they still lower the
`confidence` label): the old 0.8/0.9 shrink cost log-loss in both the old and the SCALE-190 model
(Dec 2026, last 6 months, 17k matches: Analiz 0.39448 → 0.38909 with the new Elo).
Weights were tuned by backtest; if you change them, re-run a backtest (fit on older
matches, check on the last 6 months) rather than eyeballing.
Extras on the Analiz screen (display only, never fed into `p`): **sahadaki yerin** (player's
Elo rank vs KS rank in the field; `Alternatif` entrants are excluded from ranks), **saha gücü**
(top-16 mean `ratingNow` vs `/field_strength` = same age/gender fields of the last 365 days),
per-opponent **KS vs Elo mismatch** chip, **puan kaynağı** (on demand: worker
`/ikort/{pid}/klasman`, counted rows bucketed K1/K2 · MTB/TŞ/Master · Haftasonu · Gelişim Ligi ·
Yurtdışı · Çift; cached 24 h in localStorage) and **tablo yolu** (worker
`/ikort/fixture/{main|eleme}/{groupId}` → bracket slots; `anSimBlock` propagates who-reaches-
each-slot distributions, player's matches use the Analiz `p`, other pairings plain Elo on
`ratingNow`; unplayed eleme → main-draw empty slots = mix of eleme group winners). Weekend
tournaments use round-robin performance groups, so they get no tablo yolu. In the path table, played rounds show the
probability *at that match* (`/matchup?asof=<match day>`, both sides' earlier tournament matches
included), unplayed rounds use today's data; one line gives the draw-time forecast (results
ignored, eleme winners' main slots = their group's forecast, data as of the first day). For a tournament
that has started, Analiz calls `/matchup?...&asof=<start date>&t=<tid>` (both serve.py and dbApi):
histories cut to matches before that day (or the tournament's first match if earlier — eleme starts days before ikort's start date) and ratings aged to it, so its results don't leak.

Player search (`/search` + `dbApi.search`) joins `clubs` for `club_abbrev`; the compare
picker shows it in parens after the name, falling back to `(FERDI)` when the player has
no club.

**Denormalized for cheap reads** (keep pages off per-row lookups; matters for a hosted DB
like D1 that bills rows read): `matches.sets_json` packs the match's sets
(`[[p1_games,p2_games,p1_tb,p2_tb,isMatchTiebreak],...]`, `build_db.pack_sets`) — every score
renderer reads it (`match_sets()` in serve.py, `setsOf()` in dbApi) and the web DBs ship **no
`sets` table**. `matches.winner_rating/loser_rating` (written by `build_ratings.write_match_ratings`)
= each side's `rating_after` of their last match on an earlier day, rounded half-up like JS
`Math.round`; profile `opponentRating`/`viewerRating` and tournament `winnerRating`/`loserRating`
read them. Analiz's club correction looks up only the clubs of opponents in the loaded
histories (`muClubMap` / `json_each`), not the whole players table.

Score rendering: `sets.p1/p2` follow the match's player order, not winner-first. `matches`
stores `p1_id`/`p2_id`; `build_score` orients the score by whether the viewer is `p1_id`
(passing `won` instead is the classic bug — it reverses scores for losers shown as p1).
`build_set_score` gives the winner-perspective set count ("2-1") used in compare/h2h.

Tournament detail (`/api/tournament/{id}`) reports per-event `championId`/`championName`
**and** `finalistId`/`finalistName` from the main-draw final (`finalsOf` in dbcore /
`mu_finals` in serve.py): the highest-numbered `Ana Tablo` match (M31 in a 32 draw), only
when that number is 2^k−1 and the match has been played. Cup tournaments have no `Final`
stage in the data; weekend tournaments' `Final` stage is the final day's group round (one
per group G1..Gn), so they have no champion. `/player` also returns `lastFinals` (finals of
the player's latest tournament) for the profile's last-tournament card. Each match also carries `winnerRating`/`loserRating` — each player's Elo
*going into that match day* (`matches.winner_rating/loser_rating`), not their current rating.

## Data shapes

- Tournament detail JSON: `tournament` (fields, rawFields, notes), `groups`,
  `matchSchedule[].matches[]` (players with scores/sets, `result.winner/loser` by id).
- Field names are Turkish camelCase; `FIELD_KEYS` in `scrape_tournament_details.py` maps
  Turkish labels → normalized keys.
- `players.json`: playerId, name, birthYear, gender, clubId (name-matched), city.

## Birth dates (private-ish data)

Player profiles show only birth *year*, but each tournament group's participant list
(POST `/home-filter-tournumant-participant-list`, CSRF token from `turnuva-detay/{id}`)
shows full DD-MM-YYYY anonymously. `scrape_birth_dates.py` collects them greedily
(newest tournaments first, only groups with an undated rated player; resumable via
`outputs/birth_dates_groups.json`). Full scrape ≈ 2h; daily refresh runs it `--limit 200`.

**Rules (owner's decision):** full dates are used **only in the Elo formula**
(`build_ratings.py` ages players by exact date; backtest test log-loss 0.4169 → 0.4160).
The UI/web DBs show **birth year only** — never put dates in `build_web_db.py` output.
The repo and the `outputs-data` release are **public**: `outputs/birth_dates.json` is
excluded from `outputs.tar.gz` and stored only as the encrypted release asset
`birth_dates.json.enc` (`openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -a`, key = repo
secret `BIRTH_DATES_KEY`; local copy `~/.config/tennos/birth_dates_key`). CI decrypts it
before refresh and re-encrypts after. Never commit or upload the plain file.
