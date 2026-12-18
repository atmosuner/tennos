# Web app (work/web/index.html)

Vanilla JS single-page app with hash routing. `const api=p=>window.dbApi(p)` is hardcoded:
- **Non-match routes** run on the core sql.js DB.
- **`DB_CORE_ROUTES`** (player, elo_report, h2h, common, tournament, club_opponents,
  club_vs_club, matchup, age_bench) go to the worker's `/db/{route}?…&v=<data version>`, which runs
  `dbcore.js` on D1. On failure, or with `localStorage.kxLocalDb='1'`, the same `dbcore.js`
  runs on the detail DB in the browser.

`serve.py` mirrors every endpoint as `/api/*` for curl and testing; the UI never calls it.
Keep both in sync.

**serve.py details.** Endpoints: stats, home, rankings, player, h2h, common, players,
tournaments, tournament, clubs, club, club_strength, club_opponents, club_vs_club, search, matchup,
field_strength, cat_stats, elo_report, ikort. It opens the DB read-only on port 8001.
`send_file` sets MIME types from a small map (`.html/.js/.css/.svg/.png/.json`); anything
else is served as octet-stream.

## Oyuncum and Takip (`oyuncum.js`)

Two screens in the classic look (same cards, tables, palettes and nav), logic ported from the
Kortex redesign branch. Numbers come from `metrics.js` (`KxM`: confidence levels, 3/6/12-month
windows, opponent bands ±80 on match-day Elo, upsets ≥50, age drift 120 Elo/year, form, since
last visit).

- **Follow list** (`localStorage['kx-store-v1']`, this device only): `{follows:[{id,name,by,club,
  role:'mine'|'team'|'other'}], mine}`. Added from Takip › "+ Oyuncu ekle", from the
  "☆ Takip et" button on a player profile, or from the first-visit search on Oyuncum. A short code
  moves the list to another device (no server): `KxM.packFollows` gives `K2-` + player ids in
  base 36 with a role suffix (`B` benim, `T` takım), e.g. `K2-3u0pB-3jiwT-3kuy`; names are fetched on
  import. "Link paylaş" shares `#/takip?k=<code>` (Web Share, else clipboard); opening it asks
  before adding. "Kod gir" also accepts the link and the older `KX1.` base64 codes.
- **Player screen = two tabs** (`Oy.tabs`): **Profil** `#/player/{id}` (the classic profile) and
  **Elo raporu** `#/player/{id}/elo` (the report drawn in the page; `?elo=1` and the old
  `/ozet` address redirect). The menu's "Oyuncum" (`#/oyuncum`) opens my player's profile and
  stays highlighted on my player's tabs; with nothing chosen it shows the first-visit search.
  Özet (`#/`) is first in the menu and stays the home page.
- **Profile extras** (`Oy.profileExtra`, into `#oyExtra`, right below Son form bandı):
  - **Son turnuva:** the last tournament's matches with the pre-match win probability (`expected`
    from `/elo_report`), Elo change (before its first to after its last match), upsets, wins vs
    expected. One `/tournament/{tid}` call (`fieldInfo`) adds a sentence: field size and the
    player's Elo rank in their event (each entrant's Elo going into their first completed match),
    field median, the chance of winning every eleme match when the player came through eleme,
    and the last match. No per-visit tracking.
    Layout: tournament name (link) and dates under the heading; four KPIs in one row (G–M with
    match count, Elo, sürpriz, wins vs expected with the expected count); the field facts as a
    compact labelled grid (Saha / Eleme / Sonuç); each match on two lines (opponent and score,
    then stage · rakip Elo · şans % (pre-match win probability) · Elo change · sürpriz).
    On desktop (>980px) an "Önceki turnuvalar" list (date, G–M, Elo from matches) fills the card
    next to the taller Gelişim card: 3–9 tournaments, more when the last one had few matches.
  - **Gelişim 3/6/12 ay** (two tables with the same columns: Rakip / Kademe · G–M · Kazanma bar
    coloured red→green by win %, plain % for every row · Elo from matches; one footnote): Elo change
    vs the age expectation, expected vs actual wins, opponent bands (±80) and tournament level
    (Haftasonu / Kat. 2 / Kat. 1 / MTB-Süper-TŞ), all from `KxM.windowStats`. A match-shape table
    (close / mid / one-sided by score) was tried and removed: it mostly repeated the opponent bands
    on tiny samples and invited a "mental strength" reading. `KxM.closeness` stays, unused.
  - **Tie-break table** (same columns as the others; rows Set / Maç; follows 3/6/12 ay): won and
    lost tie-breaks in the period, Elo = change of the matches that had one; career totals in the
    footnote (`KxM.tiebreaks`/`tbStats`). Set tie-break: a set ending 7-6, or 5-4 in short sets to
    4. Match tie-break: a deciding 3rd set of 10+ (2 clear), or 7+ after two short sets. Scores
    carry no tie-break points, so only the winner is known.
