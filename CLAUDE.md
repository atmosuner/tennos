# CLAUDE.md

Guidance for Claude Code (and humans) working in this repository. Details live in `docs/`;
this file holds the rules that must not be broken and where to look.

## What this is

Kortex / tennos: scrapes İ-KORT (ikort.com.tr) Turkish junior tennis (8–14 yaş), resolves
player clubs, computes a junior-specific Elo, and serves a static web app
(https://atmosuner.github.io/tennos/). It is backed by Cloudflare D1 plus a worker for
match-level data. **Python standard library only**; JS has no build step.

## Docs map

| Topic | File |
|---|---|
| Components, data flow, duplicated logic | `docs/ARCHITECTURE.md` |
| Scrapers, pipeline order, daily refresh, manual consolation matches, club resolution, birth-date scrape | `docs/PIPELINE.md` |
| Tables, match_id, sets_json, web/D1 DBs, schema contract | `docs/DATA_MODEL.md` |
| Elo, ranks, Analiz model, Elo raporu, every backtest decision | `docs/ELO_MODEL.md` |
| Combined Elo forecasts, validation and historical replay | `docs/ESTIMATED_ELO.md` |
| Elo confidence index (Reyting güveni): research, model, backtest | `docs/ELO_CONFIDENCE.md` |
| Confidence vs tournament opportunity / expected activity (negative result, watch list) | `docs/ELO_CONFIDENCE_ACTIVITY.md` |
| Player experience levels (Başlangıç … Çok deneyimli), completed-match count | `docs/PLAYER_EXPERIENCE.md` |
| Screens (rankings, profile, Oyuncum/Takip, Sözlük, compare, Analiz, tournament), theming, tooltips | `docs/UI.md` |
| Groq features, prompt/model governance | `docs/AI_ANALYSIS.md` |
| CI, Pages/worker/D1 deploy, **backups and restore**, monitoring, "when you change X" | `docs/DEPLOYMENT.md` |
| Birth-date privacy, secrets, worker exposure | `docs/SECURITY.md` |
| Test suite and gaps | `docs/TESTING.md` |

## Commands

```bash
python3 -m unittest discover -s tests -v          # tests (node needed for the JS mirror checks)
python3 work/refresh_current.py --no-ssl-verify   # local incremental refresh (CI runs daily 03:00 UTC)
python3 work/serve.py                             # local API + SPA on :8001
python3 work/check_outputs.py --counts outputs/tennos.db
python3 work/release_backup.py list               # dated data backups (restore: docs/DEPLOYMENT.md)
python3 work/backtest.py --grid KAPPA=1.2,1.4     # Elo constant backtest on a temp DB copy
python3 work/backtest_confidence.py               # Elo confidence index backtest (temp DB copy)
python3 work/identity_check.py --show 20          # identity anomaly report
python3 work/health_check.py live                 # site / worker / D1 freshness
npx wrangler deploy                               # worker (CI does it on push of worker/dbcore/wrangler.toml)
```

## Invariants (do not break)

1. **Never lose data.** `outputs/tennos.db` holds `klasman_puan`, which accumulates and can't
   be re-scraped for past weeks. Never delete or freshly replace `outputs/` or the release
   assets. The daily workflow backs up before overwriting and refuses shrunken outputs. Keep
   those guards (`check_outputs.py`, `release_backup.py`, the upload conditions). Take a local
   copy before risky manual work.
2. **Birth dates: formula only.** Only `build_ratings.py` and `scrape_birth_dates.py` read
   `outputs/birth_dates.json` (`backtest.py` / `backtest_confidence.py` pass it to build_ratings
   and print aggregate metrics only). Show birth *year* only. Never commit or upload the plain file;
   the release copy is encrypted (`docs/SECURITY.md`; one known back-calculation gap,
   accepted).
3. **Elo constants and algorithm are backtest-chosen owner decisions.** Don't change them
   because an alternative "looks better"; backtest (`work/backtest.py`: fit older, test last
   6 months) and record the result in `docs/ELO_MODEL.md`.
4. **Python ↔ JS mirrors stay identical**: `ELO_RPT`, `MU*`, same-day order, endpoints
   (serve.py `/api/*` ↔ dbcore.js/dbApi). `tests/test_mirrors.py` checks the constants and
   the order; `tests/test_matchup_e2e.py` runs matchup/h2h/common end to end on one DB.
5. **No leakage in predictions.** Analiz for a started tournament uses `asof` (histories cut
   before the tournament's first match, ratings aged to that day).
6. **Determinism.** `match_id` is a hash of stable fields (manual: `manual|…`). Ratings are
   processed by date → tournament → `day_order` → match_id. Rebuilds are idempotent.
7. **Identity.** Clubs are resolved per player, not per abbreviation (`docs/PIPELINE.md`).
   Scores are oriented by `p1_id`, never by `won`.
8. **Stdlib only** for Python, including tests.

The default is `build_ratings.COMBINED`. Keep the historical `expected`
column at the unscaled Elo probability. Matchup corrections use the frozen
`PAIRED_V1` parameters serialized in `rating_model`. Run `tests/test_combined.py`
for current, pre-tournament and historical parity. `backtest.py` retains
the legacy parameter grid. Use `backtest_estimated_history.py` for the
combined comparison.

## When you change …

| Change | Also |
|---|---|
| `work/web/dbcore.js` | tests; worker deploy (CI); bump `dbcore.js?v=` in index.html |
| `work/web/metrics.js`, `oyuncum.js` | `tests/test_metrics.py`; bump their `?v=` in index.html; `docs/UI.md` |
| `work/web/aiprompt.js` (profile AI prompt) | worker deploy (CI); bump `aiprompt.js?v=` in index.html |
| a worker AI endpoint | build the prompt in the worker; never forward client text (`tests/test_ops.py`) |
| a scraper parser | `tests/test_scrapers.py`; regenerate the golden file only if intended (`docs/TESTING.md`) |
| shape of a web DB (column/table/index) | bump `DB_SCHEMA_VER` in index.html |
| D1 tables/keys | expect a full D1 load (a whole free-plan day of writes) |
| an Elo / matchup constant | backtest, update mirrors + `docs/ELO_MODEL.md` |
| `work/elo_confidence.py` (confidence constants/levels) | `work/backtest_confidence.py`; mirror `ELO_CONF` in metrics.js (`tests/test_elo_confidence.py`); bump `metrics.js?v=`; `docs/ELO_CONFIDENCE.md` |
| `work/player_experience.py` (experience thresholds/labels) | mirror `EXPERIENCE` in metrics.js (`tests/test_player_experience.py`); bump `metrics.js?v=`; `docs/PLAYER_EXPERIENCE.md` |
| a route touching matches/klasman_puan/rating history | put it in dbcore.js + `DB_CORE_ROUTES`, mirror in serve.py |
| a new tournament with consolation only in PDF/XLS (build_db warns) | transcribe into `work/data/manual_matches.json` |
| home page stats / insights / facets | `build_web_db.compute_*` (precomputed for the browser) and serve.py `/api/stats`, `/api/home` (computed live) |
| a new static asset type | add its MIME type in `serve.py::send_file` |
| behaviour described in `docs/` | update that doc in the same commit |

## Working notes

- Corporate networks with SSL inspection need `--no-ssl-verify` on scrapers.
- Long local scrapes: run under `caffeinate -is`.
- The worker's `/db/*` edge cache is keyed by data version. After a worker-only change, old
  answers persist until the next data refresh.
