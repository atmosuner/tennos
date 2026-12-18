# Combined Elo and match forecasts

The default build uses **elo-combined-1**. The 18 December 2026 decision
selects the December 18 rating parameters and the paired forecast with
independent eligibility. The individual Estimated Elo remains an experiment.
The app displays one Elo. A forecast changes neither player's rating.

## What the tests showed

| Completed singles | Adaptive | Dec 18 core | Combined |
|---|---:|---:|---:|
| Reused test, 13 June to 12 December 2026, 18,351 matches | 0.384637 | 0.382651 | **0.377749** |
| Annual refits, 2019–2026, 205,997 matches | 0.388406 | 0.386343 | **0.383769** |
| Fixed historical replay, 2016–2026, 296,822 matches | 0.404681 | 0.401552 | **0.397760** |

These are mean log losses after calibration. Lower is better. In the reused
test Combined achieved 82.22% accuracy, Brier score 0.121475 and calibration
error 0.007664. The core alone had lower calibration error (0.005447).
The paired weekly 95% interval for the loss reduction against the core was
0.003318 to 0.006549. The conservative variant required two eligible sides
and scored 0.379722. In annual refits the selected model performed worse on
the subset where neither player qualified. Monitor that subset separately.

The historical replay includes training periods. Repeated model selection on
the test period can overstate improvement. Future matches provide the next
independent check. For methods and breakdowns see the
[research record](ESTIMATED_ELO.md), [interactive report](implementation/estimated-elo-history.html),
[fixed results](implementation/estimated-elo-full.csv) and
[annual results](implementation/estimated-elo-forward.csv).

## Rating and ranking

The builder replays completed singles and retirements with both players
known, through the build date. It orders by date, tournament, stage and
same-day match ordering, then stable match ID. A retirement counts in
rating evidence with weight 0.75. Only completed singles count in W–L.
Doubles, byes and walkovers provide no rating evidence.

* The scale is 190. Start at 1500 plus half the age offset from age 11.
  The offset grows by 120 points per year to age 12.5 and 96 thereafter.
  The formula uses exact ages where available, then birth year (1 July)
  or an inferred year. A missing age gives a neutral start.
* Between matches, multiply the change in age offset by
  `0.85 + 0.85 × min(1, activity / 4)`. Activity starts as the count of
  prior rated matches in the preceding 365 days. From 10 to 30 previous
  completions, blend that count toward a 90-day half-life weighted sum
  using `x²(3−2x)`, with `x = clamp((completions−10)/20, 0, 1)`.
  Multiply pre-match drift by `1 + 0.15 × share playing up` over the last
  four rated matches. Omit this extra factor in the displayed projection.
* Rating deviation starts at 115, has a floor of 50 and grows by 4.8²
  variance units per idle day up to 115. The Glicko-style update uses
  opponent deviation, Kappa 1.4 and the existing tier multipliers.
* Match score is 20% binary result and 80% transformed own game share.
  The transform is `clamp(0.5 + 1.25 × (share−0.5), 0, 1)`. The margin
  multiplier is `max(0.20, 0.80 + 0.20 × (2 × winnerShare−1) / 0.53)`.
  With missing game scores use the result and multiplier 1. A match
  tiebreak counts as one game. The step preserves direction and has
  magnitude at least 10% of the corresponding result-only step.
* The profile, ranking and current matchup use `coalesce(adj_rating,rating)`.
  Only players rated in the last 365 days rank. Peer percentiles use
  age-adjusted strength within the active same-gender ±6-month group
  with at least 15 observations. The [confidence index](ELO_CONFIDENCE.md)
  keeps its own uncertainty calculation and display scale.

## Match predictions

The stored `expected` is the plain pre-match probability from the Elo gap.
It is the historical benchmark in Elo raporu. The report reads the actual
base K and floor flag from history. It reconstructs game share, tier,
margin and retirement weight for display.

For current comparisons, `estimated_elo.PAIRED_V1` adjusts each side using
its own history. A player needs at least one completed match and a rated
match within 365 days. A side without that evidence gets zero correction.
Features include current Elo, inactivity, completed count, residuals and
game margins over the latest ten completions, their trend, and performance
as underdog or strong favourite. The correction is capped at ±75 Elo
per player. The adjustment has meaning only in a matchup. No individual
estimated rating is published.

