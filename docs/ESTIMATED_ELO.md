# Estimated Elo and Combined Elo research · 18 December 2026

**Decision.** The [Combined Elo default](ELO_MODEL.md) uses the paired model
with the December 18 engine and independent eligibility. The findings below
record the experiments in chronological order. Recommendations reflect each
stage of the study.

**Individual estimate.** This remains research only. An individual correction improved average forecasts
by 0.45% in log loss on the reused historical test. It slightly worsened
forecasts in both periods for players with all ten matches scorable. Evidence
for dominant players and upward corrections remains inconclusive.

## What the estimate means

Given the current adaptive Elo and the last ten completed singles, what Elo
would best predict this player's next results against opponents kept at
their current ratings? The estimate can move in either direction. It targets
performance over a future window. It cannot establish a player's underlying
ability or prove that a current rating is wrong.

The baseline is the **private adaptive preview** at a common cutoff.
At the time of this experiment the site ran legacy Elo. The individual
estimate remains separate from the app, ECI, rankings, peer comparisons
and subsequent rating updates.

## Historical design

We used the original 17 December release
with exact dates confined to the existing rating formula. Rebuilding the
20 snapshots on an isolated copy took 191 seconds. All 6,161 eligible
ratings at the last cutoff matched the preview. The directory is historical
release data and may contain corrections unavailable at earlier cutoffs.

- Rebuild through each cutoff, starting 5 June 2017. Use displayed Elo
  projected to that day, falling back to last rated Elo when needed.
  Require at least one completion and a rated match within 365 days.
- Freeze all inputs. Take each player's first ten completed singles in the
  next 183 days, in canonical order. A missing or ineligible opponent consumes
  a slot. Retirements can affect prior Elo but never supply a target or a
  recent completion. No byes, walkovers, or doubles count.
- Fit on 16 non-overlapping windows through 11 June 2025. Of 211,298
  completed matches, 127,379 contributed 219,078 scorable player results.
  Validate on two 183-day windows from 12 June 2025 through 12 June 2026.
  Test on 13 June through 12 December 2026. The last origin has no outcomes.
- An individual forecast changes one side only. Both players can supply
  forecasts for the same match. A paired forecast changes both and counts
  the match once. A single correction trained for paired use performed badly
  when applied alone. We designed the individual fit after seeing that
  diagnostic. All comparisons are exploratory.
- This is a fixed-origin test. The main Elo backtest updates after every
  match. Its losses and this experiment's losses answer different questions.

| Period | Completed singles | Scored matches | Eligible player slots | Scored slots | Players |
|---|---:|---:|---:|---:|---:|
| Validation | 32,107 | 19,816 | 40,225 | 34,792 | 3,859 |
| Reused test | 18,351 | 12,000 | 23,619 | 20,712 | 3,512 |

## Individual model

[Implementation](../work/estimated_elo.py) uses ridge logistic regression
with a fixed log-odds offset of ln(10) × (player Elo − opponent Elo) / 190.
The penalty is 200 × squared coefficient norm / 2, including the intercept.
Convert the fitted correction to Elo by multiplying by 190 / ln(10).
Limit the result to ±75 Elo at inference. No test player hit that limit.

Features use only prior results. Each residual is win indicator minus the
pre-match probability p. Short histories use available matches without
rescaling. Margin sums actual game share minus expected game share from
the same Elo gap with scale 400. Missing scores contribute zero. This is
a heuristic for expected margin.

| Input | Fitted Elo per unit |
|---|---:|
| Intercept | −5.27 |
| (Current Elo − 1800) / 400 | −5.46 |
| ln(1 + idle days / 30) | −5.96 |
| ln(1 + completed matches / 10) | +3.23 |
| Sum of residuals / 2 | −26.71 |
| Sum of margin surprises | +15.78 |
| (Residuals in latest five − preceding five) / 2 | −2.08 |
| Sum of residuals when p < .50 | +1.44 |
| Sum of residuals when p ≥ .90 | −6.83 |

The rating already incorporates the past results. The negative weight on
recent overperformance partly reverses those updates after accounting for
margins and other inputs. Correlated features make individual coefficients
hard to interpret. A winning streak can receive a downward adjustment.
Treat the sign as a forecast, never as a reward or penalty.

## Results

