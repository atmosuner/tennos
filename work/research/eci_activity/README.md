# eci_activity: research scripts (not part of the pipeline)

Tournament-opportunity and expected-match-activity study for the Elo confidence index.
Results and decisions are in `docs/ELO_CONFIDENCE_ACTIVITY.md`; run order is in its
"Reproduce" section.

- Stdlib only. Nothing here is imported by the pipeline, the tests, the site or the worker.
- Set `ECI_WORK` to a scratch folder: pickles and CSV outputs go there, never into the repo.
- Input is a copy of a release `tennos.db`, opened read-only. The scripts use
  `players.birth_year` only and never read `birth_dates.json`.
- The outputs can contain per-player rows: keep them local and do not commit or share them.
