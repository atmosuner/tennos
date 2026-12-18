# Data model

## `outputs/tennos.db` (SQLite, built locally / in CI)

| Table | Written by | Rebuilt each run? | Key |
|---|---|---|---|
| tournaments, clubs, players, matches, match_players, sets, groups | `build_db.py` | yes (DROP + CREATE) | see below |
| rating_model | `build_ratings.py` | yes | single row with id 1 |
| player_ratings, player_rating_history | `build_ratings.py` | yes | player_id / rowid order |
| klasman_puan | `scrape_klasman_puan.py`, `scrape_klasman_profiles.py` | **no — accumulates** | (year, week, type, gender, detay_id) |

`build_ratings.py` also writes into tables it doesn't own: `players.kp` (latest klasman
puanı) and `matches.winner_rating/loser_rating`.

### matches

**Columns:** match_id, tournament_id, day_id, day_name, match_date (DD.MM.YYYY), court,
match_code (`M23`, `M5 G1 A`), start_time (often empty or "müteakip"), event ("12 Yaş Erkek"),
age_group, gender ('Erkek'/'Kadın'), stage (Eleme · Ana Tablo · Teselli · Haftasonu Grup ·
Final · ''), is_double, result_type (completed · retirement · walkover · …), winner_id,
loser_id, p1_id, p2_id, raw_text, sets_json, winner_rating, loser_rating.

**`match_id`:**
- Scraped matches: `md5(tournament|dayId|court|matchCode|rawText)[:16]`, so it is
  deterministic and rebuilds are idempotent.
- Manual matches: `md5(manual|tid|gender|stage|code)[:16]`.
- If ikort edits a match's raw text, its id changes. A rebuild from the JSON is still
  consistent, because the JSON is replaced on re-scrape.

**Player order and scores:**
- p1/p2 follow ikort's player order, not winner-first.
- `sets_json` = `[[p1_games,p2_games,p1_tb,p2_tb,isMatchTiebreak],...]` (`build_db.pack_sets`).
  Every score renderer reads it (`serve.match_sets`, `dbcore setsOf`); the web DBs and D1 ship
  **no `sets` table**.
- Orient a score by whether the viewer is `p1_id` (`build_score`). Passing `won` instead is
  the classic bug: it reverses scores for losers shown as p1.
- `build_set_score` gives the winner-perspective set count ("2-1").

**Weekend tournaments.** `Final` is the last day's group round (one per group G1..Gn), so
they have no champion.

**Champion / finalist.** Taken from the highest-numbered `Ana Tablo` match, only when that
number is 2^k−1 and the match has been played (`finalsOf` / `mu_finals`). Cups have no
`Final` stage.

### player_ratings

player_id, name, birth_year, age_group (current category), gender, club_id, club_name, rating,
peak_rating, matches, wins, losses, first/last_match_date, overall/gender/age_group_rank, rating_rd,
adj_rating (displayed Elo), adj_pct, adj_n, ag_wins, ag_losses, elo_conf (Elo confidence index
0–100 as of the build day, `ELO_CONFIDENCE.md`). Semantics: `ELO_MODEL.md`.

### player_rating_history

Each rated match contributes two rows in replay order. The columns are
`player_id, match_date, rating_before, rating_after, opponent_id, won, expected, game_share, completed, clipped, base_k`.
The last three fields indicate a completed result, whether the minimum step
bound applied, and K before tier, margin and retirement multipliers.
A retirement has `completed=0` and can update the rating and last active day.
The paired correction only reads completed results. `expected` remains the
unscaled pre-match Elo chance. D1 preserves row order within each player.

### rating_model

Row 1 contains a JSON payload with `ratingModelVersion`, `configHash`, `asOf`,
`config` and `forecast`. The hash identifies the rating parameters. The
forecast includes the frozen centers, weights, eligibility limits, cap and
both calibration scales. This table has no player data. The browser's
`web_precomputed.meta` carries the build version, model version and date.
The D1 `meta.version` data version is written last.