Lower loss is better. The rating-only comparator fits just an intercept and
current rating for the individual forecast. Intervals use 2,000 paired
resamples of whole ordinal weeks, seed 20261217. Differences compare the
full estimate with frozen adaptive Elo.

| Individual forecasts | Slots | Current | Rating only | Estimated | Δ loss [95% interval] |
|---|---:|---:|---:|---:|---|
| Validation | 34,792 | .424472 | .423970 | .422747 | −.001725 [−.002371, −.001171] |
| Reused test | 20,712 | .426815 | .426187 | .424912 | −.001903 [−.002947, −.001135] |
| Test, positions 1–5 | 13,180 | .407521 | .406515 | .405097 | −.002424 [−.004416, −.001358] |
| Test, positions 6–10 | 7,532 | .460577 | .460610 | .459586 | −.000991 [−.002547, +.000401] |
| Test, all ten scorable | 6,860 | .429074 | .430726 | .430040 | +.000965 [−.000302, +.002567] |
| Test, adjusted up | 6,279 | .424368 | .424985 | .423700 | −.000668 [−.001584, +.000686] |
| Test, adjusted down | 14,433 | .427879 | .426710 | .425440 | −.002440 [−.003934, −.001406] |
| Test, dominant | 414 | .289414 | .286368 | .285781 | −.003633 [−.009462, +.000948] |
| Test, Elo ≥2600 | 425 | .397040 | .396031 | .393617 | −.003423 [−.010675, +.001294] |

Test Brier improved from .137943 to .137300. Resampling by player gave
an overall loss interval of [−.002912, −.000890]. The 686 players with
all ten outcomes scorable saw a small deterioration. Validation also
worsened for this group (+.000967). Full follow-up depends on later
participation and opponent coverage. It cannot be a forecast input.

