# Deployment, data safety and rollback

## Moving parts

| Part | Where | Deployed by |
|---|---|---|
| Static site (`work/web/`) | GitHub Pages, https://atmosuner.github.io/tennos/ | `deploy-pages.yml` on every push to main (+ triggered by the daily refresh) |
| Web DBs (`work/web/*.db.gz`) | committed to main | daily refresh commits them |
| Worker `kortex-groq` (`work/cloudflare-worker.js` + bundled `work/web/dbcore.js`, `work/web/aiprompt.js`) | Cloudflare, account bahadiruner82 | `deploy-worker.yml` on push touching those files, or `npx wrangler deploy` |
| D1 `tennos` | Cloudflare | daily refresh (`sync_d1.py diff` → `wrangler d1 execute`) |
| `outputs.tar.gz`, `birth_dates.json.enc`, `d1-synced.db.gz` | release `outputs-data` | daily refresh |
| dated backups | release `outputs-backup` | daily refresh (`work/release_backup.py`) |

**Secrets:**
- **Repo:** `CLOUDFLARE_API_TOKEN` (D1 edit; worker deploy also needs Workers Scripts: Edit),
  `BIRTH_DATES_KEY`.
- **Cloudflare:** `GROQ_API_KEY`, kept across deploys.
- **Local:** `~/.config/tennos/birth_dates_key`.

## Daily refresh (`.github/workflows/daily-refresh.yml`, 03:00 UTC)

1. **Download and extract.** Download `outputs.tar.gz` and extract it.
2. **Decrypt birth dates.** Record the entry count `BD_PREV_COUNT`. If the key or asset is
   missing, ages are year-only.
3. **Back up previous assets.** Copy `tennos.db` → `baseline.db`. Upload dated copies of the
   downloaded assets to `outputs-backup` (`outputs-YYYY-MM-DD.tar.gz`,
   `birth_dates-YYYY-MM-DD.json.enc`). An existing copy for the day is kept.
4. **`refresh_current.py`** (see `PIPELINE.md`).
5. **Check outputs** (`work/check_outputs.py`). Runs even if step 4 failed. It checks SQLite
   `quick_check`, that no core table shrank by more than 1%, and that the tournament_details
   file count didn't drop. The result goes to the step summary.
6. **Sync D1.** `continue-on-error`. On failure D1 stays a day behind; the worker won't cache
   stale answers, and the next run diffs from the last good snapshot.
7. **Commit the web DBs, then trigger the Pages deploy.** Skipped if 4 or 5 failed.
8. **Upload.** Runs even after failures, but only if step 3 succeeded.
   - `outputs.tar.gz` is replaced only if step 5 passed (partial progress of a failed refresh
     is still saved when nothing shrank). Otherwise the live archive stays and this run's
     archive is saved as `outputs-rejected-YYYY-MM-DD.tar.gz`.
   - `birth_dates.json.enc` is replaced only if it has ≥ `BD_PREV_COUNT` entries and decrypts
     back to the identical file.
   - Prune: per name, keep the newest 14 dated copies plus every 1st-of-month copy.
9. **Freshness and identity** (last, so it never blocks the upload).
   - `work/identity_check.py`: report only (`|| true`), table in the step summary
     (`PIPELINE.md`).
   - `work/health_check.py data`: fails the run when the newest match is over 21 days old,
     i.e. the scrapers may have stopped finding matches although nothing errored.

## Monitoring (`.github/workflows/health.yml`, 07:00 UTC)

`work/health_check.py live` checks:
- the Pages site answers and loads `dbcore.js`;
- the worker answers `/db/*` from D1;
- D1's data version (`meta.version`, set by each refresh) is at most 36 h old.

Any failure fails the workflow. GitHub then e-mails the owner, as it does for a failed daily
refresh. Run it by hand with `python3 work/health_check.py live`. There is no other alerting
service.

**Local copy.** Take one before risky manual work:
`gh release download outputs-data --dir ~/tennos-backups/$(date +%F)`, then write SHA256 sums.

## Restore / rollback

**Data** (e.g. a bad refresh slipped through):
```bash
python3 work/release_backup.py list
python3 work/release_backup.py restore 2026-12-15 --dir restore/
tar -tzf restore/outputs-2026-12-15.tar.gz >/dev/null                 # archive readable
tar -xzf restore/outputs-2026-12-15.tar.gz -C restore/ outputs/tennos.db
python3 work/check_outputs.py --counts restore/outputs/tennos.db      # sane counts
cp restore/outputs-2026-12-15.tar.gz outputs.tar.gz && gh release upload outputs-data outputs.tar.gz --clobber
cp restore/birth_dates-2026-12-15.json.enc birth_dates.json.enc && gh release upload outputs-data birth_dates.json.enc --clobber
```
Then run the daily refresh once. It rebuilds the web DBs, and D1 diffs against
`d1-synced.db.gz`; if that snapshot is newer than the restored data, delete it so the next
run does a full load.

**Site.** Revert the commit and push; Pages redeploys.

**Worker.** `npx wrangler rollback` (Cloudflare keeps previous versions), or revert the commit
and redeploy.

## When you change …

| Change | Also do |
|---|---|
| `work/web/dbcore.js` | worker deploy (CI does it); bump `dbcore.js?v=` in index.html |
| `work/web/aiprompt.js` (profile AI prompt) | worker deploy (CI does it); bump `aiprompt.js?v=` in index.html |
| web DB shape (column/table/index) | bump `DB_SCHEMA_VER` in index.html |
| D1 table shape or keys | expect a full D1 load (millions of rows = a free-plan day); a column appended at the end of a table is diffed in place (`ALTER TABLE ADD COLUMN` + one UPDATE per non-NULL row) |
| `cloudflare-worker.js` / `wrangler.toml` | worker deploy (CI does it) |
| data only | nothing — the daily refresh handles it |

## Cloudflare free-plan limits (D1 / Workers)

- **D1 per request:** 50 queries. dbcore endpoints use about 6, with ids passed via
  `json_each`, never one query per row.
- **D1 per day:** 5M rows read and 100k rows written.
- **Workers:** 10 ms CPU.
- **Sync cost.** A diff sync after an Elo change rewrites ~2M history rows, so it is heavy but
  has worked. `sync_d1.py full` uses up a free-plan day: avoid it.

**Worker cache.** The worker edge-caches `/db/*` answers for a day when D1's `meta.version`
equals the page's `v`. A new data version therefore refreshes the cache. A worker code change
alone does not, until the next data version.