For each probability, round the plain scale-190 win chance to four decimals,
clip to [1e−9, 1−1e−9], then apply `sigmoid(T × logit(p))`.
The response returns `pElo` from the unadjusted gap with T = 1.0770759247721244
and `p` from the adjusted gap with T = 1.2177153227832704. T was fitted on
32,042 validation matches. The paired scale applies even with zero eligible
sides. Head-to-head, club, form and common-opponent summaries are descriptive.
The legacy adjustment fields are zero and shrink is 1.

With `asof` or a started tournament, first use the earlier of the requested
date and first tournament match. Both sides use only results strictly before
that day. Public historical projections approximate age using birth year.
Current projections come directly from the private build. The offline
match-by-match study can include earlier same-day results in canonical order.

## Reproduction

Use the archived study inputs for exact historical numbers. The daily source
and projection date change. These commands work on temporary copies and
write aggregate reports to new paths.

```sh
python3 -m unittest discover -s tests
python3 work/backtest_estimated_history.py --db outputs/tennos.db --fixed full.csv --forward forward.csv
```

## Legacy model and historical decisions

The rest of this file preserves the earlier baseline, its experiments and
the previous report implementation. The settings above supersede these
values for Combined Elo. The legacy grid remains available in `backtest.py`.

Owner decisions and backtest numbers are kept here so they are not re-litigated. **Never
change a constant or the algorithm because an alternative looks better in theory** — run a
backtest (fit on older matches, test on the last 6 months) and keep the change only if the
test log-loss improves clearly.

**How to backtest.** `work/backtest.py` runs `build_ratings` on a temporary copy of the DB with
constants overridden and scores the stored pre-match probability (`expected`, plain Elo):
mean log-loss of the winner's probability, train = before the last 183 days, test = the last
183 days. The source DB is only read.

```bash
python3 work/backtest.py                          # baseline
python3 work/backtest.py --grid KAPPA=1.2,1.4,1.6 # sweep one constant
python3 work/backtest.py --set UP_GROWTH=0.2 --set A_YOUNG=110   # one combined variant
```

Each variant takes ~10 s. It needs `outputs/birth_dates.json` for production-equal numbers
(`--birth-dates`); without it, birth years only. It covers `build_ratings` constants only;
Analiz (`MU*`) backtests are not scripted yet. Older numbers below came from ad-hoc scripts,
so compare a variant with a fresh baseline, not with an old number.

Reference run (15 Dec 2026 data, exact birth dates): baseline train 0.42577 / test 0.40600
(281,569 / 18,548 matches). `UP_GROWTH=0` gives test 0.40887: the play-up factor still helps.

Code: `work/build_ratings.py` (ratings), `serve.py::matchup_model` / `dbcore.js::matchupModel`
(Analiz), `dbcore.js::elo_report` / `serve.py::api_elo_report` (report).
Mirrored constants are checked by `tests/test_mirrors.py`.

### Legacy ratings (`build_ratings.py`)

**Which matches.** One pool, processed in chronological order. It uses
`result_type='completed'` matches plus retirements. A retirement counts as a loss for the
player who quit, with the step × `RETIRE_WEIGHT`=0.5; the game share is the score at the moment
they quit. Backtest: test 0.40685 → 0.40644. Retirements never count in W-L. Walkovers are
ignored.

**Order within a day.** Matches are sorted by date, then tournament, then `day_order`:
1. Stage rank: Eleme and Haftasonu Grup 0 · Ana Tablo and Final 1 · Teselli 2.
2. Start time. A missing time or "müteakip" sorts last.
3. Match number. Numbers restart per stage.
4. `match_id`, as the final tie-break.

About 21k player-days have 2+ matches. The old order was md5 `match_id`. The backtest was
neutral; the new order was chosen so that `rating_before`, the Elo raporu and the form band
follow real play. Mirrored by `dbcore.js` `dayOrder`/`chrono` and `serve.py::chrono_key`.

