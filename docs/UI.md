# Web app (work/web/index.html)

Vanilla JS single-page app with hash routing. `const api=p=>window.dbApi(p)` is hardcoded:
- **Non-match routes** run on the core sql.js DB.
- **`DB_CORE_ROUTES`** (player, elo_report, h2h, common, tournament, club_opponents,
  club_vs_club, matchup, klasman_rank) go to the worker's `/db/{route}?…&v=<data version>`, which runs
  `dbcore.js` on D1. On failure, or with `localStorage.kxLocalDb='1'`, the same `dbcore.js`
  runs on the detail DB in the browser.

`serve.py` mirrors every endpoint as `/api/*` for curl and testing; the UI never calls it.
Keep both in sync.

**serve.py details.** Endpoints: stats, home, rankings, player, h2h, common, players,
tournaments, tournament, clubs, club, club_opponents, club_vs_club, search, matchup,
field_strength, cat_stats, elo_report, ikort, klasman_rank, peers. It opens the DB read-only on port 8001.
`send_file` sets MIME types from a small map (`.html/.js/.css/.svg/.png/.json`); anything
else is served as octet-stream.

## Kortex shell and screens (redesign)

The Kortex design (`design/kortex/`, local only, never committed) is implemented in three
files loaded after `index.html`'s own script:
- **`metrics.js`** (`KxM`, pure, node-testable): Turkish number format, confidence (A-00:
  n<5 yetersiz, 5–9 or RD>85 or idle düşük, 10–29 orta, ≥30 yüksek), `buildGames` (joins
  `/elo_report` rows to `/player` matches), period windows (start = today − ⌊months×30.44⌋,
  end Elo = `adj_rating`), opponent bands (match-day opponent Elo − my rating before, ±80),
  upsets (won vs ≥50 higher), close/dominant scores, form, 13-point monthly series.
  Tests: `tests/test_metrics.py`.
- **`kx.js`** (`KX`): shell (sidebar ≥1024 px, icon rail 600–1023, header + 5-item bottom
  nav <600), on-device store `localStorage['kx-store-v1']` (follows, "benim oyuncum", last
  visit per player; nothing is sent to a server), player switcher and "Daha fazla" sheets,
  toast with undo, shared components (tile, confidence pill, match row, segmented control,
  bands, empty/error/skeleton states, GELECEK band), SVG line chart.
- **`kx-screens.js`** (`KXS`): one function per route. `#/` is Oyuncum (or İlk ziyaret when
  nothing is followed); the old stats home is gone.

Routes added: `#/takip`, `#/seviye/{id}`, `#/mac/{matchId}`, `#/rakip/{a}/{b}`, `#/yardim`,
`#/ayarlar`, `#/rapor/…`, `#/player/{id}/performans`, `#/player/{id}/maclar`, and the
GELECEK screens `#/simulator`, `#/bildirimler`, `#/asistan`, `#/sezon`, `#/benzer`.

