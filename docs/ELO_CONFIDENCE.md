# Elo confidence index (ECI, "Reyting güveni")

How sure we are that a player's Kortex Elo reflects their **current** level. 0–100,
deterministic, display-only. It never feeds the rating, the RD, ranks or any win probability.
It is not a win probability or a coverage probability, and says nothing about how good the
player is.

Code: `work/elo_confidence.py` (model), `work/build_ratings.py` (computes `elo_conf`),
`work/web/metrics.js` `eloConf` (levels, provisional, reasons), `index.html` `eloConfHtml`
(display). Backtest: `work/backtest_confidence.py`. Tests: `tests/test_elo_confidence.py`.

## Combined Elo update · 18 December 2026

The [current rating engine](ELO_MODEL.md) uses RD 115 at entry and as the
cap, with a floor of 50. ECI still uses the independent eci-1 uncertainty
track. Replaying new rating gaps may change the score. Paired forecast
corrections and probability calibration never enter ECI. The confidence
backtest defaults to Combined. Use `--legacy` for the original study and
`--adaptive` for the intermediate comparison.

## Original study on legacy Elo

- The production RD (start 100, floor 60, +4.8² per idle day, cap 100) is already a well
  calibrated rating-error SD between 60 and 80. Its **cap** is the problem: players at RD 100
  had a measured error of ~125 Elo, ~145 after a year away, and a 250-match player back from a
  break looked the same as a newcomer. The floor (60) is reached by only ~3% of active players
  on a given day; floor saturation is not the main issue.
- **Final model (eci-1):** a *shadow* RD with the production Glicko-1 shrink but start 200,
  floor 60, growth 6.0²/day, cap 250. Its constants were fitted by maximum likelihood on future
  results. Scored on a log scale.
- No extra feature beat the shadow RD out of sample: effective match volume, opponent
  diversity, residual mean or variance, rating stability, activity counts, age, gender or
  retirements. The simple model ships.
- Out of sample, on data to 12 Dec 2026, with the constants chosen on data ending 28 Jun
  2026, the shadow RD beat the production RD:

  | Window | NLL change vs production RD |
  |---|---:|
  | Holdout (last 6 months) | −0.0070 ± 0.0018 |
  | Validation | −0.0047 ± 0.0016 |
  | Walk-forward windows (6 of 6) | −0.0032 … −0.0094 |

  Run with exact birth dates (production-equal). The year-only run gave the same picture
  (holdout −0.0078 ± 0.0021).

## Definition

```
new player              s = 200
idle dt days            s = min(250, sqrt(s² + 6.0² · dt))
after a rated match     s = max(60, 1/sqrt(1/s² + Q² g(s_opp)² E(1−E)))
                        E = 1/(1 + 10^(−g(s_opp)(r − r_opp)/SCALE)), Q = ln10/SCALE, SCALE = 190
                        g(x) = 1/sqrt(1 + 3Q²x²/π²)
score = clip(100 · ln(200/s) / ln(200/60), 0, 100)
rating error SD ≈ 0.873 · s Elo           (CONF_SIGMA_SCALE; research/diagnostics only)
```

- **Which matches count:** the same ones the rating uses (completed, plus retirements).
  Walkovers, byes and scheduled matches are no evidence.
- **Opponents:** `g` uses the opponent's shadow RD, so a result against an unknown opponent
  tells less.
- **Scale:** every 10% less rating error ≈ 8.7 points.
- **Stored value:** `player_ratings.elo_conf` = the score aged to the build day (REAL, 0.1).
  Daily refresh updates it, so inactivity lowers it without a match. Same inputs and same build
  day give the same value.
- **Score 100:** the shadow RD is at its floor, i.e. the best-supported rating we can have. It
  does not mean "exact". **Score 0:** no more certain than a brand-new player.

### Levels, provisional, reasons (`elo_confidence.py` ↔ `metrics.js`)

| Score | Level | Label | Measured error SD (val+holdout) |
|---:|---|---|---:|
| 90–100 | very_high | Çok yüksek | 44 Elo |
| 75–89 | high | Yüksek | 54 |
| 60–74 | moderate | Orta | 68 |
| 40–59 | low | Düşük | 79 |
| 0–39 | very_low | Çok düşük | 109 |
| no rated match | unavailable | Hesaplanamadı | — |

