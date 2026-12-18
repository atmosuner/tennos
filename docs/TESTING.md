# Testing

```bash
python3 -m unittest discover -s tests -v     # stdlib only; JS checks need node (skipped without it)
```

Runs in CI on every push and PR (`.github/workflows/tests.yml`), and before every worker deploy
(`deploy-worker.yml`).

## What is covered

| File | Checks |
|---|---|
| `tests/test_combined.py` | Frozen core hash, singles selection, report K and clipping, calibrated forecast against replay, reversal, historical isolation and Python/JS parity |
| `tests/test_estimated_elo.py`, `tests/test_backtest_estimated_elo.py`, `tests/test_estimated_history.py` | Adjustment limits, chronology, eligibility, split boundaries, annual calibration and aggregate-only output |
| `tests/test_mirrors.py` | `ELO_RPT`, `MU`, `MU_AGE`, `DAY_STAGE` in `dbcore.js` and `serve.py` equal the `build_ratings.py` constants; the same-day match order is identical in build_ratings, serve.py and dbcore (300 random rows, run through dbcore's `player` route on a fake DB) |
| `tests/test_matchup_e2e.py` | `age_bench` (Elo raporu "En iyilerin yolu"): serve.py and dbcore equal on a synthetic DB. Analiz end to end: `serve.py /api/matchup` and dbcore `matchup` return the same numbers (probabilities, corrections, summaries, common list) on a synthetic DB, with `asof` and tournament cut; same for `/api/h2h` and `/api/common` vs dbcore `h2h` / `common` |
| `tests/test_scrapers.py` | `scrape_tournament_details.parse_match_schedule` on a saved, anonymized ikort day (`tests/fixtures/`): golden output, 62 matches, retirement, tie-breaks, match tie-break last, start times, events; `build_db` ids unique, `pack_sets` |
| `tests/test_ops.py` | no worker endpoint forwards client prompt text; the site sends only the player id to `/ai/profile`; the profile prompt builds from the dbcore `player` route and is deterministic; `health_check` age helpers; `identity_check` finds injected problems and is clean on clean data; `backtest` overrides recompute derived constants and restore |
| `tests/test_metrics.py` | `metrics.js` (Oyuncum / Takip numbers): Turkish number format, confidence levels, closeness, tie-breaks, window bands and upsets, form and since-last-visit; the Takip move code (`K2` round trip, share link, old `KX1`, bad input); `oyuncum.js` parses and is wired into index.html |
| `tests/test_elo_confidence.py` | Elo confidence index: score bounds, monotonicity, log scale, levels/provisional/reasons; shadow RD shrink/growth/floor and the same Glicko-1 recursion as the production RD; build_ratings writes `elo_conf` on a tiny DB, a walkover/bye changes nothing and reruns are identical; `metrics.js eloConf` equals the Python rules on 400+ inputs; `sync_d1 diff` adds an appended column without a full reload |
| `tests/test_player_experience.py` | Player experience: level boundaries 0/4/5/9/10/19/20/29/30/49/50, missing/invalid counts, only `completed` counts (walkover/bye/retirement/placeholder/scheduled/unknown excluded), no inactivity decay, the 11 research bands; `metrics.js EXPERIENCE` constants and outputs equal the Python module; profile/Elo raporu wiring and tooltip wording |
| `tests/test_data_rules.py` | `manual_matches.json` rows are valid, with unique ids and the winner taking more sets; `parse_score`; the manual merge skips pairs ikort already has and is deterministic; `check_outputs.py` passes growth and fails shrink/missing; only the formula scripts read `birth_dates.json`, the plain file is excluded and git-ignored |

**How the JS runs on a real SQLite DB.** `tests/_util.py::dbcore_call` starts node with
dbcore.js and answers each SQL query it sends over a pipe from Python's sqlite3. So any
dbcore route can be compared with its serve.py twin on the same file (`make_db` builds a
small synthetic one: not real data). Node has no built-in sqlite in v20.

**Scraper fixture.** Regenerate the golden file only for an intended parser change:

```bash
python3 -c "import json,sys; sys.path[:0]=['work','tests']; import test_scrapers as t; \
json.dump(t.parsed(), open('tests/fixtures/ikort_match_schedule.expected.json','w',encoding='utf-8'), \
ensure_ascii=False, indent=1, sort_keys=True)"
```

then review the diff. A new fixture must be anonymized (names → `OYUNCU n`, ids → 900000+n)
and carry no contact data.

## Not covered (known gaps)

- **Historical scope.** The [combined backtests](ESTIMATED_ELO.md) score
  ordered matches. Historical tournament forecasts use the pre-event cutoff
  and the public birth-year approximation. Track these separately in future tests.
- **Other scraper pages.** Only the day schedule has a fixture; detail, participants,
  klasman and player directory parsers have none. ikort format changes there surface as
  empty scrapes (`check_outputs.py` shrink guard, `health_check.py data` freshness).
- **Other dbcore routes** (`player`, `tournament`, club routes) are not
  compared with serve.py yet; the bridge makes it a short test each.
- **UI / E2E.** No browser tests (they would need a third-party tool such as Playwright).

## Adding tests

- Use stdlib `unittest`. The project has no third-party dependencies; keep it that way.
- Add a mirror test whenever logic is duplicated between Python and JS.