**GELECEK screens** (NOT NOW band on each; nothing here is launched):
- Sıralama simülatörü (`#/simulator?h=50|100|200`, F-304): 12 yaş only, 14 yaş shows "tablo
  doğrulanmadı". Round points are the TTF table checked against 2026 lists (`SIM12` in
  kx-screens.js); the counted results come live from İ-KORT "Klasman Puan Detayları"
  (`/ikort/{id}/klasman`, best 6 singles, `KxM.simDetail`), new totals from `KxM.simNew`, ranks
  from `klasman_rank` per hypothetical total ("—" if the worker can't answer).
- Bildirimler (F-503): preview built from followed players' real results of the last 7 days.
- Asistan (F-502): fixed questions answered with real computed figures; input disabled.
- Sezon planı (F-305) and Benzer yollar / Zemine göre Elo (F-209, F-506): fully *temsili*,
  labelled so; no player data.

**Profil** (`#/player/{id}`, tabs `?tab=turnuvalar`, `?elo=1` opens the Elo report): status
strip (same four tiles as Oyuncum), Elo chart with optional klasman-points overlay (own
scale), "Kime karşı nasıl?" (12-month bands, close/dominant), last five matches, a
rule-based Değerlendirme (GÖZLENEN / İSTATİSTİKSEL BULGU / YORUM / ÖNERİ; every number from
the windows, no technique talk), most-played opponents and last tournament. The previous
profile (AI analysis, İ-KORT klasman detail, charts) stays at `#/player/{id}/klasik`.

**Performans** (`#/player/{id}/performans?p=3|6|12`): Elo change split into match results
(sum of per-match deltas) and the rest (age drift and other adjustments), expected vs actual,
opponent quality per quarter of the window, yaşına göre change (only when this device holds
an earlier snapshot), band table with expected wins and Elo effect, tier table, close/dominant
matches, milestones, and the FAZ 2 Rekabet profili (verified pattern needs high confidence,
n ≥ 30; everything else is "olası eğilim"; style/technique always "bilinmiyor").

**Maçlar** (`#/player/{id}/maclar?d=3|6|12|all&r=G|M&b=g|d|z&k=<tier>&u=1&s=1&pg=`): rated
matches (walkovers are not in the Elo history), filters kept in the hash, 25 per page
(phones: "Daha fazla yükle"). "Beklenen" is the pre-match `expected`; below 40 % and won =
"beklenenin üstü", above 60 % and lost = "beklenenin altı". **Maç detayı**
(`#/mac/{matchId}?p={id}`): score card, pre-match probability, Elo effect, head-to-head,
next round, observed/interpretation notes; no serve/shot statistics (İ-KORT has only scores).

**Karşılaştır** (`#/compare?a=&b=`): two slot cards (pick from the follow list or search),
side-by-side table with ◆ on the better value (no overall "winner"), both Elo lines on one
scale, matches between them, common opponents, next-match probability
1/(1+10^(−Δ/190)) and a short YORUM. The previous analysis stays at `&klasik=1`.

**Turnuvalar** (`#/tournaments?tab=acik|gecmis|takvim`): "Açık turnuvalar" is the FAZ 3
empty state (no verified source; current records are all cancelled), "Geçmiş" lists the
selected player's tournaments (path, W–L, Elo change), "Tüm turnuvalar" is the previous
searchable list. **Turnuva + Analiz** (`#/tournament/{id}?p={player}`): retrospective view
for a player who played there — field strength (median of ratings at each player's first
match there), entry rank, teammate, a dot strip of the field, pre-match probability vs
result per opponent, probability of winning every qualifying match (product of the
pre-match expectations), and the klasman change (no simulation). Without a player who
played, or with `&klasik=1`, the previous tournament page is shown. The pre-tournament
Analiz (`#/analysis`, leak-free `asof`) is unchanged.

**Klasman source.** `klasmanOf` takes the 12/14 yaş list (own age group first); players with
neither (8–10 yaş) fall back to `KLASMAN_GENEL`, shown without a list label. The genel list is
incomplete in our data, so its rank — and the points of players on no list at all — come from
the player's İ-KORT profile (`K.ikortKlasman`, worker `/ikort/{id}/klasman`, cached a day). Takip
fills those cells after drawing; status tiles show "İ-KORT sırası" / "İ-KORT profilinden".

**Name spelling.** İ-KORT names are upper case and often typed with a plain `I` where Turkish
needs `İ` (NEHIR). `KxM.titleTR` would turn that into "Nehır". On boot the core DB's player and
club names are counted per word (`KxM.nameFixMap`): if the spelling with `İ` at some `I`
positions is strictly more common, it is used (NEHIR → Nehir); otherwise `ı` stays (YILMAZ →
Yılmaz). Display only; saved follow names are re-spelled once (`store.renorm`). Fully ASCII
typos (SAATCIOGLU) can't be repaired.

**Other Kortex screens.** Seviyemdekiler (`#/seviye/{id}`, `peers` route, top 8 → 50),
Rakip kartı (from lists `KXS.rakipOpen`: bottom sheet below 600px, side panel above; direct link `#/rakip/{me}/{opp}` is a full page), Yardım (`#/yardim?k=`, glossary), Ayarlar
(`#/ayarlar`: my player, light/dark/system theme, list code, clear list, privacy),
Aile raporu (`#/rapor/aile/{id}`, last 30 days, print-ready) and Takım raporu
(`#/rapor/takim`). Oyuncular (`#/rankings`) opens with the season insights that used to be
on the home page (collapsible; only on the unfiltered first page).

**Takip** (`#/takip`): followed players from the on-device store, Elo ↓, 3-month change,
yaşına göre, klasman, last match; select two to compare (matches between them and common
opponents come from their own Elo histories, no extra request). "Başka cihaza taşı" exports
the list as a `KX1.` code (base64 JSON: id, name, birth year, role) and imports it; nothing
goes to a server. **Takım** (`#/takip?takim=1`, FAZ 4): players marked "Takım arkadaşı";
alert rule = ≥5 matches in 3 months and Elo change below +10 ("Elo durağan"), "yaş
beklentisini aşan" = 3-month change above the ~30 age drift.

**Klasman rank** (`klasman_rank`, A-11) is computed (players of that list and gender with
more points + 1) and always labelled "hesaplanan, resmi değil". The client calls it through
`dbApiSoft`: a failure only blanks that tile and never sets `remoteOff`.
**Seviyemdekiler** (`peers`, core DB): same gender, birth year ±1, `adj_rating` ±75, last
match within 365 days of the data day; nearest first, then most recent.

## Lists

**Rankings (`/rankings`).** Driven from `players` LEFT JOIN `player_ratings`, so unrated
players still appear, sorted last.
- Filters (`club_id`, `gender`, `birth_year`, `city`, `q`) hit `players` columns.
- `active_only` is opt-in (last 6 months).
- Rows carry `club_abbrev` and `kp`.
- With an `age_group` filter, W-L = `ag_wins/ag_losses`. Category-only lists are ordered by
  `overall_rank` and numbered 1..n.
- Filter option lists come from `web_precomputed.facets`; serve.py still runs DISTINCT
  queries (same output).

**Search.** `/search` joins `clubs` for `club_abbrev`. The compare picker shows it in parens,
falling back to `(FERDI)`.

## Profile

**Photo.** Worker `/ikort/{id}` → `photo` (ikort `playerp_img`; null for the placeholder),
loaded with `referrerpolicy=no-referrer` because ikort returns 403 for foreign referers.
Clicking opens a full-size overlay.

**Stat cards:**
- Rank (age group + gender), with a gauge of the category's Elo spread (`/cat_stats`: min ·
  median · 10th-best · max).