Dominant here requires ten prior completions, at least nine wins and mean
**own** win probability ≥.90. The [ECI study](ELO_CONFIDENCE.md#adaptive-segment-check)
used a different definition. Only 52 dominant players contributed test
results. Their player-resampled interval was [−.008530, +.001256].
The high-rating check covered 69 players. Neither subgroup justifies
an individual claim. Intervals omit training uncertainty and model selection.

For comparison, the paired fit improved test loss from .430140 to .423855
across 12,000 matches. Simply recalibrating rating gaps gave .426222.
Applying only one side of that paired fit worsened loss from .426815 to
.437015. Only differences between players identify the paired model.
Use the individual fit for research on a standalone estimate.

## Reproduce

Run from the repository root with a clean source database. The program
opens the source read-only and rebuilds inside a temporary directory.
It prints aggregates. Without the authorized private input, the existing
formula falls back to years and the results will differ.

```sh
python3 work/estimated_elo.py --db outputs/tennos.db
python3 -m unittest discover -s tests -p 'test_estimated_elo.py'
```

The frozen individual coefficients are available as `ESTIMATED_V1` for
offline use. This synthetic example needs no database.

```python
from work import estimated_elo  # with PYTHONPATH=work

history = ((1, .90, .95),) * 10
player = estimated_elo.State(elo=1800, idle=0, count=10, recent=history)
assert round(estimated_elo.ESTIMATED_V1.estimate(player)) == 1810
```

Keep coefficients fixed for a genuinely new evaluation. Report full-ten
coverage, predictive performance by direction and dominant-player results
before considering a user-facing estimate.

## Match-by-match backtest · 18 December 2026

This test compares forecasts immediately before every dated, completed
singles match in the original Adaptive Elo evaluation. The correction is
recomputed after each result. The next match always starts from the
adaptive engine's own updated state. The experiment never feeds an
estimate back into Elo, confidence or the age adjustment.

The [rolling backtest](../work/backtest_estimated_elo.py) captures both
unrounded pre-match ratings while rebuilding a private copy through
12 December 2026. Both predictions use the same four-decimal probability
precision. We check every baseline forecast against the stored history.
A player's features use prior completed results, prior probabilities, and
prior game shares. Earlier matches on the same day count in canonical
order. A retirement updates Elo and the last rated date but contributes
no target or completed-match residual. Byes, walkovers and doubles are out.

The coefficients were fixed using the original 16 training windows ending
11 June 2025. We reproduced the original individual coefficients exactly.
Training still targets a fixed 183-day window. Only the evaluation clock
changes. Validation here starts 13 June 2025 to match the original 365-day
Adaptive Elo test. The reused test spans 13 June through 12 December 2026.
Future directory corrections may still affect the historical rating inputs.

Each side needs a previous completion and a rated match in the preceding
365 days, including earlier matches that day. Otherwise the correction for
that side is zero. This preserves the full sample of 18,351 matches.
Both players qualified in 17,121 matches, one in 1,084 and neither in 146.

- **Individual v1 on both sides** compares the two standalone estimates.
  This tests what would happen if both displayed estimates were used
  for a match probability. It differs from the model's training objective.
- **Paired model** applies the separately fitted paired corrections.
  This is the model behind the previous 1.46% fixed-origin improvement.
- **One side only** scores each match twice, once per focal player,
  against an unchanged opponent. Both orientations get equal weight.

The [original scoring functions](../work/review_ratings.py) calculate
log loss, Brier score, accuracy and expected calibration error (ECE).
Accuracy counts ties as half correct. ECE uses ten favorite-probability
bins. The 95% intervals resample whole weeks 2,500 times in pairs, with
seed 20261217. There were 43 validation and 24 test weeks with outcomes.
Intervals exclude model selection and fitting uncertainty.

### Rolling results without probability scaling

| Method | Validation loss | Holdout loss | Holdout Brier | Accuracy | ECE | Δ loss vs Adaptive [95%] |
|---|---:|---:|---:|---:|---:|---|
| Adaptive | .388610 | .384748 | .124287 | 81.83% | .005222 | — |
| Individual v1 on both sides | .386614 | .382151 | .123236 | 82.09% | .010403 | −.002598 [−.003505, −.001839] |
| Paired model | .387033 | .382618 | .122781 | 82.17% | .023610 | −.002131 [−.004451, −.000156] |
| One side only | .387860 | .383726 | .123869 | 81.99% | .007787 | −.001022 [−.001454, −.000643] |

The standalone correction on both sides reduced holdout loss by 0.68%.
The gain appeared in all seven calendar months, including partial June
and December. Its calibration error almost doubled. With at least ten
prior completions on each side (11,497 matches), loss moved from .394686
to .392131. In 603 matches involving at least one dominant player it
moved from .277366 to .274643. The latter difference has a wide interval
[−.008359, +.001441]. It cannot establish a gain for that group.

### Same scaling protocol as the December 18 parameter experiments

The [parameter study](ELO_MODEL.md#december-18-parameter-study) fits one
multiplier T per model to minimize validation log loss. Apply
sigmoid(T × logit(p)) after clipping the stored probability to
[.000000001, .999999999]. Keep the update formula unchanged. Estimated
Elo was tested with this protocol after reviewing the raw results.
The supplied analysis uses 2,000 weekly draws for these comparisons.

| Method | T | Scaled validation loss | Scaled holdout loss | Holdout ECE |
|---|---:|---:|---:|---:|
| Adaptive | 1.034445 | .388475 | .384637 | .007334 |
| December 18 combined candidate | 1.077076 | .386715 | .382651 | .005447 |
| Individual v1 on both sides | 1.055176 | .386276 | .381824 | .008398 |
| Paired model | 1.172967 | .384154 | .379637 | .008120 |

The paired estimate led the combined candidate by .003014 on average
[.001260, .004726]. Its lead was much smaller when both players qualified.
The individual correction's difference from the combined candidate was
−.000827 [−.001945, +.000274].

| Holdout subset | Matches | Combined | Individual v1 | Paired | Paired minus combined [95%] |
|---|---:|---:|---:|---:|---|
| Both eligible | 17,121 | .378452 | .377113 | .377298 | −.001154 [−.002485, +.000079] |
| Only one eligible | 1,084 | .403018 | .409937 | .368275 | −.034743 [−.052992, −.015902] |
| Neither eligible | 146 | .723820 | .725509 | .738272 | +.014452 [.003741, .026597] |
| Both with 10+ completions | 11,497 | .392300 | .391731 | .391939 | −.000360 [−.002247, +.001225] |
| Either dominant | 603 | .275023 | .276673 | .279757 | +.004733 [−.000234, +.010456] |

The paired fit learned differences between two eligible players. If only
one qualifies, the choice of zero adjustment for the other side makes the
training mean important. This use falls outside the paired training design.
Those 1,084 matches contributed about 68% of the overall lead. Even with
neither player eligible, different probability multipliers affect the scores.

**Sensitivity check.** Require two eligible players before applying either
adjustment. A single multiplier fitted across the entire validation period
gave paired loss .382501 and ECE .006202. The difference from the combined
candidate was −.000149 [−.001312, +.000995]. Keeping the original Adaptive
probabilities untouched in fallback matches and scaling only eligible
matches gave .381656 [difference −.000994, interval −.002210 to +.000204].
The equivalent individual v1 losses were .381751 and .381508. We examined
these policies after seeing the subgroup results.

Keep the experiments separate. Freeze newcomer handling and the probability
multiplier before measuring a fresh period. No model or workflow activation
follows from these results.

```sh
python3 work/backtest_estimated_elo.py --db outputs/tennos.db
python3 -m unittest discover -s tests -p 'test_backtest_estimated_elo.py'
```

## Combined experiment · 18 December 2026

**The two changes helped together on the historical replay.** Adding the
paired Estimated Elo correction to the December 18 engine produced the
lowest loss. Its largest gains involved players without a usable history.
When we kept the original core prediction in those matches, the two
corrections performed almost identically. Both still beat the core alone.

### Design and controls

We reused the same 32,042 validation and 18,351 test matches as the
rolling comparison. The December 18 engine uses breakpoint 12.5, game
share .80 and margin coefficient .20. Both engines reproduced their
previous raw losses exactly. We used the original private formula input
verified against its archived digest. The latest daily asset had changed.

We froze the individual and paired coefficients trained on Adaptive Elo.
Each replay built features from that engine's own prior ratings, results
and unscaled expectations. Corrections changed only forecasts. We fitted
one probability multiplier T per method using validation only. Intervals
below use 2,500 paired resamples of the 24 test weeks. No testing results
went into T. Prior comparisons reused these outcomes, so model selection
remains a source of optimism.

| Engine and forecast | Raw test loss | T | Scaled test loss | Brier | Accuracy | ECE |
|---|---:|---:|---:|---:|---:|---:|
| Adaptive | .384748 | 1.034445 | .384637 | .124296 | 81.83% | .007334 |
| Adaptive + individual | .382151 | 1.055176 | .381824 | .123219 | 82.09% | .008398 |
| Adaptive + paired | .382618 | 1.172967 | .379637 | .122248 | 82.17% | .008120 |
| December 18 | .383262 | 1.077076 | .382651 | .123503 | 81.92% | .005447 |
| December 18 + individual | .380845 | 1.097830 | .379836 | .122432 | 82.18% | .008018 |
| December 18 + paired | .382265 | 1.217715 | .377749 | .121475 | 82.22% | .007664 |

The table adjusts each eligible player independently, with zero adjustment
for an ineligible side. Both combined forecasts improved on the December 18
core in every test month. The paired combination reduced loss by .004902
[.003318, .006549] against that core and .001888 [.001042, .002801]
against Adaptive with the same correction. The corresponding individual
reductions were .002815 [.002028, .003651] and .001988 [.001150, .002871].

**How much came from scaling?** Keeping the December 18 core's original
T unchanged gave .379875 for the individual correction and .379563 for
the paired correction. Refitting T especially helped the paired version.
The core alone still had the smallest calibration error of the three.

### Coverage and fallback

| Test subset | Matches | December 18 | With individual | With paired |
|---|---:|---:|---:|---:|
| Both eligible | 17,121 | .378452 | .375261 | .375382 |
| One eligible | 1,084 | .403018 | .405484 | .366509 |
| Neither eligible | 146 | .723820 | .725935 | .738753 |
| Both with 10+ prior completions | 11,497 | .392300 | .389479 | .389695 |
| Either dominant under December 18 ratings | 545 | .283778 | .282913 | .286000 |

Dominant membership depends on the engine's prior probabilities. Both
correction intervals for this group include zero. The one-eligible subset
contributed 44% of the paired improvement. That use is outside the paired
fit's training conditions. Scaling also changes forecasts with no eligible
players, even when both adjustments are zero.

We tested two ways to require eligibility on both sides. Each row below
includes the entire holdout. The last column shows loss differences against
the scaled December 18 core.

| Correction | Rule for the 1,230 fallback matches | Loss | ECE | Δ loss [95%] |
|---|---|---:|---:|---|
| Individual | Core ratings, shared refitted T | .379749 | .007549 | −.002901 [−.003718, −.002112] |
| Paired | Core ratings, shared refitted T | .380400 | .007943 | −.002251 [−.003087, −.001470] |
| Individual | Preserve core probability | .379644 | .007706 | −.003007 [−.003821, −.002186] |
| Paired | Preserve core probability | .379722 | .006621 | −.002928 [−.003803, −.002134] |

For the last two rows, fit T on eligible validation matches only and use
the original calibrated core prediction elsewhere. Both improved on the
core in every test month. Their loss difference was only .000078. The
paired version had better calibration. It is a candidate for prospective
testing with this fallback rule. No activation is implied.

```sh
python3 work/backtest_estimated_elo.py --db outputs/tennos.db --combined
```

## All periods · 2016–2026

[Interactive comparison](implementation/estimated-elo-history.html) ·
[Full replay CSV](implementation/estimated-elo-full.csv) ·
[Annual refits CSV](implementation/estimated-elo-forward.csv)

The [all-period replay](../work/backtest_estimated_history.py) starts with
the first dated result in the original release and ends on 12 December
2026. We froze the core settings, correction coefficients and probability
multipliers from the combined experiment above. The main sample includes
296,822 completed singles. The source also has 308 completed rows missing
player links. They cannot be scored. The 3,295 linked retirements update
ratings and appear separately in the full CSV. Including retirements gives
300,117 rated events and .401187 combined loss. Byes, walkovers and other
unplayed or unresolved entries provide no prediction target.

### Frozen replay

| Measure | Adaptive | Dec 18 core | Combined | Conservative fallback |
|---|---:|---:|---:|---:|
| Log loss | .404681 | .401552 | .397760 | .399180 |
| Brier | .131781 | .130554 | .129033 | .129768 |
| Accuracy | 80.65% | 80.86% | 81.08% | 80.91% |
| Calibration error | .003533 | .002754 | .003125 | .002797 |

The combined model beat the December 18 core in 11/11 years, 41/43 active
quarters and 116/127 active months. The conservative fallback beat the core
in 11 years, 42 quarters and 118 months. No eligible matches fell in April
2016 or April–July 2020. Excluding 2016 gives 275,288 matches and .390296
combined loss against .394102 for the core. Earlier periods include training
and validation matches. These figures describe a retrospective replay.

### Annual refits

For each test year Y from 2019 through 2026, we trained a new paired
correction using only 183-day training windows that ended before Y−1.
We calibrated each model on calendar year Y−1, then froze it throughout Y.
The first fold used one prior training window and the last used 15.
Fixed core settings, feature design and historical directory corrections
still benefit from hindsight. This check does not replace a prospective test.

| Measure | Adaptive | Dec 18 core | Combined | Conservative fallback |
|---|---:|---:|---:|---:|
| Log loss | .388406 | .386343 | .383769 | .384773 |
| Brier | .125873 | .125041 | .123973 | .124462 |
| Accuracy | 81.62% | 81.78% | 81.90% | 81.81% |
| Calibration error | .002798 | .002794 | .001562 | .003104 |

On 205,997 completed matches the combined forecast beat the core in
7/8 years, 27/31 quarters and 75/92 months. The exception was 2019
(.386631 versus .386335). Mean loss fell by .002574 with a 95% paired
weekly interval for the reduction of [.002105, .003030]. Six of eight
yearly intervals excluded zero. Intervals use 2,500 weekly resamples
and omit parameter selection and fitting uncertainty.

In the annual check, 190,724 matches had two eligible players. Combined
loss was .379278 versus .380900 for the core. In 12,301 matches with only
one eligible player, loss was .386044 versus .405408. In the remaining
2,972 matches neither player qualified. The probability multiplier alone
increased loss from .656696 to .662579. The conservative version keeps
the original core forecast whenever either player lacks enough history.

The CSVs use `core` for the December 18 rating engine, `paired` for the
lowest-loss combination and `fallback` for the version requiring two
eligible players. Each period pools its own matches. Rows for calendar
periods, coverage, and study splits overlap. Deltas subtract the calibrated
core loss. The annual report omits individual estimates.

```sh
python3 work/backtest_estimated_history.py --db outputs/tennos.db --fixed full.csv --forward forward.csv
```

Use new output paths. Without the archived private formula input, the
replay uses birth years and gives different scores.