- **Provisional ("geçici"):** fewer than 15 rated matches. Below 15 the measured error is
  ≥ 86 Elo and newcomers are systematically under-rated by +27 … +44 Elo. At 15–19 matches
  the error falls to 74.
- **Reason codes** use only the model's own drivers (match evidence and time since the last
  match):
  - `PROVISIONAL_RATING` (n < 15) / `LIMITED_MATCH_HISTORY` (n < 30)
  - `LONG_INACTIVITY` (> 180 days) / `RECENT_MATCH_EVIDENCE` (≤ 60 days)
  - `RATING_WELL_ESTABLISHED` (score ≥ 90) / `HIGH_RATING_UNCERTAINTY` (score < 40)
  - `NO_RATED_MATCHES`
- **Explanation text:** fixed Turkish per level, plus "Neden:" for provisional or long
  inactivity. No LLM.
- **Why the score can drop although nothing went wrong:** time passes. The shadow RD grows
  every idle day.
- **Why a match can lower it:** it cannot. A match only shrinks the shadow RD. But a recent
  match after a long break still leaves it high, so `RECENT_MATCH_EVIDENCE` and a low level can
  appear together.

## What "confidence" is validated against

The true level is not observable, so the target is the **error of the rating as seen in the
player's future results**.
- **Snapshots:** taken every 30 days. Only matches before the snapshot day are known.
- **Frozen rating:** for the player's next ≤ 10 rated matches within 183 days, the rating is
  frozen at the snapshot: snapshot rating plus the production age drift, no match updates.
  The opponent's own pre-match rating is used.
- **Statistics per snapshot:**
  - S = Σ(won − E), the aggregate residual;
  - V = Σ E(1−E), the natural binomial variance;
  - J = Σ Q·E(1−E), the sensitivity to a rating error;
  - K = Σ(Q·E(1−E)·RD_opp)², the opponents' uncertainty.
- **Model:** if the rating error is N(0, σ²), then S ~ N(0, V + σ²J² + cK).
- **Scoring:**
  - Each model predicts σ.
  - It is scored by the Gaussian quasi-log-likelihood of S (**primary metric**).
  - The scale a (σ = a·RD) and c are fitted on the fit window only.
  - The moment estimate σ̂² = Σ(S² − V − cK)/ΣJ² per bucket gives calibration tables.
- **Leakage guards:**
  - Features use only matches before the snapshot day.
  - Ratings come from the exact production replay; an RD replayed from history matches the
    production RD on all 566,768 rows.
  - Embargo = horizon between splits, so target windows never overlap the next split.
  - Players are resampled as clusters in the bootstrap.
  - Snapshots without a future match are not labelled at all, so no one is marked "low
    confidence" for an unfinished window.
- **Splits:**

  | Split | Snapshot window | Purpose |
  |---|---|---|
  | Holdout | last 183 days | final test |
  | Validation | (L−549, L−366] | model selection |
  | Fit | ≤ L−732 | fitting the constants |

  Walk-forward: six 6-month windows.
- **Also checked:**
  - Target D: calibration of the production win probability by the favourite's confidence
    level, inside the same probability band.
  - Target A: log-loss by level (rolling forecast). Same picture as Target D.
- **Not used as targets:**
  - win rate;
  - future Elo (Target C is driven mechanically by the step size and the age model);
  - the current RD itself.

## Results (fresh data to 12 Dec 2026, exact birth dates as in production; `python3 work/backtest_confidence.py --ablation`)

| Model | a | NLL fit | NLL val | NLL holdout | Decision |
|---|---:|---:|---:|---:|---|
| C_const (σ constant) | — | 0.65426 | 0.59850 | 0.43141 | baseline |
| C00–C02 production RD (any monotone transform) | 1.052 | 0.64575 | 0.59100 | 0.42258 | replaced |
| C03 / C18 empirically calibrated RD | = C00 ranking | | | | no gain in ranking |
| **C04 shadow RD (eci-1)** | 0.861 | **0.63798** | **0.58629** | **0.41563** | **shipped** |
| C05–C16 shadow + one feature | | ≤ −0.0012 | ≥ −0.0000 | mixed | rejected |