- **Profile sections closed by default:** Sezonlar, Klasman Puan Dökümü and Maçlar are
  `<details>`. The profile has no Elo chart (the Elo raporu tab has "Reyting
  yolculuğu"); the old Elo + klasman Chart.js card was removed, so the klasman trend line is gone.
- **Sezonlar** (was Yıllık G/M): one row per year, newest first: turnuva count, G–M of completed
  matches, win-% bar, age groups, Elo after the year's last match and its change from the
  previous year-end (first year: from the Elo before the first match; age drift included).
  The current year shows today's rating (`adj_rating`, the profile number, age growth since the
  last match included), so the Fark column sums to today's rating minus the start.
  Turnuva and Kategori are hidden below 600px.
- **Maçlar | Rakipler** (one card; replaces "En Çok Karşılaşılan"): Rakipler lists opponents met
  twice or more (else the most frequent, max 20) with matches, G–M and last meeting, built from
  `recentMatches`. Tapping a row switches to Maçlar filtered to that opponent (chip with
  Karşılaştır and ✕); ⇄ opens the compare screen.
- **Takip** (`#/takip`): table (cards below 980px) sorted by Elo, roles, 3-month change,
  klasman, last match; Benim oyuncum's row/card is tinted (`--accent-soft`); pick two to compare
  (head-to-head and common opponents); ⋯ menu to change the role or unfollow (with undo).
  "Başka cihaza taşı": Link paylaş · Kodu kopyala · Kod gir (see Follow list above). No settings
  card; the theme is the sidebar light/dark toggle.
- **Klasman:** 12/14 yaş list first, else `KLASMAN_GENEL` (8–10 yaş). The rank, and the points of
  players on no list in our data, come from the player's İ-KORT profile (`/ikort/{id}/klasman`,
  cached a day).

## Sözlük and page basics

- **Sözlük** (`#/sozluk`, `?k=` scrolls to a term; menu item): one card per number (Elo, yaş gelişimi,
  yaşına göre seviye, klasman, kazanma olasılığı, beklenen vs gerçek, sürpriz, sahadaki sıra,
  rakip seviyesi, kademe, tie-break, güven). Small "?" links next to profile headings open it.
  The texts follow `ELO_MODEL.md` and `metrics.js`; update them when a definition changes.
- **Gelişim period in the address:** `#/player/{id}?p=6|12` (3 is the default), set with
  `history.replaceState` so the route doesn't re-run.
- **Skeleton** placeholders in `#oyExtra` while it loads.
- **Print / save as PDF:** sidebar, top bar, tabs and buttons hidden; cards don't split.
- **Accessibility:** visible keyboard focus everywhere, `prefers-reduced-motion` honoured, icon
  buttons labelled (⇄ compare, ☆ follow with `aria-pressed`, ⋯ menu).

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

**WTN.** The same `/ikort/{id}` call (worker and `serve.py`) parses "WTN Puanı" from the
İ-KORT profile → `wtn` (float, null when absent). Shown live under Klasman puanı in the score
card as İ-KORT gives it (40 → 1, lower is better). It is not stored or scraped; no history yet. Under the number a bar
runs from 40 (başlangıç, left) to 1 (en iyi, right) with the player's marker (`wtnPos`,
`.rk-bar` style).