- Win % career vs the last 12 months (played matches only).
- Total matches, split into played vs W.O./retired. W.O. and retirements never count toward
  W-L.

**Matches and form band.** Matches are listed newest first, with same-day matches in playing
order (`ELO_MODEL.md`). The "Son Form Bandı" shows the latest 30 matches in chronological
order.

**Chart.** One Chart.js chart: Elo (`rating_after`, left axis) and klasman puanı (right axis),
with İkisi/Elo/Klasman toggles. Players with no list history get a "Klasman birikimi" step
line: the döküm rows ikort marks as counted (their sum = Genel Klasman Puanı, checked 25/25),
cumulated by date. It is not the real value of past weeks.

**Elo raporu.** Click the Elo box, or open `#/player/{id}?elo=1`. Details in `ELO_MODEL.md`.

## Compare — "Karşılaştırma analizi" (`cmpAnalysisHtml`)

Rule-based text with no AI tokens. Built from `/elo_report` of both players, `/matchup?p=a&opps=b`
and `/common`. Sections:
- **Data caveats:** unrated, idle >365 d, <10 matches, RD >85, different gender.
- **Bugün:** Elo gap → başa baş <55% / hafif <65% / favori <80% / açık favori; birth-year
  gap; ±6-month percentiles.
- **G-M:** 12-month table, expected vs actual wins, opponent-Elo bands.
- **Aralarındaki maçlar:** Elo and p at the time, upsets, close losses (≥45% of games), rating
  change since the last meeting (≥80 apart).
- **Gidişat:** 3/12-month change over periods with matches, gap closing/opening ±40, biggest
  ±60 single-tournament move, a caution when ≥60% of a ≥100 rise came from one event.
- **Ortak rakipler.**
- **Modelin özeti.**

Turkish suffixes come from `trGen`/`trDat` (vowel harmony + palatal-l names like Alp'in). AI
add-on: `AI_ANALYSIS.md`.

## Analiz (`#/analysis?p=&t=&g=&run=1`)

Player + tournament → win probability vs every entrant (`ELO_MODEL.md`). Entry lists come
live from ikort through the worker (ikort sends no CORS headers):
- `/ikort/tournament/{id}` → singles groups.
- `/ikort/participants/{groupId}` → entrants.
- `/ikort/fixture/{main|eleme}/{groupId}` → bracket slots.

**Display-only extras** (never fed into `p`):
- **Sahadaki yerin:** Elo rank vs KS rank in the field. `Alternatif` entrants are excluded.
- **Saha gücü:** top-16 mean `ratingNow` vs `/field_strength`, i.e. the same age/gender fields
  of the last 365 days (precomputed in `web_precomputed.fieldStrength`).
- **KS vs Elo mismatch** chip per opponent.
- **Puan kaynağı:** on demand via worker `/ikort/{pid}/klasman`. Counted rows are bucketed
  K1/K2 · MTB/TŞ/Master · Haftasonu · Gelişim Ligi · Yurtdışı · Çift, and cached 24 h in
  localStorage.
- **Tablo yolu.** `anSimBlock` propagates who-reaches-each-slot distributions.
  - The player's own matches use Analiz `p`; other pairings use plain Elo on `ratingNow`.
  - Unplayed eleme → the main-draw empty slots are a mix of the eleme group winners.
  - Played rounds show the probability at that match (`asof`).
  - One line gives the draw-time forecast.
  - Weekend tournaments (round-robin groups) get no tablo yolu.

## Tournament detail

Per event: `championId/Name` and `finalistId/Name` (`DATA_MODEL.md`). Each match carries
`winnerRating`/`loserRating`, each player's Elo going into that match day. `/player` returns
`lastFinals` for the last-tournament card.

## Look and feel

**Themes.** One light theme and a dark theme (`[data-theme="dark"]`), tokens in `kx.css`.
`localStorage['tennos-theme']` is applied before first paint; Ayarlar toggles it. The old
inline CSS sits in `@layer legacy` and `kx.css` in `@layer kx`, so Kortex styles win where
both define a class. Kortex result boxes are `.rw/.rl/.ro` (legacy `.w/.l` stay text
colours). Fonts: Space Grotesk (display), Inter (UI), JetBrains Mono (labels).

**Tooltips.** One pattern app-wide. Write plain `title="…"` (or `data-tip`); a delegated
handler moves it to `data-tip` and shows the `.tt` bubble. Never add another tooltip style.
Chart.js uses `chartTip({...})`.