### players / clubs / tournaments

- **players:** player_id, name, birth_year, gender, club_id, club_name, city, profile_url,
  kp. There is **no birth date column** (see `SECURITY.md`).
- **clubs:** club_id, name, city, address, email, phone, web, contact, source, abbrev.
- **tournaments:** ikort fields (category, dates, city, surface, …), plus source_tab, week,
  year, match_count and player_count.

## Web DBs (`work/build_web_db.py`)

**Core: `tennos-web.db.gz`** (~2 MB gz).
- Tables: clubs, players, tournaments, player_ratings, rating_model, club_strength, `web_precomputed`.
- `club_strength` is one row (`id=1`, JSON `payload`) written by `build_ratings.py` from the
  same Combined Elo replay (`club_intelligence.persist`, inputs `outputs/players.json` and
  `outputs/club_abbrev_map.json`). It holds only club aggregates already suppressed in
  `club_intelligence.py`: a score needs 5 eligible players, a rank 10. No player rows.
  `build_web_db.py` refuses a payload whose `ratingModelVersion`/`asOf` differ from
  `rating_model`. It is not synced to D1.
- `web_precomputed` keys: stats, homeInsights, facets, fieldStrength, peerMap (Elo raporu quadrant: per `age_group|gender`, `[player_id, adj_pct, 6-month Elo change, completed matches in 12 months, Elo]` for players active in 365 days with ≥5 completed matches and a percentile; no birth dates), meta (`meta.version` =
  data version).
- `stats` (home cards, rebuilt every refresh): `players` (all), `ratedPlayers` (card
  "Reytingli Oyuncu"), `activeRatedPlayers` (rated, a match in the last 6 months), `scored`
  (completed + retirement, card "Skorlu Maç"), `completed`, `clubs`, `tournaments`, `matches`.
- Loaded eagerly by `bootDB`.

**Detail: `tennos-web-detail.db.gz`** (~34 MB gz).
- Tables: matches, klasman_puan, player_rating_history, plus a self-contained copy of the core
  tables (sql.js can't ATTACH a second DB from bytes).
- Only the fallback when the worker/D1 fails (`window.ensureDetail()`).
- Slimmed by `slim_detail`: klasman_puan keeps player_id/year/week/type/puan; matches loses
  day_id and the match_id PK index (rowid order kept).

**Indexes.** Non-PK indexes are stripped before gzip and rebuilt in the browser
(`CORE_INDEX_SQL` / `DETAIL_INDEX_SQL` in index.html).

## Cloudflare D1 (`tennos`)

`work/sync_d1.py build` makes the snapshot.
- Tables: clubs, tournaments, players, player_ratings, matches (without raw_text),
  klasman_puan (without id), player_rating_history, rating_model, meta.
- It reads matches and klasman_puan from `outputs/tennos.db` (`--full-src`), so D1 keeps the
  full columns and stable diff keys.
- Diff keys: per-table PK; klasman_puan by (year, week, type, gender, detay_id);
  player_rating_history is replaced per player.

## Contract rules

- **Schema changes to the browser DBs:** a new column, table or index in either web DB →
  bump `DB_SCHEMA_VER` in index.html. Otherwise returning visitors run new SQL on a cached old
  DB and get `no such column`.
- **Schema changes to D1:** the diff keys change, which triggers a full load (millions of
  rows, a whole free-plan day). Plan it. Exception: a column *appended* to a table is added
  by `sync_d1.py diff` with `ALTER TABLE … ADD COLUMN`; only rows with a non-NULL value are
  updated (e.g. `player_ratings.elo_conf`, ~25k rows).
- **Shared code:** a new route that touches matches, klasman_puan or player_rating_history
  belongs in `dbcore.js` + `DB_CORE_ROUTES`. Anything else throws "no such table" on the core
  DB.