**Klasman puanı mini chart.** Under the live klasman number, `klasmanSpark` draws the current
category's weekly points from `klasmanHistory`. The category is the type of the newest row,
e.g. `KLASMAN_12`; other age categories are not comparable. It covers the last 52 weeks as a
step line in `--score-ink`, and the live İ-KORT value is the newest point. The peak is marked
with a dot. The text under it is "şu an zirvede" or "zirve N · Ay YYYY" (first week the peak
was reached). The peak is now the best of the current category, not of all categories. No
extra query.

**Score card rings.** Top right of the profile Elo card, two 44 px rings (`scoreRings` /
`ringSvg` in index.html): "yaşıtları" = `adj_pct` in `--score-ink` (strength context, same colour
as the Elo) and "güven" = the confidence score in neutral grey with the level under it, the arc
dashed while the rating is provisional. They are stacked on desktop (230 px card) and side by
side on mobile. They replace the two text lines under the Elo. The full sentences are in the
focusable tooltips. The different colours are deliberate: percentile is strength, confidence
is reliability.

**Reyting güveni (Elo confidence index).** The ring above in the profile score card, and in the
Elo raporu header: "Reyting güveni 82/100 · Yüksek[ · geçici]" (`eloConfHtml` in index.html,
`KxM.eloConf` in metrics.js; model `ELO_CONFIDENCE.md`). The tooltip, focusable with
`tabindex=0`, holds the definition, the level sentence and, as a diagnostic, the production
"RD ±n". The visible ±RD next to the Elo was removed (one uncertainty number on the page). Not
in rankings and never used for sorting. The Oyuncum "güven" chips (`metrics.js conf`) and
Analiz confidence are separate concepts and unchanged.

**Profile header chips** (in order): age group tinted by gender ("12 Yaş" blue for Erkek, pink for
Kadın; gender in the tooltip and aria-label), birth year, activity (`Aktif` if the last match is ≤90 days old, `Ara verdi` at 180 days–2 years,
nothing otherwise; tooltip = last match date), experience, club (abbreviation from the core
`/club_brief/{id}`, full name in the tooltip, links to the club; `Ferdi` when there is none) and
city (pin icon, title case, smaller, no border).

**Elo raporu: Yaşıtları arasında** (`eloPeers`, below "En iyilerin yolu"). Two charts for the
players of the same (public) birth year and gender in the player's age group with ≥10 completed
matches in 12 months; the player is always shown. Without a birth year, or with fewer than 15
such players, the whole age group (≥10 matches) is used. Data `web_precomputed.peerMap`
(players active in 365 days with ≥5 matches) = serve.py `/api/peer_map`, which appends
`players.birth_year`:
- *Güç × ivme* quadrant: y = yaşıtlarına göre yüzdelik (`adj_pct`), x = 6-month Elo change,
  dot size = completed matches in 12 months, dashed lines = group medians, top-right shaded.
  Neutral labels: Zirvede istikrarlı / Zirvede ve yükselen / Gelişiyor / Hızla yükselen.
  Exact age is never plotted (it would reveal birth dates); age enters only through `adj_pct`.
- *Elo dağılımı*: 100-point bins of the same players' Elo, the player's bin in the accent colour.

**Deneyim (player experience).** A profile header chip with one bar step per level ("Yerleşen")
and a line under "n reytingli maç" in the Elo raporu header (`expChip` / `expLine` in index.html,
`KxM.experience` / `KxM.completedCount` in metrics.js, rules `PLAYER_EXPERIENCE.md`). It counts
completed matches only: the profile from `/player` `recentMatches` (`resultType`), the report
from its rated rows minus retirements, so both show the same level with no extra query. The
tooltip says it is observed match history in Kortex, not the player's whole tennis experience
or level, and separate from the Elo and the confidence line. Not in rankings, compare or
filters.

