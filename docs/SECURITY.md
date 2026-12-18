# Security, secrets and privacy

The repo and the `outputs-data` / `outputs-backup` releases are **public**.

## Combined Elo data boundary

Only the rating build needs precise ages. Current comparisons reuse the
projected rating. Historical comparisons use public birth years. Model
metadata contains global constants only. The paired layer reads existing
rating history and exports no new individual estimate. Research exports
contain aggregate metrics. Keep decrypted age input, release archives,
uncompressed SQLite copies and D1 migration SQL out of Git.

## Birth dates (owner's rules)

Full birth dates (DD-MM-YYYY, from ikort participant lists) are used **only in the Elo
formula**. The UI, the web DBs and D1 show the **birth year only**.

**Rules:**
- Only `build_ratings.py` and `scrape_birth_dates.py` read `outputs/birth_dates.json`
  (`refresh_current.py` only checks that it exists). `tests/test_data_rules.py` enforces this.
- Never add a date column to `build_web_db.py`, `sync_d1.py` or the API output.
- The plain file is git-ignored and excluded from `outputs.tar.gz`
  (`--exclude outputs/birth_dates.json`).
- It is stored only as the encrypted release asset `birth_dates.json.enc`:
  `openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -a`, key = repo secret `BIRTH_DATES_KEY`,
  local copy `~/.config/tennos/birth_dates_key`. Dated encrypted copies are kept in
  `outputs-backup`.
- CI decrypts it before the refresh and re-encrypts it after (with the count and round-trip
  guards in `DEPLOYMENT.md`).
- **Never commit or upload the plain file.** That includes scratch copies.

**Known gap (verified Dec 2026, owner chose not to fix).** Exact dates can be back-calculated
from public data. A newcomer's first `player_rating_history.rating_before` =
`1500 + age_offset(exact age)`, stored with decimals. Inverting it recovers the birth date to
within a day for every player with a known date. ikort publishes the same dates on its
participant lists, so this is a breach of the project rule rather than new exposure.
Possible fixes: a year-based start rating (formula change + backtest) or year-based first-row
values in the public outputs.

## Secrets

| Secret | Where | Never |
|---|---|---|
| `GROQ_API_KEY` | Cloudflare worker secret | in the repo or browser |
| `CLOUDFLARE_API_TOKEN` | repo secret | in logs |
| `BIRTH_DATES_KEY` | repo secret + `~/.config/tennos/birth_dates_key` | anywhere else |
| `work/web/config.js` | local only, git-ignored (holds a Groq key) | commit or share |
| `work/ikort_cookies.txt` | local only, git-ignored | commit |

## Follow list (Oyuncum / Takip)

The list lives only in the browser (`localStorage['kx-store-v1']`); no request sends it and
there are no accounts or cookies. The move code and share link (`K2-…`, `#/takip?k=…`) carry
only public İ-KORT player ids and roles, no names or dates; the link's part after `#` is not
sent to the server. Importing fetches each player by id through the normal routes.

## Worker exposure (`work/cloudflare-worker.js`)

**Origin allowlist.** `ALLOWED`: the Pages origin plus localhost:8001. It blocks other
*websites*, but any script can send an `Origin` header.

**Per-IP rate limits.** Approximate: a per-minute counter in the colo's edge cache.
- **6/min on every POST.** This covers `/ai/compare` and `/ai/profile`.
- **120/min on `/ikort/*`.**
- `/db/*` is not limited: answers are edge-cached and bounded by D1.
- Cloudflare's rate-limit binding was tried and never limited on this account (Dec 2026).

**No free prompts.** Every Groq call is built in the worker from a fixed template:
`/ai/compare` from cleaned numbers, `/ai/profile` from D1 for a numeric player id. The old
free-text `POST /` was removed (Dec 2026); `tests/test_ops.py` checks that no endpoint
forwards client prompt text. Remaining exposure: a script can still trigger cached-per-data
evaluations up to the rate limit.

**ikort proxy.** `/ikort/*` fetches only fixed ikort URL patterns (numeric ids), so it is not
an open proxy.

**Trademarks.** The Grand Slam logos in `work/web/logos/` are trademarked; they are kept at
the owner's request.
