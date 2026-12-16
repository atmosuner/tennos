# Architecture

```
ikort.com.tr ──scrapers (work/scrape_*.py, stdlib urllib)──▶ outputs/*.json, outputs/tournament_details/
                                   work/data/manual_matches.json ─┐
outputs/ ──build_db.py──▶ outputs/tennos.db ◀── scrape_klasman_*.py (klasman_puan, accumulates)
                              │
                       build_ratings.py (+ outputs/birth_dates.json, formula only)
                              │
          ┌───────────────────┼─────────────────────────────┐
   build_web_db.py      sync_d1.py build/diff          serve.py (local JSON API, /api/*)
          │                   │
 work/web/tennos-web.db.gz   Cloudflare D1 "tennos"
 work/web/tennos-web-detail.db.gz        │
          │               worker kortex-groq: /db/* (runs dbcore.js on D1, edge cache)
          │                               /ikort/* (CORS proxy) · /ai/compare, /ai/profile (Groq)
          ▼                   ▼
   GitHub Pages SPA (index.html + dbcore.js + aiprompt.js + metrics.js + oyuncum.js + sql.js from CDN)
```

## Components

| Component | Responsibility |
|---|---|
| `work/scrape_*.py`, `extract_tournaments.py`, `backfill_*.py` | Fetch ikort pages into JSON in `outputs/` (resumable, idempotent) |
| `work/resolve_clubs.py` | Per-player club resolution |
| `work/build_db.py` | JSON + manual matches → `tennos.db` (its own tables rebuilt each run) |
| `work/build_ratings.py` | Elo, ranks, history, per-match ratings |
| `work/build_web_db.py` | Core and detail browser DBs, precomputed home/facet/field-strength data |
| `work/sync_d1.py` | D1 snapshot, row diff, full load |
| `work/refresh_current.py` | Daily incremental scrape + rebuild |
| `work/check_outputs.py`, `work/release_backup.py` | Data-loss guards (`DEPLOYMENT.md`) |
| `work/web/dbcore.js` | All match-level routes, shared by the browser fallback and the worker |
| `work/web/index.html` | SPA: UI, `dbApi` dispatcher, sql.js boot, non-match routes |
| `work/web/metrics.js` | `KxM`: pure number helpers for Oyuncum/Takip (windows, bands, tie-breaks, confidence, Takip move code) |
| `work/web/oyuncum.js` | `Oy`: follow list (device-only `localStorage`), Takip, profile extras (Son turnuva, Gelişim), Sözlük |
| `work/cloudflare-worker.js` | D1 routes, ikort proxy, Groq proxy, rate limits |
| `work/serve.py` | Local mirror of every endpoint for testing; not used by the site |
| `tests/` | Mirror and invariant tests (`TESTING.md`) |

## Duplicated logic (keep in sync; partly tested)

| Logic | Python | JS |
|---|---|---|
| Elo report factors | `build_ratings` constants, `serve.ELO_RPT` | `dbcore ELO_RPT` |
| Matchup model | `serve.matchup_model`, `MU_*` | `dbcore matchupModel`, `MU`, `MU_AGE` |
| Same-day order | `build_ratings.day_order`, `serve.chrono_key` | `dbcore dayOrder/chrono` |
| Endpoints | `serve.py` `/api/*` | `dbcore.js` + `dbApi` in index.html |

## Constraints

- **Python standard library only** for every script. JS has no build step. sql.js and
  Chart.js load from a CDN.
- **Cloudflare free plan** limits: see `DEPLOYMENT.md`.
- **Public repo and releases:** see `SECURITY.md`.