**Junior-specific growth.** Ratings measure *absolute* strength, which grows with age:
- Newcomers start at `1500 + offset(age)`, where 1500 = 11 yaş (`REF_AGE`).
- Between matches every player drifts up by `A_YOUNG`/`A_OLD` Elo per year (120 / 96, break at
  `AGE_BREAK`=12.5). The drift is scaled by activity: ×0.85 with no match in the last 365 days,
  up to ×1.5 with ≥8 (`ACT_*`).

**Play-up factor.** Kids who play up grow faster: growth × (1 + `UP_GROWTH`·share of their last
10 matches played above their natural category).
- Natural category = the youngest of `NATURAL_CATEGORIES` (8, 9, 10, 12, 14) that fits
  *match year − birth year*. 11 yaş barely exists, so 12 yaş covers ages 11–12 and 14 yaş
  covers 13–14.
- İ-KORT's upper bound is by birth year. Verified: nobody plays a category their birth year is
  too old for.
- The lower bound (when a child may *start* playing up) is the exact birthday (12 yaş from 10,
  14 yaş from 11). It doesn't change the flag.
- Backtest (11 Dec 2026): Elo test 0.4088 → 0.4069, Analiz 0.4383 → 0.4354.
- **Did not help on test:**
  - graded variants (steps up, exact-age gap)
  - a "younger year of the category" flag
  - a rust penalty
  - weekend, newcomer and cup-share prediction terms
  - Glicko-2-style volatility (24 variants, all worse, Dec 2026)
- Analiz's aging-to-today (`MU_AGE`) doesn't apply the play-up factor (short gaps; the effect
  is negligible).

**Step size (Glicko-style).** Each player has a rating deviation RD: start 100, floor 60, grows
while idle. The update is `KAPPA·q·g(RD_opp)·RD'²`, multiplied by:
- the score-margin multiplier (game share), and
- the tournament-tier multiplier `TIER_BASE·(w/w_hs)^TIER_GAMMA`, using the TTF puan talimatı
  weights: ×1.30 Haftasonu / 1.35 Kat.2 / 1.38 Kat.1 / 1.40 Süper-MTB-TŞ.

**Score.** The match score is part continuous:
`0.5·won + 0.5·clip(0.5 + 1.25·(own game share − 0.5))`. The step is bounded:
- the winner never loses rating and the loser never gains;
- each side moves at least `SCORE_FLOOR` (20%) of the plain win/loss step.

The owner rejected both UTR/WTN-style "loser gains" and zero-cost close losses.

**Dec 2026 scale/step/tier grid.** 150 models, run because the owner asked. The winner was
chosen on the fit window, then checked on six 6-month windows since Dec 2023: it was better in
all six (−0.0035…−0.0062, each more than 2 SE).
- Changes: SCALE 160 → 190, step ×1.3, TIER_GAMMA 0.3 → 0.05 (Süper had been ×1.58 over
  weekend).
- Elo already credits strong fields through the opponents' ratings, so a steep tier factor
  double-counted.
- A field-strength multiplier (mean entry Elo of the event) hurt clearly.
- No tier at all ties with the small factor. Tennis Abstract uses none; the owner kept a small
  tier factor on principle.

**SCALE=190, not 400.** 100 pts ≈ 77% win probability; 190 ≈ 91%.
- Test-window calibration: the worst 5% bin is off by about 2 pts. 400 is far worse; 160 was
  off by 3.7 pts.
- SCALE alone is a unit choice. What matters is its ratio to the other rating-unit constants
  (age growth, RD), so re-tune the step size together with it: a bigger SCALE shrinks the
  Glicko step ∝ 1/SCALE.

**Comparison with plain Elo.** Tennis Abstract's plain Elo (K=250/(n+5)^0.4, scale 400, no
age) on our data: test log-loss 0.530 vs 0.407. Keep the junior model.

**Backtest history.** Fit window 18–6 months ago, test window the last 6 months. Log-loss
0.552 → 0.403 → 0.397 with score-aware Elo; the Dec 2026 grid went 0.4064 → 0.4026.