**Profile look (unslop pass, 2026-12-16).** Labels are sentence case (no uppercase tracked
labels; scoped with `.pf-cards`, `.oy-field`, `#oyExtra th`, `#matches-card th`). The meta under
the name stays as pills (owner choice). Accent colour is kept for
the Elo figure; the stat-card and "Son turnuva" counts use the text colour, signed changes stay
win/loss. Form band is 28 px with softened win/loss tones. Gelişim win-rate bars are green at
≥ %50, muted below. Elo values on the profile have no thousands separator (2065, not 2.065).
Klasman "zirve" is `max(history peak, live İ-KORT puan)`, since the live puan can be newer
than the weekly history. The dark Elo/Klasman card stays (desktop only).

**Stat cards:**
- Rank (age group + gender), with a gauge of the category's Elo spread (`/cat_stats`: min ·
  median · 10th-best · max).
- Win % career vs the last 12 months (played matches only).
- Total matches, split into played vs W.O./retired. W.O. and retirements never count toward
  W-L.
- Form · son 10 maç (`#pfForm`, filled by `Oy.formCard` once `/elo_report` loads): G–M of the
  last 10 rated matches and wins vs the Elo expectation (`KxM.form`). It replaced the "Son
  turnuva" card, which repeated the Son turnuva section.

**Matches and form band.** Matches are listed newest first, with same-day matches in playing
order (`ELO_MODEL.md`). The "Son form bandı" shows the latest 30 matches in chronological
order.

**Chart.** One Chart.js chart: Elo (`rating_after`, left axis) and klasman puanı (right axis),
with İkisi/Elo/Klasman toggles. Players with no list history get a "Klasman birikimi" step
line: the döküm rows ikort marks as counted (their sum = Genel Klasman Puanı, checked 25/25),
cumulated by date. It is not the real value of past weeks.

**Elo raporu.** The "Elo raporu" tab of the player screen (`#/player/{id}/elo`; `?elo=1` redirects). Details in `ELO_MODEL.md`.
Under "Reyting yolculuğu", **En iyilerin yolu** (`eloBench`, players aged 8–14 with a birth
year and gender): today's 20 best 14-year-olds of the player's gender (birth year = this year
− 14, ranked, by `adj_rating`) and their Elo after the last match of each calendar year, per
calendar age (year − birth year), as an SVG line chart over age: shaded band = their lowest to
highest, dashed line = their median, the player's own line and dots with values (this year: so
far). Drawn at the box's width so labels stay readable on phones. Ages up to max(own age, 12), and only ages
with 5+ of the 20. Data: dbcore `age_bench?g=&y=` (y from the client, so D1 runs no MAX()
scan), mirrored by serve.py `/api/age_bench`. Ratings are model Elo at the time, not aged.
The legend is a bullet list ending with the gap to the median this year and last year.

## Kulüp Gücü (`clubstrength.js`, `#/clubs/strength`)

- Kulüpler has two tabs: Kulüp dizini (`#/clubs`) and Kulüp gücü (`#/clubs/strength`).
- `/club_strength` returns the `club_strength` payload from the core DB; the browser filters
  (şehir, yaş/cinsiyet/deneyim grubu, kompakt kadro), sorts and pages it (30 per page).
  Group filters drop the rank, active and confidence sorts.
- 2–4 clubs can be compared at `#/clubs/strength/compare?ids=`.
- The club profile shows the same card above the roster when the club has a published
  aggregate, nothing otherwise.
- Kulüpler only: the home page, player profiles, Analiz and predictions never read it
  (`tests/test_club_strength_ui.py`).

## Compare — "Karşılaştırma analizi" (`cmpAnalysisHtml`)

The comparison shows both players’ Combined Elo win probabilities and
the calibrated core-only comparison above the expandable analysis. The
profile retains one Elo and its confidence, with no added comparison panel.
The same forecast feeds Analiz. History rows show the original unscaled
pre-match expectations.

Rule-based text with no AI tokens. Built from `/elo_report` of both players, `/matchup?p=a&opps=b`
and `/common`. Sections:
- **Data caveats:** unrated, idle >365 d, <10 matches, RD >85, different gender.
- **Bugün:** Combined win chance → başa baş <55% / hafif <65% / favori <80% / açık favori; birth-year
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

The probability breakdown compares calibrated Elo with the paired forecast.
The adjustment is computed independently for each eligible player. Common
opponents, head-to-head counts and club records remain descriptive.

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

