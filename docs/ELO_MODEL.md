# Elo model and match prediction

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

## Ratings (`build_ratings.py`)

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

## Analiz win probability (`matchup_model` ↔ `matchupModel`)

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

## Elo raporu (`elo_report`)

**How each row is rebuilt.** Per match, the report recomputes the tier and score-margin
multipliers (`ELO_RPT` = build_ratings constants incl. `RETIRE`; the margin uses the
*winner's* game share). It then recovers K = Δ / ((won−exp)·tier·margin·retire).

**Rows.** Rows come from `player_rating_history` in rowid order, which is the rating order
above. Age drift = `rating_before` − the previous `rating_after`. Retirement rows carry
`retired` and show the chip "çekildi · ×0,5".

**Waterfall.** Start (1500 + offset(age at first match)) + wins + losses + "Yaş gelişimi"
(drift).
