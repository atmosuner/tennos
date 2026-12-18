# Player experience (Deneyim)

How much competitive match history Kortex has observed for a player, as six user-facing
levels. Model version `pxp-1`. Rules: `work/player_experience.py` (single source of truth);
browser mirror: `EXPERIENCE` / `experience` / `completedCount` in `work/web/metrics.js`;
tests: `tests/test_player_experience.py`.

## Three separate concepts

| Concept | Answers | Where |
|---|---|---|
| Elo rating | How strong is the player now (estimate)? | `build_ratings.py`, `ELO_MODEL.md` |
| Player experience | How much match history does Kortex have? | this doc |
| Elo confidence index | How reliable is the current Elo estimate? | `elo_confidence.py`, `ELO_CONFIDENCE.md` |

"Başlangıç" does not mean a weak player, and "Çok deneyimli" does not mean a high Elo or a
high confidence (a long break lowers the confidence but never the experience). Experience
feeds nothing: Elo, RD, the confidence index, Analiz/matchup probabilities and the Elo
update parameters are unchanged and do not depend on it.

## Levels

| Level | Completed matches | Label | Key |
|---|---|---|---|
| Beginner | 0–4 | Başlangıç | `beginner` |
| Developing | 5–9 | Gelişen | `developing` |
| Intermediate | 10–19 | Orta deneyimli | `intermediate` |
| Established | 20–29 | Yerleşen | `established` |
| Experienced | 30–49 | Deneyimli | `experienced` |
| Highly experienced | 50+ | Çok deneyimli | `highly_experienced` |

Missing or invalid counts (null, negative, non-integer, NaN, non-numeric) give
`unavailable` and nothing is shown.

**Previous classification.** None existed in the app before `pxp-1`. The only count-based
labels were the Oyuncum "güven" chips (`metrics.js conf`: <5 yetersiz, 5–9 düşük, 10–29 orta,
≥30 yüksek). They rate the sample size of a time window's stats and stay unchanged, as do the
confidence-index reason codes (`PROVISIONAL_RATING` <15 rated matches, `LIMITED_MATCH_HISTORY`
<30).

## Match-count definition: completed, not rated

- **Counted:** `matches.result_type = 'completed'` with both players known.
- **Not counted:** `walkover`, `doubleWalkover`, `bye`, `retirement`, `placeholder`,
  `scheduled`, `unknown` (abandoned/unclear).
- **Rated vs completed.** The Elo rates completed matches and retirements, the latter at
  `RETIRE_WEIGHT`. Experience uses completed matches only, because a retired match is partial
  evidence. This matches the research's `completed_count`. The difference is small: 300,117
  rated vs 296,822 completed matches in the research data. For a player, rated count −
  completed count = their retirements. The UI keeps showing "n reytingli maç" (rated) next to
  the experience level (completed); the experience tooltip names the completed count.
- **Where it is counted.** Nothing is stored and there is no schema change or new query:
  - the profile counts `resultType` over the `/player` match list it already loads;
  - the Elo raporu counts its rated rows minus `retired` rows;
  - both give the same number (checked on live data: 83 rated, 82 completed for a test player).
- **Inactivity.** The count has no time component, so a break never lowers it.
- **Data corrections.** The level is recomputed from the current match data on every view. A
  match later re-labelled (for example completed → walkover), removed or added changes the
  level at the next data refresh. That is the one case where a level can go down, and it is
  intended.

## Research basis

Source:
- branch `research/player-experience-convergence`, `work/research_player_experience.py`;
- Actions run 50072521216, artifact `player-experience-aggregate`;
- exact birth dates, production-parity replay, aggregate outputs only.

The research measures initial-rating sensitivity: how much a player's rating moves when the
starting prior is perturbed, as % of the perturbation, by completed-match band.

| Completed matches | Validation, mean | Holdout, mean |
|---|---|---|
| 0 | 99.8 | 99.9 |
| 1–4 | 54.7 | 54.0 |
| 5–9 | 26.7 | 27.8 |
| 10–19 | 14.8 | 15.6 |
| 20–29 | 8.7 | 8.7 |
| 30–49 | 4.9 | 4.9 |
| 50–74 | 2.2 | 2.4 |
| 75+ | ≤ 1.3 | ≤ 1.2 |

Sensitivity falls sharply until about 20 matches and is very small after 30–50. The user
levels cut at those research band edges.

The research says "no definitive universal count threshold", so the levels are a readable
grouping, not a statistical breakpoint.

**11-segment research bands.** `RESEARCH_BOUNDS` / `research_band()` in
`player_experience.py`: 0, 1–4, 5–9, 10–19, 20–29, 30–49, 50–74, 75–99, 100–149, 150–249,
250+. They are identical to the research script and kept for backtests and research. They
are not shown in the UI.

## UI

- **Profile.** A header chip with one bar step per level and the level name (`expChip`); the tooltip and `aria-label` keep "Deneyim: <label>".
- **Elo raporu header.** A "Deneyim: <label>" line sits under "n reytingli maç" (`expLine`).
- **Tooltip.** It is focusable (`tabindex=0`) and says:
  - the level is based on the completed matches recorded in Kortex;
  - it reflects observed match history, not the player's whole tennis experience or level;
  - walkovers, byes and unfinished matches do not count;
  - a break does not lower it;
  - it is separate from the Elo and the confidence line.
- **Not shown in** rankings, compare, Oyuncum, filters or analytics. None of those had an
  experience concept, and they load no per-player match list, so adding it there would need
  new queries or a stored column.
- **Style.** It uses the existing `.pill` and muted text styles and introduces no new tokens.

## Compatibility

- **No change to** DB schema, D1, worker, `dbcore.js`, `serve.py` or the build scripts.
  `metrics.js?v=` was bumped.
- **`serve.py /api/player`.** Locally it returns only 25 recent matches, without
  `resultType`, unlike `dbcore.js`. The site never uses it for the profile: it uses `dbApi`,
  backed by D1 or the local detail DB. If it is ever used, the pill would count 0.
- **Tests.** `tests/test_player_experience.py` checks:
  - the level boundaries;
  - invalid input;
  - the excluded result types;
  - no inactivity decay;
  - the 11 research bands;
  - that the Python and JS versions agree;
  - the UI wiring.

## Known limitations

- **Kortex history only.** The count covers only TTF junior matches scraped into Kortex.
  Matches abroad, ITF/TE, school or club play, and anything before the scraped period are
  missing.
- **Thresholds are not fitted.** They come from aggregate research, not a fitted breakpoint.
  The research's holdout had already been seen.
- **Experience and the Elo raporu period.** The level always uses the full career, not the
  12- or 24-month window the report is set to.