## 2027 takvimi (`#/tournaments/2027`)

A second tab on Turnuvalar (`tourTabs`). It reads `work/web/calendar_2027.json`, the TTF draft
2027 calendar for 12, 14 and 16 yaş (week or date range, name, kind: kupa / hs / ts / lig /
gel / te / dev / kamp), transcribed from the federation's spreadsheets (not in the repo).
The age comes from `?age=`, else Benim oyuncum's 2027 age (≤12 → 12, ≤14 → 14, else 16).
Two views: Liste (by month, then week Monday–Sunday, kind tags) and Takvim (`?view=takvim`:
twelve month grids, event days marked with a dot per kind; under each grid the month's events
and holidays in date order, one row each: days | name + kind tag).
Kupa, Hafta sonu, Türkiye Şampiyonası and Gelişim turnuvası (`CAL_KLS`) are the TTF national
tournaments, red in the federation's draft PDF (club-hosted, on İ-KORT, klasman puanı): filled tags, squares and dots, and a filled day in Takvim. The rest (Gelişim Ligi,
Tennis Europe, Development, camps) are outlined. Filter `?f=klasman|diger`
(Tümü / Klasman / Klasman dışı); the legend lists the two groups separately. Clicking a kind (its tag or legend
entry) shows only that kind (`?k=`); clicking it again shows all.
Official holidays 2027 (`holidays` in the same JSON; religious ones per the Diyanet calendar)
show as struck-through, hatched days in Takvim and as a muted "Resmi tatil" line in Liste.

School exam weeks (`exams` in the same JSON, MEB okul geneli ortak yazılı 2026-2027: 4–15 Ocak,
29 Mart–9 Nisan, 7–18 Haziran) are marked, not blocked: a slate underline (`--c27-ex`) on
weekdays in the month grid, a "Sınav haftası" row under the month, "okulda sınav haftası"
under the week date in the list view, and a legend entry. Holidays win over the exam mark.

School breaks (`breaks` in the same JSON, MEB 2026-2027 çalışma takvimi: yarıyıl tatili 25 Ocak–5
Şubat, 2. dönem ara tatili 8–12 Mart) are marked in green: a bottom bar like the exam mark, on the days in the month grid (a break wins if both fall on a day),
widened to the weekends around them, which are free too. The month list gets an "Okul tatili"
row, and the list view says "okul tatilde" under weeks with school days off. A legend entry is
added. Summer and the 2027-28 November break are not marked yet: MEB has not published 2027-28.

## Tournament detail

Per event: `championId/Name` and `finalistId/Name` (`DATA_MODEL.md`). Each match carries
`winnerRating`/`loserRating`, each player's Elo going into that match day. `/player` returns
`lastFinals` for the last-tournament card.

## Look and feel

**Themes.** Light + dark × four palettes, one per Grand Slam surface: `ausopen` (cyan),
`clay`, `grass`, `hard`.
- Each palette is a `[data-palette=...]` CSS-var block plus a dark variant. Both attributes
  are set on `<html>` from localStorage before first paint.
- `PAL_ORDER` and `PAL_META` (slam name, host-city label, logo) live in the head script.
- Palettes are labelled by host city (Paris/Londra/New York/Melbourne).
- Desktop has a 4-swatch row; mobile has a tap-to-cycle button (`cyclePalette`).
- Logos are in `work/web/logos/*.svg` on a white chip.

**Polish rules.** Link previews come from the `<head>` meta tags (description, Open Graph,
`twitter:card`) and `work/web/og.png` (1200×630). Keep the global `:focus-visible` ring; no
inline `outline:none`. Nothing scrolls sideways at 360 px (grid tracks use `minmax(0,1fr)`).
Text is at least 11 px. Full-height layout uses `100svh` (with a `100vh` fallback). Shadows
are tinted with the palette, not black. `.btn` labels do not wrap.

**Tooltips.** One pattern app-wide. Write plain `title="…"` (or `data-tip`); a delegated
handler moves it to `data-tip` and shows the `.tt` bubble. Never add another tooltip style.
Chart.js uses `chartTip({...})`.