C00–C02 and C03 rank players exactly as the RD does; they differ only in how the 0–100 scale
reads. That is a choice of scale, not a better model.

**Shadow minus production RD:**

| Window | ΔNLL | Clustered SE |
|---|---:|---:|
| Validation | −0.0047 | 0.0016 |
| Holdout | −0.0070 | 0.0018 |
| Walk-forward window 1 | −0.0068 | 0.0018 |
| Walk-forward window 2 | −0.0042 | 0.0014 |
| Walk-forward window 3 | −0.0048 | 0.0016 |
| Walk-forward window 4 | −0.0032 | 0.0022 |
| Walk-forward window 5 | −0.0058 | 0.0019 |
| Walk-forward window 6 | −0.0094 | 0.0021 |

The production RD beats a constant σ by −0.0071 … −0.0088 in every window, so the RD idea
itself is sound.

**Shadow constant search** (fit window, older data ending 28 Jun 2026; coordinate descent
over floor / cap / growth / start):

| Change | Effect |
|---|---|
| Cap 100 → 160+ | largest gain |
| Start 100 → 200 | 250+ worse on validation |
| Growth 4.8 → 6.0 | small gain |
| Floor 30–60 | no difference, so the production floor 60 is kept |

**Ablation** (Δ NLL vs shadow alone; fit / val / holdout):

| Feature | Fit | Val | Holdout | Note |
|---|---:|---:|---:|---|
| Career matches | −0.0003 | +0.0005 | +0.0005 | |
| Effective volume, 180-day half-life | −0.0008 | +0.0007 | −0.0003 | |
| Effective opponents, 365 days | −0.0012 | 0.0000 | −0.0010 | |
| Residual mean (last 10) | −0.0001 | 0.0000 | −0.0006 | |
| Residual variance | −0.0004 | +0.0003 | −0.0003 | |
| Rating-step SD | −0.0007 | +0.0006 | −0.0001 | |
| Idle | −0.0003 | 0.0000 | −0.0008 | |
| Matches in the last 90 days | −0.0002 | +0.0001 | −0.0003 | |
| Age | | ±0 | | earlier data run |
| Gender | | ±0 | | earlier data run |
| Retirement share | | ±0 | | earlier data run |
| Opponent RD | | ±0 | | earlier data run |
| Information (last 10) | | −0.0003 | ±0 | earlier data run |

Every feature helps the fit window. None helps validation beyond noise (SE ~0.0015), and
several hurt it: that is overfitting, or effects that are not stable over time. Opponent
diversity helped the holdout but not validation; it is a candidate for a later re-test, not
shipped.

**Calibration.**
- **Deciles:** strictly increasing in every split.
- **Ranking:** the predicted SD orders the measured SD correctly.
- **Absolute level:** the predicted SD is ~10–20% above the measured SD. The score is not
  presented as an interval, so this is accepted.
- **Target D (holdout matches):** when the favourite's level is "Çok düşük", favourites win
  9–22 points less than the Elo probability says. In every other level they win within
  −4 … +5 points of it. The confidence level separates where the Elo probability holds from
  where it does not.

**Segments** (val + holdout, predicted / measured SD):

| Segment | Predicted / measured SD |
|---|---|
| Erkek | 83 / 72 |
| Kadın | 83 / 70 |
| Rating < 1400 | 95 / 84 |
| Rating 1400–1700 | 86 / 71 |
| Rating 1700+ | 72 / 60 |
| Idle < 60 days | 75 / 64 |
| Idle 60–180 days | 92 / 77 |
| Idle 180+ days | 127 / 113 |

- No gender bias.
- Low-rated players really are less certain: they are newer and play less.
- An earlier run showed 9 yaş over-predicted (99 vs 77) and 8 yaş right. The age feature did
  not help validation, so it is documented, not corrected.

**Distribution** (active-365 ranked players, fresh build):

| Level | Share of players |
|---|---:|
| Çok yüksek | 4% |
| Yüksek | 13% |
| Orta | 19% |
| Düşük | 29% |
| Çok düşük | 35% |

- Half of the ranked players have fewer than 15 matches, so the low end is real uncertainty
  (measured SD ~110). The distribution was not reshaped.