**Consolation matches.** The manual consolation matches (see `PIPELINE.md`) are used at full
weight. The backtest was neutral.

**Birth data.** A missing `birth_year` is inferred from the age groups played. Full birth dates
(`outputs/birth_dates.json`, see `SECURITY.md`) refine ages; test log-loss 0.4169 → 0.4160.
Without the file, CI falls back to year-only ages: the ratings change and the run does not fail.

### One number everywhere (Dec 2026, owner's call)

The displayed Elo is the model rating itself.
- `player_ratings.adj_rating` = the rating aged to today with the activity-scaled drift (same
  formula as Analiz `ratingNow`). `eloOf()` falls back to `rating`.
- There is no separate age-adjusted "Elo" vs absolute "güç" (the owner found two numbers
  confusing; Tennis Abstract-style).
- Age comparison lives only in `adj_pct`/`adj_n`: the percentile among active (365 d)
  same-gender players born within ±6 months, computed on rating − `age_offset` (never stored).

**Ranks.** `overall_rank`, `gender_rank` and `age_group_rank` (per gender + category) are
ordered by `adj_rating`. Only players with a match in the last `RANK_ACTIVE_DAYS`=365 get a
rank; others get NULL and are listed after the ranked ones as "pasif".

**Current category.** `age_group` = `current_category`: the category of most of the player's
matches in the last 365 days (tie → most recent; no recent match → the last match's group).
The owner rejected "highest ever played" (one 14 yaş match made MTB-12 kids '14') and
birth-year categories (younger kids routinely play up).

**Other columns written by `build_ratings`:**
- `ag_wins/ag_losses` = W-L in the current `age_group`.
- `players.kp` = latest klasman puanı.
- `rating_rd` = RD as of the build day (shown as ± on the profile).
- `matches.winner_rating/loser_rating` = each side's `rating_after` of their last match on an
  earlier day, rounded half-up like JS `Math.round`.
- `player_rating_history`: `rating_before` (including age drift), `rating_after`, `expected`,
  `game_share` (own share). One row per player per rated match, retirements included.

**Reproducibility.** Given the same `tennos.db`, `birth_dates.json` and build day, the output
is deterministic: sorting is total and `match_id` is deterministic. `adj_rating`, ranks and
`adj_pct` depend on the build day (aging to "today" and the 365-day activity windows).
Backtest scripts are not in the repo; their results are recorded only in this file.

**Rating confidence.** `player_ratings.elo_conf` (0–100) comes from a *shadow* RD replayed
next to the production RD (start 200, cap 250, growth 6.0²/day). It is display-only: the
production RD, the ratings and every probability are unchanged (regression: 0 differing rows).
Research, backtest and decisions: `ELO_CONFIDENCE.md`. The backtest found the production RD
well calibrated as a rating-error SD between 60 and 80, with real error above its cap of 100.
It also found newcomers under-rated by +27 … +44 Elo over their first 15 matches. That is a
candidate for a start-offset backtest, not changed.

### Legacy Analiz win probability (`matchup_model` ↔ `matchupModel`)

**Base probability.** The Elo probability, with ratings aged forward to today (or to `asof`)
with the same activity-scaled drift. Players with no history start at `1500 + offset(age)`.
`MU_AGE`/`MU_SCALE` must equal build_ratings' constants.

**Corrections.** Capped log-odds corrections from H2H, common opponents, the opponent's club and
the last-10 form.
- All are built from Elo *residuals* (`won − expected`, read from `player_rating_history`), so
  results Elo already counts aren't double-counted.
- H2H, common-opponent and form use score-aware residuals:
  `sres = MU_SHARE_C·(game_share − MU_GEXP[expected bin])`. Backtest (8 Dec 2026): 0.4365 →
  0.4301.
- The club correction keeps win/loss; its weight was tuned to 0 (its stats are still shown).
- Weights `MU_W`, caps `MU_ADJ_CAP`/`MU_TOTAL_CAP`, `MU_HALF_LIFE`=180 d and `MU_FORM_N`=10
  were re-tuned after the Elo rework (7 Dec 2026).

**No shrink toward 50%** for few-match players. Only `idle > 180 d` gets ×0.95; thin histories
still lower the `confidence` label. The old 0.8/0.9 shrink cost log-loss (Dec 2026, last 6
months, 17k matches: 0.39448 → 0.38909).

**Leakage guard.** For a tournament that has started, Analiz calls
`/matchup?...&asof=<start date>&t=<tid>`. Histories are cut to matches before that day — or
before the tournament's first match if that is earlier, because eleme starts days before
ikort's start date — and ratings are aged to that day, so the tournament's own results don't
leak. In the path table, played rounds use `asof=<match day>`.

Display-only extras that never feed `p` are described in `UI.md`.

### Legacy Elo raporu (`elo_report`)

**How each row is rebuilt.** Per match, the report recomputes the tier and score-margin
multipliers (`ELO_RPT` = build_ratings constants incl. `RETIRE`; the margin uses the
*winner's* game share). It then recovers K = Δ / ((won−exp)·tier·margin·retire).

**Rows.** Rows come from `player_rating_history` in rowid order, which is the rating order
above. Age drift = `rating_before` − the previous `rating_after`. Retirement rows carry
`retired` and show the chip "çekildi · ×0,5".

**Waterfall.** Start (1500 + offset(age at first match)) + wins + losses + "Yaş gelişimi"
(drift).

## December 18 parameter study

We checked the supplied `kortex_elo_deney_kodu` package against commit
`3178040` and the original 17 December release. The five main models in
`allyears.py` ran on isolated copies. Exact birth dates went only through
the existing formula loader. We also reran the combined candidate without
the supplied patch. All 296,822 completed winners' probabilities matched
at stored precision. Neither replay changed the source database.

The proposed settings move the age curve breakpoint from 11.5 to 12.5,
increase the weight on game share from .65 to .80 and reduce the margin
multiplier coefficient from .40 to .20. The fitted prediction scale is
176.40. Keep 190 inside the rating updates. The final scale changes
probabilities only and was fitted on the 32,042 validation matches.

| Version | Raw validation | Raw test | Scaled test | Scaled test ECE |
|---|---:|---:|---:|---:|
| Legacy | .410803 | .402810 | .402825 | .008690 |
| Adaptive | .388610 | .384748 | .384637 | .007334 |
| Breakpoint 12.5 | .388097 | .383842 | .383792 | .009130 |
| Game share .80 and margin .20 | .387735 | .383953 | .383113 | .004707 |
| All three changes | .387353 | .383262 | .382651 | .005447 |

On 18,351 test matches, the combined candidate improved on equally scaled
Adaptive by .001987 in log loss (95% weekly interval .001162 to .002871).
The two score changes alone had the lowest calibration error of these
scaled variants. The [rolling comparison](ESTIMATED_ELO.md#match-by-match-backtest--18-december-2026)
includes both Estimated Elo versions on the same matches.

On 275,288 completed singles from 2017–2026 the scaled combined candidate
beat scaled Adaptive in all ten annual point estimates. Seven intervals
excluded zero. The 2021–2023 intervals included zero. Our pooled difference
was −.002925 [−.003282, −.002558], within .000002 of the supplied figure.
The scaling multipliers came from 2025–26. Applying them to earlier years
is retrospective and cannot establish prospective performance.

We also confirmed that halving the age effect at initialization alone
improves legacy test loss from .402810 to .389519. Restoring the full age
effect in Adaptive worsens its loss to .394081. The contributions depend
on other settings, so a fixed percentage attribution is misleading.

The supplied report found no robust gain from set swings, court surface,
favorite-based multipliers, volatility, streak weighting, further initial
rating tweaks, split age priors or provisional re-estimation. We reviewed
those methods without rerunning the full roughly 90-variant search. Its
streak and volatility experiments change rating updates. They do not test
the separate Estimated Elo prediction correction.

**Reproduction caveat.** The supplied scripts change the model version.
This bypassed the candidate-only doubles filter in the study branch.
The frozen source contained zero otherwise eligible doubles, so the results
above are unaffected. Explicitly restrict future replays to singles. The main build and rolling comparison now share the same singles-only configuration.
