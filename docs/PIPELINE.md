# Data pipeline

`outputs/` is the single source of truth (git-ignored). It lives in the `outputs-data` GitHub
release as `outputs.tar.gz`, with dated copies in `outputs-backup` (see `DEPLOYMENT.md`).
The web DBs and D1 are derived from `outputs/`. `outputs/tennos.db` is mostly derived, except
for `klasman_puan` (see below).

## Full pipeline (each step idempotent / resumable)

```bash
python3 work/extract_tournaments.py          # pasted HTML dump -> outputs/tournaments.json
python3 work/backfill_tournaments.py         # optional: older years via ?selectYears= -> tournament lists
python3 work/scrape_tournament_details.py    # -> outputs/tournament_details/{id}.json
python3 work/scrape_clubs.py                 # -> outputs/clubs.json + club_abbrev_map.json
python3 work/resolve_clubs.py                # "(ABBREV)" -> club per player -> player_club_overrides.json
python3 work/scrape_players.py               # player directory by birth year -> outputs/players.json
python3 work/scrape_klasman_puan.py          # İ-KORT klasman puanı history -> klasman_puan table
python3 work/scrape_klasman_profiles.py      # klasman puanı of players missing from the lists
python3 work/build_db.py                     # all JSON + work/data/manual_matches.json -> outputs/tennos.db
python3 work/scrape_birth_dates.py           # full birth dates -> outputs/birth_dates.json (formula only)
python3 work/build_ratings.py                # Elo -> player_ratings, player_rating_history, match ratings
python3 work/build_web_db.py                 # -> work/web/tennos-web(-detail).db
gzip -9 -f work/web/tennos-web.db work/web/tennos-web-detail.db
python3 work/serve.py                        # local JSON API + static SPA at http://localhost:8001
```