- Mean score by gender: Erkek 51.5, Kadın 50.5.
- The score is absolute: it does not change when other players join.

**Example profiles** (real players, fresh build, anonymised):

| Profile | Elo | RD | Matches | Idle | Score | Level |
|---|---:|---:|---:|---:|---:|---|
| New player | 1220 | 90 | 1 | 11 d | 25 | Çok düşük, geçici |
| Frequently active | 2462 | 61 | 113 (40 since June) | 5 d | 98 | Çok yüksek |
| Experienced, back from a break | 2771 | 81 | 275 | 112 d | 63 | Orta |
| High RD, many matches | 2541 | 100 | 246 | 144 d | 36 | Çok düşük |
| Inactive | 3169 | 100 | 270 | 431 d | 26 | Çok düşük |
| High Elo, idle | 3128 | 100 | 148 | 223 d | 40 | Düşük |
| Low Elo, active | 1060 | 78 | 20 | 11 d | 66 | Orta |
| Low opponent diversity | 2459 | 93 | 162 | 29 d | 32 | Çok düşük (only 3 matches after a long break) |
| High opponent diversity | 1656 | 88 | 30 | 18 d | 44 | Düşük |

- Elo level does not set confidence: the low-Elo active player outranks the high-Elo idle one.
- Career volume alone does not either: the 275-match player after a 112-day break is only
  "Orta".

## Implementation

- **`build_ratings.py`:**
  - Keeps a `srd` dict next to `rd` and updates it with `elo_confidence.shadow_grow` /
    `shadow_after` from the same pre-match ratings.
  - Writes `player_ratings.elo_conf`.
  - Nothing else changes. Regression on two full databases (old vs new code, same build day):
    `player_ratings` (all old columns), `player_rating_history` and
    `matches.winner_rating/loser_rating` are identical, 0 differing rows.
  - Cost: build +0.9 s (12.2 → 13.1 s); DB +57 KB.
- **Web and D1:**
  - The column rides along in `player_ratings` to the web DBs (`DB_SCHEMA_VER` bumped) and to
    D1.
  - `sync_d1.py diff` now handles columns **appended** to a table: `ALTER TABLE … ADD COLUMN`,
    with old rows treated as NULL. Adding the column costs one UPDATE per rated player
    (~25k rows), not a full load.
- **UI:**
  - Profile score panel and Elo raporu header: "Reyting güveni 82/100 · Yüksek[ · geçici]".
  - The tooltip holds the definition, the level text and, as a diagnostic, the production
    "RD ±n".
  - The visible "±RD" next to the Elo was removed, so the page shows one uncertainty number,
    not two.
  - Unchanged: rankings, sorting, Analiz / Match Prediction confidence, the Oyuncum/Takip
    "güven" chips (`metrics.js conf`, a different concept: period-statistics reliability) and
    the compare text.
- **Not persisted:** level, provisional, reasons and version. They are derived at render time
  from `elo_conf`, `matches` and `last_match_date` (`metrics.js eloConf`, mirrored in Python
  and tested).
- **History:** no confidence history table.
  - Historical shadow RDs come back with an exact replay (`backtest_confidence.py`), so storing
    pre/post confidence per match (~600k rows) would only add payload and D1 writes.

## Limitations

- **Calibration:** absolute calibration of σ is ~10–20% high. Use the score as an ordinal
  reliability measure, not an interval.
- **Backtest inputs:**
  - The reported run used exact birth dates (decrypted into a temp folder, passed only to
    build_ratings, then deleted). Without `--birth-dates` the backtest falls back to years;
    the conclusions are the same.
  - Retirements are in the backtest targets (~1% of rows) because `player_rating_history`
    carries no result type.
- **Opponents:** they are not independent (shared network). The clustered bootstrap is by
  player only.
- **Newcomer bias:** newcomers are systematically under-rated by the production Elo
  (+27 … +44 Elo over their first 15 matches). The index flags them as provisional. Fixing the
  bias is an Elo model change (owner decision, `work/backtest.py`), out of scope here.
- **9 yaş:** confidence is a little pessimistic for 9 yaş. No feature fixed it out of sample.

## Rejected alternatives

