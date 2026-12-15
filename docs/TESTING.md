# Testing

```bash
python3 -m unittest discover -s tests -v     # stdlib only; JS checks need node (skipped without it)
```

Runs in CI on every push and PR (`.github/workflows/tests.yml`), and before every worker deploy
(`deploy-worker.yml`).

## What is covered

| File | Checks |
|---|---|
| `tests/test_mirrors.py` | `ELO_RPT`, `MU`, `MU_AGE`, `DAY_STAGE` in `dbcore.js` and `serve.py` equal the `build_ratings.py` constants; the same-day match order is identical in build_ratings, serve.py and dbcore (300 random rows, run through dbcore's `player` route on a fake DB) |
| `tests/test_data_rules.py` | `manual_matches.json` rows are valid, with unique ids and the winner taking more sets; `parse_score`; the manual merge skips pairs ikort already has and is deterministic; `check_outputs.py` passes growth and fails shrink/missing; only the formula scripts read `birth_dates.json`, the plain file is excluded and git-ignored |

## Not covered (known gaps)

- **Backtests.** The backtests behind every Elo / matchup constant were run ad hoc; their
  scripts are not in the repo. Results are in `ELO_MODEL.md`. Re-run one before changing a
  constant.
- **The full `matchupModel` ↔ `matchup_model` computation.** Only the constants and ordering
  are checked, not end-to-end probabilities on real histories.
- **Scrapers.** There are no fixtures; ikort HTML changes surface as empty scrapes, which
  `check_outputs.py` catches only when tables shrink.
- **UI / E2E.** No browser tests.

## Adding tests

- Use stdlib `unittest`. The project has no third-party dependencies; keep it that way.
- Add a mirror test whenever logic is duplicated between Python and JS.
