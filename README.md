# Tennos — Junior Tennis Analytics (Kortex)

Scrapes İ-KORT (ikort.com.tr) Turkish junior tennis (8–14 yaş) data, resolves player clubs,
computes [Combined Elo](docs/ELO_MODEL.md), and serves a static web app at
https://atmosuner.github.io/tennos/. Python standard library only.

The profile shows one rating. **Karşılaştır** and **Analiz** estimate win
chances using that rating and recent results. See the [research report](docs/ESTIMATED_ELO.md)
and [historical comparison](docs/implementation/estimated-elo-history.html).

- **Data:** ~2.4k tournaments, ~333k matches, ~37.6k players (Dec 2026), refreshed daily by
  GitHub Actions.
- **Site:** GitHub Pages + in-browser SQLite (sql.js). Match-level pages come from Cloudflare
  D1 through a worker.

```bash
python3 work/serve.py                         # local API + SPA, http://localhost:8001
python3 -m unittest discover -s tests -v      # tests
```

Documentation: start with [CLAUDE.md](CLAUDE.md), then `docs/`: architecture, pipeline,
data model, Elo model, UI, AI analysis, deployment & backups, security, testing.

`outputs/` (scraped data) is git-ignored and lives in the `outputs-data` release, with dated
backups in `outputs-backup`. The committed `work/web/*.db.gz` files are the site's data
snapshot.