| Alternative | Why rejected |
|---|---|
| Variance and linear transforms | They call σ ≈ 92 "Yüksek", exactly where favourites start to be overestimated |
| Precision transform | Puts 75% of active players in "Çok düşük" |
| Log transform | **Kept:** equal steps per relative error, matches the evidence thresholds |
| Weighted blends (50% RD + 20% matches + …) | Hand weights; the ablation shows the extra terms add no out-of-sample value |
| Runtime computation in the browser from the player's own history | Opponents' shadow RDs are unavailable there; a fixed-g approximation was off by 25 Elo at p99 |
| Recursive / network confidence | Not needed: opponents' uncertainty already enters through g(s_opp) and was tested |
| Tournament-opportunity or expected-activity decay; grace period; seasonal rate | Researched Dec 2026: no candidate beat calendar-day growth robustly (`docs/ELO_CONFIDENCE_ACTIVITY.md`) |

## Future work

- **Re-test candidates:** opponent diversity and age-group recalibration, once another
  6 months of data exist.
- **Low-confidence favourites:** they are overestimated by Analiz/Elo probabilities. A
  separate Match Prediction Confidence study could use the shadow RD. Out of scope: the owner
  keeps probabilities unchanged.
- **Newcomer start offset:** see the limitations.

## Reproduce

```bash
python3 work/backtest_confidence.py                 # model comparison, walk-forward, deciles, target D
python3 work/backtest_confidence.py --ablation      # + feature ablation
python3 work/backtest_confidence.py --grid          # re-search the shadow constants on the fit window
python3 -m unittest tests.test_elo_confidence -v    # from tests/: python3 -m unittest test_elo_confidence
```

Each run takes 3–10 minutes. It runs on a temporary copy of the DB; the source is opened
read-only.

## Candidate check · 17 December 2026

`python3 work/backtest_confidence.py --adaptive` selects the frozen candidate
on a temporary copy. The eci-1 score, constants, levels and display scaling remain
unchanged. In the year-only replay on 18,435 holdout snapshots, fitted diagnostic
quasi-NLL was .38016 for eci-1 vs .38251 rating RD. On validation it was .51845
vs .51837. The comparable legacy figures were .44279 vs .45057 on holdout.
The adaptive diagnostic scale fit .793 differs from legacy .872. Recheck
calibration under private replay before activation. No fitted scale was deployed.
The [opportunity analysis](ELO_CONFIDENCE_ACTIVITY.md) still gives no reason
to change the shadow index.

## Dominance research · negative result · 18 December 2026

**Keep eci-1 and its JavaScript mirror unchanged.** Easy wins contribute
little information because E(1−E) is small. Idle time can still increase RD.
A confidence level describes uncertainty in the rating. It does not rank
players by ability. The evidence does not support telling families that
dominant players have more accurate ratings than average.

### Replay of the 17 December report

