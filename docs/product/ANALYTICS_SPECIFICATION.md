# Tennos — Analytics Specification

Status: PROPOSED, 15 Dec 2026. Metric IDs `A-xx` are referenced from
[PRODUCT_FEATURE_CATALOG.md](PRODUCT_FEATURE_CATALOG.md).

**Hard rule.** These metrics *read* the existing model outputs. None of them changes the Elo
or matchup model (`docs/ELO_MODEL.md`, `CLAUDE.md` invariant 3). A metric that needs a model
change requires a backtest (`work/backtest.py`) and a separate technical decision.

**Where calculations live (principle):**

| Kind | Location | Why |
|---|---|---|
| Per-player, needs match history | `work/web/dbcore.js` (new route or an extension of `player`) + mirror in `work/serve.py`, tested in `tests/test_matchup_e2e.py` style | `CLAUDE.md` invariant 4 and the `DB_CORE_ROUTES` rule (`docs/DATA_MODEL.md`) |
| Population-level (percentiles, field strength, peers) | `work/build_web_db.py` precompute (`web_precomputed`) or core-DB SQL in the browser | Core DB is in the browser; no D1 cost |
| Device-local (follow list, snapshots, digest) | `index.html` + `localStorage` | No accounts (`PRODUCT_VISION.md` principle 5) |

Any change to a web DB's shape bumps `DB_SCHEMA_VER`; any D1 table change implies a full load
(`docs/DATA_MODEL.md` contract rules).

## A-00 Sample-size and confidence rules (applies to every metric)

| Label | Rule | Existing precedent (VERIFIED) |
|---|---|---|
| **Yetersiz veri** (insufficient) | n < 5 matches in the window, or the player is unrated | compare data caveats (`cmpAnalysisHtml`: < 10 matches flagged) |
| **Düşük güven** (low) | 5 ≤ n < 10, or `rating_rd` > 85, or idle > 180 days | Analiz `confidence`: n < 10 → düşük; idle > 180 d (`dbcore.js matchupModel`); compare flags RD > 85 |
| **Orta güven** (medium) | 10 ≤ n < 30 | `MU.PROV` = 30 (`dbcore.js`) |
| **Yüksek güven** (high) | n ≥ 30 and RD ≤ 85 and active | same |

- Percentiles keep their existing minimum: the pool must have ≥ 15 players
  (`ADJ_MIN_N = 15`, `build_ratings.py`); otherwise `adj_pct` is null and nothing is shown.
- Rates (win %) are shown as "w–l (n)". A percentage is shown only if n ≥ 10.
- Every statistical finding states its window and n. Interpretations are worded as
  possibilities ("olabilir"), never as facts.

## Metric definitions

### A-01 Elo change over a window
- **Business meaning.** "How much did measured competitive level change in the last 3/6/12
  months?"
- **Formula.** `rating_after(last match ≤ today) − rating_after(last match before the window
  start)`. Age drift is included, as in the Elo raporu waterfall.
- **Data / source.** `player_rating_history` (rowid order), dbcore `player` route (VERIFIED
  fields).
- **Calculation location.** Browser from the existing `player` payload; no new route.
- **Sample size.** n = matches inside the window; A-00 labels.
- **Limitations.** Elo rises with age even without better results (drift ~120/year,
  `docs/ELO_MODEL.md`), so families must see A-02 next to it.
- **Example.** "Son 6 ay: +142 Elo (18 maç, orta güven)."
- **Validation.** It must equal the compare Gidişat 3/12-month values for the same player
  (`cmpAnalysisHtml`).

### A-02 Age-fair percentile and its change
- **Business meaning.** "Better than X% of same-gender players born within ±6 months."
- **Formula.** Existing `player_ratings.adj_pct` (pool: active 365 d, ±0.5 year, n ≥ 15).
  *Change* needs history: **NEEDS INVESTIGATION**. Only the current value is stored.
  Option A (PROPOSED): store a weekly `adj_pct` snapshot in `build_web_db` precompute, a new
  table (bump `DB_SCHEMA_VER`). Option B: compute it in the browser from F-103 local snapshots
  (only from the first visit on).
- **Data / source.** `player_ratings.adj_pct`, `adj_n`.
- **Limitations.** The pool changes as players become inactive; a small Δ is noise.
  Show Δ only if |Δ| ≥ 5 points.
- **Example.** "Yaşıtlarının %93'ünden iyi (havuz 412 oyuncu)."
- **Validation.** It must equal the profile and compare values.

### A-03 Expected vs actual wins
- **Business meaning.** "Did the player win more or fewer matches than their level predicted?"
- **Formula.** `Σ won − Σ expected` over played matches in the window (`expected` = plain Elo
  probability stored per match).
- **Data / source.** `player_rating_history.won`, `.expected`.
- **Location.** Browser from the `player` payload (needs `expected` in `ratingHistory`:
  **NEEDS INVESTIGATION**). The route currently selects `match_date, rating_before,
  rating_after` only (VERIFIED `dbcore.js player`), so a route field addition is needed.
  That is a dbcore change: mirror it in serve.py and add a test.
- **Sample size.** A-00; show only with n ≥ 5.
- **Limitations.** A positive value is partly expected for fast-growing children (rating lags
  growth).
- **Example.** "Son 12 ay: beklenen 14,2 galibiyet, gerçek 17 (+2,8)."
- **Validation.** It must equal compare G-M "beklenen" for the same window.