As of Dec 2026: 2,440 tournaments, ~333k matches, ~37.6k players (`tests` don't pin these).

- **Player directory window.** `scrape_players.py` only covers birth years ~2008–2018. For
  older players, `backfill_legacy_player_profiles.py` (`--dry-run / --workers N / --limit N`)
  fills `birth_year`/`gender` from profile pages. It only touches rows where `gender IS NULL`.
- **After new tournaments are scraped,** re-run `resolve_clubs.py` (incremental: it fetches only
  newly-unresolved players), then `build_db.py` + `build_ratings.py`.
- **`build_db.py`** drops and recreates *its* tables on every run (tournaments, clubs, players,
  matches, match_players, sets, groups), so a rebuild is idempotent.
- **`build_ratings.py`** recreates `player_ratings`, `player_rating_history` and
  `rating_model`. The default is [Combined Elo](ELO_MODEL.md). The build date
  anchors the projection, eligibility and current rank. The daily job uses
  frozen coefficients and never fits a model.
- **`klasman_puan` is *not* rebuilt.** It is created with `CREATE TABLE IF NOT EXISTS` and
  accumulates week by week inside `outputs/tennos.db`. The `KLASMAN_GENEL` rows (profile pages,
  latest week only) cannot be re-scraped for past weeks. **So `tennos.db` holds data that exists
  nowhere else. Never delete it or replace it with a fresh build.** It is protected by the
  dated backups and the outputs check (`DEPLOYMENT.md`).

## Daily refresh (`work/refresh_current.py`, CI 03:00 UTC)

```bash
python3 work/refresh_current.py --no-ssl-verify   # local; CI runs it without flags
```

**Flags:** `--dry-run` (print plan, no writes), `--no-rebuild` (scrape only), `--no-gzip`,
`--no-ssl-verify` (needed behind corporate SSL inspection; the directory step does not take it),
`--no-directory` (skip the directory step; CI runs it as its own budgeted step).

**Source union.** Two sets are scraped:
1. ikort's "güncel" tab right now (new + ongoing).
2. `tennos.db` tournaments with `source_tab='guncel'`. These were current before and may have
   moved to geçmiş on ikort since.

**Filters.** 8–14 yaş only (checks `turnuvaAdi`). Doubles, takım and 15+ yaş are dropped.

**Steps.** Re-scrape tournaments, then:
- directory: `refresh_directory.py` stages and validates `clubs.json`, `players.json` and
  `club_abbrev_map.json`, then installs them (below). Locally inside `refresh_current.py`,
  in CI as the step before it. A failure keeps the previous three files.
- `resolve_clubs` for newly tagged players (incremental, non-fatal; updates
  `player_club_overrides.json` and adds discovered clubs to `clubs.json`)
- `build_db` (keeps the club of already-stored match rows when the directory changes)
- `scrape_birth_dates --limit 200` (only if the decrypted file exists)
- missing *completed* weeks of klasman puanı (public page, no login; the current week isn't
  published yet) and `scrape_klasman_profiles`
- `build_ratings`
- `build_web_db`
- gzip

A valid tournament list with no current events or no eligible events skips only the
detail scrape; the directory, club lookup, `build_db`, klasman, ratings, web build and gzip
steps still run.
An empty parse fails. The web build keeps indexes through the expensive
joins and strips them before shipping. A refresh updates projection and
confidence even when the last recorded match date stays the same.

The workflow around it (backup, check, D1, commit, Pages, upload) is in `DEPLOYMENT.md`.

### Directory step (`work/refresh_directory.py`)

- Every day: the public club list (merged by club id, nonempty fields win, old clubs kept),
  the youngest birth-year cohort plus one rotating older year, and up to 60 new or oldest
  "(ABBREV)" tags. Sunday: all nine birth years (current year −15 … −7) and every tag.
  Budget 540 s, Sunday 2,220 s (CI also caps it against the 60-minute job).
- Nothing is installed unless it validates: no looped or short pages, a cohort keeps ≥95% of
  its size and ≥90% id overlap, the club list ≥90% of the public subset, no lost keys or
  changed birth years, ≥90% of linked players and ≥80% of unique tags. Players missing from
  the public list stay, marked `directoryMissing`. Years outside the sweep are kept.
- A fetch failure or timeout keeps all three previous files and warns. In CI a failed
  install blocks the archive upload.
- It reads public lists only: no player profiles, no overrides (`resolve_clubs` does those).

## Matches only in files (consolation draws)

**The problem.** MTB and Türkiye Şampiyonası consolation (feed-in) draws are not in ikort's
match program. The organisers attach them as PDF/XLS fixtures to the day schedule
(`/public/tournamentmatch/*.pdf`; the day description says "CONSOLATION … DOSYALARDAN").
Cups (Yaz/Kış/…) list theirs as stage `Teselli`.

**How they get in.** File-only results are transcribed by hand into
**`work/data/manual_matches.json`**. It lives in the repo, not in outputs/, with one match per
line: tournament, date, ids, winner-first score (`7-6(5)` = loser's tiebreak points, `[10-8]` =
match tiebreak), and result completed/retired/walkover. A null score means only the winner is
known.

**Merge rules (`build_db.insert_manual_matches`).**
- Stage `Teselli`, winner = p1.
- Deterministic `match_id` = `md5(manual|tid|gender|stage|code)[:16]`.
- A row is skipped if ikort's program already has the same pair on that day.

**Warning for new cases.** The scraper stores each day's file links (`files`). `build_db` warns
(log + GitHub step summary "Teselli sonuçları sadece dosyada olabilir") about tournaments that
have files and a consolation hint but no Teselli match and no manual rows. Transcribe those.

**Status (Dec 2026).** 292 matches from 10 tournaments (Dec 2024 onwards). The 2016–2024
consolations were played but published nowhere. Backtest: prediction neutral (log-loss diff
within 1 SE at full or half weight), so the matches are kept at full weight like cup Teselli.
They move the players involved by up to ±180.

## Club resolution (the hard part)

**Why it is per player.** Match names carry a free-text abbreviation, e.g. `ELA ANDIÇ (GTA)`.
The same abbreviation can mean different clubs (`ATA` → 2 clubs, `KSK` → Karşıyaka *and*
Kayseri), so resolution is per player, not per abbreviation.

**Order** (`resolve_clubs.py` + `build_db.py::resolve_club`):
1. `FERDI` → unaffiliated; club stays null.
2. Abbreviation in the `club_abbrev_map.json` unique set → trusted club id (no fetch).
3. playerId in `player_club_overrides.json` → the club from the player's own profile page
   (`kulup-detay` link). This is the definitive per-player source.

**Club list.** The public `/kulupler` list (286) is incomplete; real club ids go up to ~927.
`clubs.json` (539) merges all sources, each tagged with `source`. `clubs.abbrev`
(`build_db.populate_club_abbrev`) = the trusted unique abbreviation, else the most common
non-FERDI abbreviation seen in that club's matches.

**Backfilled players.** Players missing from the directory are added from match data
(`backfill_missing_players`). Their `gender` = the majority of the singles events they played.

## Identity report (`work/identity_check.py`)

Counts anomalies in `tennos.db`; changes nothing. The daily refresh runs it after the upload
(report only) and puts the table in the step summary. Locally:
`python3 work/identity_check.py --show 20`.

| Check | Meaning | 15 Dec 2026 |
|---|---|---|
| `self_match` | winner = loser | 0 |
| `missing_side` | completed/retired singles with one side unknown (W.O. "M Galibi" excluded) | 0 |
| `p1_not_a_side` | `p1_id` is neither side (score orientation would break) | 0 |
| `unknown_player` | a match side missing from `players` | 0 |
| `too_old` | played an age group younger than match year − birth year | 1 |
| `two_genders` | one player in both boys' and girls' events | 6 |
| `same_name_birth` | two ids, same folded name and birth year, never in the same tournament | 45 pairs |

`same_name_birth` candidates are possible duplicate identities: one child under two ids, with
the rating split in two. Some look like that (same club, consecutive periods), others are
namesakes. İ-KORT ids are not merged automatically; that is an owner decision per pair.
Limits (`THRESHOLDS`) are the first-run counts plus a little room, so only new problems
show as `OVER`.

## Klasman puanı

**Source.** `scrape_klasman_puan.py` → `klasman_puan`, keyed by `player_id, year, week, type`.
İ-KORT's lists only hold the two birth years of each category, so younger kids playing up are
missing from them. `scrape_klasman_profiles.py` reads their "Genel Klasman Puanı/Sırası" from
profile pages into `type='KLASMAN_GENEL'` rows for the latest list week. It covers players with
a 12/14 yaş match in the last 365 days and no list row: ~800 fetches, once per published week.

## Birth dates

**Where they come from.** Profiles show only the birth *year*. Each tournament group's
participant list (POST `/home-filter-tournumant-participant-list`, CSRF token from
`turnuva-detay/{id}`) shows the full DD-MM-YYYY.

**Scraper.** `scrape_birth_dates.py` collects them greedily: newest tournaments first, and only
groups with an undated rated player. It resumes via `outputs/birth_dates_groups.json` (ids
only). A full scrape takes about 2 h.

**Privacy rules:** `SECURITY.md`.

## Tournament JSON shape

- `tournament` (fields, rawFields, notes), `groups`.
- `matchSchedule[]`: dayId, date, description, courts, `files`, `matches[]` (players with
  scores/sets, `result.winner/loser` by id).
- Field names are Turkish camelCase. `FIELD_KEYS` in `scrape_tournament_details.py` maps Turkish
  labels to normalized keys.
- `players.json`: playerId, name, birthYear, gender, clubId (name-matched), city.