We checked §2 of `kortex_analiz_raporu.md` against the original release
using the [private formula replay](ESTIMATED_ELO.md#historical-design).
The backtest sampled players every 30 days and used up to ten future
results within 183 days. Windows overlap, and the last windows have less
follow-up. We fitted a and c only on 207,604 earlier windows. The values
were .86069 and 1.21208 for legacy, .79204 and .77159 for adaptive.
The display constant stays .873.

The report's counts match when we include **one to ten** prior rated
matches strictly before the snapshot. Average max(E, 1−E) must reach .90.
This measures how strongly either side was favored. It says nothing about
the score margin. A win rate ≥90% defines dominant and ≤10% defines
loss-heavy. All remaining windows form the comparison group. Membership
can change between models. Career bands are separate, overlapping checks.

Predicted error is the root mean square of a × shadow RD weighted by J².
Estimated error uses `emp_sigma`, a residual-based estimate that includes
systematic bias. Bias is ΣS / ΣJ, positive when results exceed predictions.
All three are in Elo points. None measures an individual's true rating.

| Legacy, validation + holdout | Predicted | Estimated | Bias | Windows |
|---|---:|---:|---:|---:|
| Career wins <25% | 106.6 | 103.3 | +42.0 | 6,907 |
| Career wins 50% to <75% | 76.6 | 63.0 | +8.5 | 14,444 |
| Career wins ≥90% | 100.7 | 69.7 | +16.7 | 813 |
| Dominant | 83.4 | 63.5 | −1.2 | 549 |
| Loss-heavy | 131.1 | 102.3 | −3.5 | 718 |
| Other | 81.8 | 70.7 | +16.3 | 36,185 |

We pooled the two highest levels to cover all 549 legacy dominant windows
without exposing a small group. The report's displayed rows covered 545.

| Legacy dominant level | Predicted | Estimated | Windows |
|---|---:|---:|---:|
| High or very high | 64.4 | 49.6 | 92 |
| Moderate | 77.0 | 50.9 | 204 |
| Low | 91.1 | 52.6 | 221 |
| Very low | 123.6 | 177.4 | 32 |

### Adaptive segment check

| Adaptive sample | Group | Predicted | Estimated | Bias | Windows | Players |
|---|---|---:|---:|---:|---:|---:|
| Validation | Dominant | 76.5 | 72.5 | −16.5 | 293 | 104 |
| Validation | Loss-heavy | 128.5 | 77.6 | −2.6 | 450 | 165 |
| Holdout | Dominant | 79.6 | 83.1 | −51.3 | 359 | 131 |
| Holdout | Loss-heavy | 119.7 | 111.3 | +25.3 | 517 | 214 |
| Pooled | Dominant | 78.0 | 77.8 | −34.0 | 652 | 210 |
| Pooled | Loss-heavy | 124.0 | 96.8 | +11.9 | 967 | 362 |
| Pooled | Other | 75.5 | 69.6 | +7.5 | 35,833 | 5,630 |
| Pooled, ten prior required | Dominant | 77.3 | 77.5 | −35.6 | 648 | 208 |
| Pooled, ten prior required | Loss-heavy | 93.5 | 93.1 | +39.8 | 269 | 97 |

Requiring ten prior matches moves short histories into Other. This changes
the loss-heavy result substantially. The adaptive dominant group has close
agreement on error magnitude but a negative bias. Check that direction
again on fresh data before changing the model or its explanation.

Resampling players with all their windows together gave 95% intervals
for dominant minus other estimated error of [−35.5, +13.6] on legacy
and [−15.0, +27.9] on adaptive. Both include zero. The adaptive dominant
bias interval was [−53.1, −14.9]. These exploratory intervals use 2,000
draws, seed 20261217 and fixed fitted scales. They do not account for
shared opponents, repeated model selection or the reused holdout.

### Alternative information rules on legacy

Positive changes in Gaussian quasi-NLL mean worse fit to future residuals.
We replayed the floors and powers with shadow start/floor/cap/growth
200/60/250/6 and refitted a and c on the earlier sample for each rule.
Holdout standard errors use the backtest's player bootstrap. Dominant
error pairs and game-information ranges come from the supplied report (§2.3).
We did not independently rerun the game-information grid.

| Information rule, x = E(1−E) | Validation Δ | Holdout Δ ± SE | Dominant predicted / estimated |
|---|---:|---:|---:|
| eci-1, x | 0 | 0 | 83 / 64 |
| max(x, .03) | +.00012 | +.00029 ± .00011 | 82 / 63 |
| max(x, .05) | +.00025 | +.00053 ± .00019 | 81 / 63 |
| max(x, .08) | +.00054 | +.00093 ± .00032 | 78 / 63 |
| Floor .03 only on favorite wins | +.00012 | +.00028 ± .00011 | — |
| Floor .05 only on favorite wins | +.00025 | +.00052 ± .00019 | — |
| Floor .08 only on favorite wins | +.00053 | +.00091 ± .00032 | — |
| x^.75 | +.00022 | +.00032 ± .00029 | 81 / 63 |
| x^.50 | +.00112 | +.00154 ± .00061 | 77 / 61 |
| Match + λ × game information, λ ∈ {.05, .10, .20, .35} | +.00011 to +.00119 | +.00022 to +.00193 | 82 / 63 to 78 / 60 |
| Greater of match and λ × game information, λ ∈ {.10, .20, .35} | +.00009 to +.00080 | +.00028 to +.00143 | 82 to 78 predicted |

The favorite-win floors differed slightly from unconditional floors in
the replay. We used each side's opponent-adjusted expectation to identify
the favorite. Every tested alternative increased average loss in both
periods. Some differences were small relative to their uncertainty.