### A-04 Results by opponent level
- **Business meaning.** "How does the player do against stronger, equal and weaker opponents?"
- **Formula.** Reuse the existing Elo raporu bands (VERIFIED `index.html` `drawEloReport`
  area: "Güçlü rakipler" = opponent ≥ 80 above, "Denk" = within ±80, "Zayıf" = ≥ 80 below,
  using ratings going in). It shows W, expected and Elo Δ per band. Compare uses different,
  *absolute* bands (1800/2000/2200, `cmpStats`). PROPOSED: families get the relative ±80
  bands; compare keeps the absolute ones. Both are labelled so they are not confused.
- **Data / source.** `elo_report` route (existing) or history.
- **Location.** Already computed in the browser from `elo_report` rows; the dashboard reuses
  that function rather than re-deriving it.
- **Sample size.** Per band: hide the rate if n < 5.
- **Limitations.** Uses ratings at the time, not today's.
- **Example.** "Kendinden güçlülere: 3–9 (12) · Denk: 11–6 (17) · Zayıflara: 14–1 (15)."
- **Validation.** It must equal the Elo raporu band table for the same period.

### A-05 Close and decisive matches
- **Business meaning.** "How does the player do in tight matches, and how often do they win or
  lose clearly?"
- **Formula** (as already computed in `aiprompt.js`):
  - **Close:** went to a 3rd set or match tie-break, or any set decided by ≤ 1 game.
  - **Dominant win:** straight sets, every set by ≥ 3 games.
  - **Dominant loss:** the same, mirrored.
- **Data / source.** `sets_json` oriented by `p1_id` (`docs/DATA_MODEL.md`: never orient by
  `won`).
- **Location.** One shared JS function (extract it from `aiprompt.js` so both use it), plus a
  serve.py mirror if exposed via `/api`.
- **Sample size.** Decider record shown only if deciders ≥ 5.
- **Limitations.** Junior formats differ (short sets, match tie-breaks); "close" is a
  scoreline property, not "mental strength". Never interpret it as such (`aiprompt.js` already
  instructs this).
- **Validation.** Counts must equal the AI prompt's counts for the same player.

### A-06 Opponent quality trend
- **Business meaning.** "Is the player meeting stronger fields over time?"
- **Formula.** Mean `oppR` per quarter (played matches).
- **Sample size.** Quarters with n < 5 shown hollow or omitted.
- **Limitations.** It depends on the tournaments entered (a family choice), not only on level.

### A-07 Upset (for digests and milestones)
- **Definition.** Reuse the existing tournament-page rule (VERIFIED `index.html` `isUpset`):
  a completed match where the loser's Elo going in was ≥ 50 above the winner's
  (`winnerRating`/`loserRating`). For the player: an upset win = they were the lower-rated
  winner; an upset loss = they were the higher-rated loser.
- **Rationale.** One definition across the tournament page, digest and milestones. Changing
  the threshold is a product decision recorded in the decision log.
- **Validation.** It must agree with the tournament page badge for the same match.

### A-08 Milestones
- **Definitions (deterministic, from history and matches):**
  - career-high Elo (new `peak_rating`);
  - first win vs an opponent ≥ +150 at the time;
  - first main-draw (Ana Tablo) win;
  - first final / title (`finalsOf`);
  - 25 / 50 / 100 played matches;
  - first match in a higher age group (play-up).
- **Limitations.** Weekend events have no champion (`docs/DATA_MODEL.md`).

### A-09 Peer set ("around my level")
- **Definition.** Same gender, birth year ±1, rated, last match ≤ 365 d, `adj_rating` within
  ±75 of the player's.
- **Location.** Core DB in the browser (`player_ratings`).
- **Ranking.** By |Elo difference|, then by recency.
- **Limitations.** Uses year of birth only (privacy rule). ±75 Elo ≈ 40–60% win range (SCALE
  190).

### A-10 Similar trajectory (Could, method NEEDS INVESTIGATION)
- **Idea.** Players of the same gender and birth year whose Elo 12 months ago was within ±60
  of the player's Elo today minus their 12-month change. Show where they are now.
- **Limitations.** Survivorship (dropouts disappear), small pools. Must be labelled
  "illustrative, not a forecast".

### A-11 Klasman position (official)
- **Definition.** The latest `klasman_puan` row per player (`players.kp` = latest puan,
  VERIFIED). Rank within the list week: **NEEDS INVESTIGATION**. The table stores puan; a rank
  needs the same week's list for the same type/gender.
- **Coverage.** `KLASMAN_12`, `KLASMAN_14` only (VERIFIED). Show "no official list for this
  age" for 8–10 yaş.

## Validation approach (all metrics)

1. **Parity tests.** Each new dbcore field gets a serve.py mirror and a parity test using
   `tests/_util.py::dbcore_call` (VERIFIED bridge).
2. **Cross-screen equality.** The dashboard numbers equal the profile/compare numbers for the
   same data version (A-01, A-02, A-03, A-05).
3. **Golden players.** The owner picks 3 players with a known history. Their dashboard values
   are checked manually per release.
4. **No silent thresholds.** Each threshold above lives in one constant (JS + Python mirror)
   and is listed in `docs/ELO_MODEL.md` or `docs/UI.md` when implemented.
