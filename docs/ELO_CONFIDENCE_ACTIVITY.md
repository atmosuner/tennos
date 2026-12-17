# Elo confidence: tournament opportunity and expected match activity (research, Dec 2026)

**Question.** Should the Elo confidence index (`docs/ELO_CONFIDENCE.md`, eci-1) lose
confidence more slowly when no relevant tournament was available, and faster when a player
misses tournaments they would normally play?

**Answer.** No.

- eci-1 stays unchanged: calendar-day growth, `SH_GROWTH = 6.0`.
- Tested as uncertainty sources, neither tournament opportunities nor Expected Match Activity
  (EMA) improves the index.
- The controlled comparison points the other way. At the same gap length, players who missed
  many eligible tournaments, or who were expected to play a lot, have slightly *more* reliable
  ratings than eci-1 predicts.
- Rating error grows with calendar time, including tournament-free periods.

Nothing was implemented: no code, constant, UI or data changes. This document records the
negative result, the EMA model built along the way, and how to reproduce both.

Contents:

- [Scope](#scope)
- [A. Current mechanism (baseline)](#a-current-mechanism-baseline)
- [B. Tournament availability (realized calendar)](#b-tournament-availability-realized-calendar)
- [C. Expected Match Activity](#c-expected-match-activity)
- [D. Confidence model comparison](#d-confidence-model-comparison)
- [E. Feature contribution and redundancy](#e-feature-contribution-and-redundancy)
- [F. Controlled return-from-inactivity comparisons](#f-controlled-return-from-inactivity-comparisons)
- [Segments (best finalists vs eci-1)](#segments-best-finalists-vs-eci-1)
- [Decay simulations](#decay-simulations)
- [G. Final formula](#g-final-formula)
- [H. Example profiles (anonymized, last snapshot)](#h-example-profiles-anonymized-last-snapshot)
- [I. Implementation summary](#i-implementation-summary)
- [J. Decision log](#j-decision-log)
- [Watch list (re-test with more data)](#watch-list-re-test-with-more-data)
- [Reproduce](#reproduce)

## Scope

**Not changed:**

- production Elo, production RD, initialization, age drift and play-up;
- ranks, win probabilities and Analiz;
- the `research/elo-backtest` branch.

**Data:**

- Local SQLite only: the release `tennos.db` of 12 Dec 2026, on a temp copy. No D1 or Workers
  queries.
- No external ratings.
- The research replay uses `players.birth_year` (year-only ages). The eci-1 study showed that
  exact birth dates give the same conclusions.

**Disclosure:**

- The validation and holdout windows are the same ones the eci-1 study used, so they are not
  fully unseen.
- Every candidate here is a small change against eci-1, compared on the same observations.

## A. Current mechanism (baseline)

Shadow RD between matches:

`s² ← min(250, √(s² + 6.0² · idle_days))²`

After each match, eci-1 applies the Glicko-1 shrink, floored at 60.

Confidence score:

`score = 100 · ln(200/s) / ln(200/60)`

The baseline was reproduced from scratch:

| | Validation NLL | Holdout NLL |
|---|---:|---:|
| Reproduced | 0.5688 | 0.4300 |
| Earlier run | 0.5686 | 0.4301 |

**Limitation that motivated this study:** decay is identical in a tournament-free winter and in
a dense autumn.

## B. Tournament availability (realized calendar)

**Calendar source**

- Built from the local DB: an "event" is a (tournament, age group, gender) with at least one
  match row.
- Categories counted are the klasman ones: Haftasonu A/B/2X4, Kategori 1/2, Türkiye
  Şampiyonası, MTB, Super, Milli Takım Belirleme. The total is 6,150 events in 2,263
  tournaments.
- This is a **realized opportunity proxy**, not the historical scheduled calendar:
  - cancelled tournaments never appear;
  - events with no entrants from a category are invisible.
- `calendar_2027.json` (the 2027 draft) has no history, so it cannot be backtested.

**Availability**

Weeks with at least one event of that age group and gender, per year:

| Year | 12E | 12K | 10E | 14E | 9E | 8E | Any klasman |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2018 | 35 | 36 | 35 | 39 | 30 | – | 50 |
| 2019 | 34 | 36 | 32 | 32 | 29 | – | 44 |
| 2020 | 17 | 17 | 17 | 15 | 4 | – | 19 |
| 2021 | 18 | 17 | 12 | 15 | 12 | – | 22 |
| 2022 | 23 | 25 | 18 | 20 | 18 | – | 38 |
| 2023 | 23 | 24 | 22 | 21 | 22 | 22 | 40 |
| 2024 | 22 | 23 | 19 | 25 | 19 | 19 | 41 |
| 2025 | 27 | 27 | 16 | 22 | 16 | 16 | 37 |
| 2026 | 19 | 21 | 17 | 23 | 17 | 17 | 32 |

Share of weeks with a 12 yaş Erkek event, by month (2019–2026):

| Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 23% | 36% | 38% | 43% | 51% | 50% | 47% | 63% | 44% | 51% | 55% | 21% |

- **Winter break:** every season has one, 6–8 weeks from late Nov / early Dec to mid or late
  January. The COVID gap from Mar 2020 lasted 161 days.
- **Overlap:** 201 of the 268 weeks with a 12E event had more than one eligible event (several
  cities). Opportunities are therefore counted per **week**, not per tournament. A
  multi-day event counts once, in its start week.
- **Matches per entrant:** population means from fit-period events only are 2.7–3.6 for
  Haftasonu and 2.0–4.2 for K1/K2/Super, depending on age (consolation draws in younger
  categories).
- **Completeness:** a city is present for every event. A gap's opportunity features are marked
  unavailable when the player's gender or age group is unknown. That happened in none of the
  gaps of 28 days or more, so the fallback (calendar-only growth) was never exercised.

## C. Expected Match Activity

**Unit of analysis**

- An (active player, eligible week): the player entered at least one event in the past 365
  days.
- Eligible weeks have an event of the player's gender in their natural age group or an age
  group they played in the past 365 days (play-up).
- Label: entered that week.
- All features are dated on or before the snapshot.
- 1.05M rows. Fit on D ≤ L−732, select on validation, report holdout.

| Participation model | Validation log-loss / Brier | Holdout log-loss / Brier |
|---|---:|---:|
| P0 population rate | 0.4224 / 0.1264 | 0.4132 / 0.1229 |
| P1 raw player rate | 0.3761 / 0.1152 | 0.3702 / 0.1126 |
| P2 empirical-Bayes rate (k + 5·p0)/(n + 5) | 0.3764 / 0.1150 | 0.3691 / 0.1118 |
| **P3 logistic** | **0.3262 / 0.1013** | **0.3262 / 0.1003** |
| P4 = P3 + winter dummy | 0.3263 / 0.1014 | 0.3262 / 0.1003 |

**P3 coefficients**

| Term | Coefficient |
|---|---:|
| Intercept | −1.202 |
| logit(EB rate) | 0.716 |
| Event in a city the player visited in the past year | 2.271 |
| K-tier | 0.150 |
| Super | 0.114 |
| log1p(eligible weeks) | −0.288 |

- **Calibration:** holdout deciles agree within 3 points (0.02 → 0.44 predicted, 0.02 → 0.45
  observed).
- **Geography:** the only geographic input is the player's own observed travel. There are no
  demographic assumptions.

**Expected rated matches**

`EMA = Σ_weeks P3 · matches-per-entry(tier, age)`

| Count model, holdout | 30 d MAE | 30 d Poisson dev | 90 d MAE | 90 d Poisson dev |
|---|---:|---:|---:|---:|
| Population mean | 1.257 | 2.583 | 2.601 | 4.456 |
| Last-365 rated matches, scaled | 1.012 | 2.126 | 1.942 | 3.266 |
| **EMA** | **0.972** | **2.053** | **1.893** | **2.975** |

- **Interval coverage:** the nominal-90% interval for 90-day counts covers 92.1%.
- **Cold start:** with ≤ 2 entries in the past year, EMA's 90-day MAE is 1.26, against 1.25
  for the scaled history. EMA falls back to the population prior through the EB rate.
- **Matches per entry:** a population constant, not player-specific advancement, so strong
  players are not treated as "more active" because they reach finals.

**Verdict:** EMA is a good activity model, but a better activity model does not make a better
confidence model (section D).

## D. Confidence model comparison

**Method**

Each candidate changes only the shadow-RD growth over a gap. Everything else in eci-1 is kept:
start 200, floor 60, cap 250, the shrink, and the score transform.

Gap features:

- they use only the weeks strictly between the bracketing matches' weeks, so the tournament
  being played is never "missed";
- player history is taken as of the gap start.

Fitting and evaluation:

- Growth parameters are fitted on the fit split; the best fit wins. The variance scale `a` and
  the opponent term are refit for every candidate.
- Primary target: the eci-1 snapshot target, the next ≤ 10 matches within 183 days with the
  rating frozen.
- Return target (13.1): the first k matches after a gap of 28 days or more, with the pre-break
  rating frozen.
- Lower NLL is better.

| Model | Best fit params | Validation | Holdout | Return k=3 (val / holdout) | Decision |
|---|---|---:|---:|---:|---|
| **C00 eci-1** | G=6 | **0.56880** | **0.42997** | 0.04635 / 0.11071 | **kept** |
| C01 calendar, refit | G=6.5 | 0.56859 | 0.42961 | 0.04626 / 0.11049 | noise, 3/6 walk-forward |
| C02 nonlinear `G²·30·(dt/30)^k` | G=5, k=1.2 | 0.56841 | 0.42861 | 0.04636 / 0.10983 | validation not significant |
| C03 grace period | G=8, N=42 d | 0.56883 | 0.42837 | 0.04685 / 0.10906 | 2/6 walk-forward |
| C04 opportunities only | T=20 | 0.56951 | 0.43124 | 0.04608 / 0.11094 | worse |
| C05 calendar + national opps | G=5, T=5 | 0.56935 | 0.43079 | 0.04662 / 0.11115 | worse |
| C06 calendar + natural-age opps | G=5, T=10 | 0.56908 | 0.43022 | 0.04642 / 0.11079 | worse |
| C07 calendar + age/gender/play-up opps | G=5, T=10 | 0.56886 | 0.43015 | 0.04625 / 0.11074 | no gain |
| C08 calendar + geo-weighted opps | G=5, T=10, λ=0.5 | 0.56911 | 0.43040 | 0.04637 / 0.11091 | worse |
| C09 calendar + expected entries | G=5, T=10 | 0.56951 | 0.43107 | 0.04665 / 0.11131 | worse |
| C10 EMA only | T=16 | 0.57484 | 0.43902 | 0.04860 / 0.11495 | much worse |
| C11 calendar + EMA deficit | G=5.5, T=4 | 0.56910 | 0.43045 | 0.04647 / 0.11098 | worse |
| C12 calendar + standardized deficit | G=5.5, T=8 | 0.56912 | 0.43048 | 0.04648 / 0.11100 | worse |
| C13 calendar + opps + EMA | G=5, T₁=5, T₂=4 | 0.56932 | 0.43083 | 0.04654 / 0.11116 | worse |
| C14 opportunity-density multiplier | G=6, ρ=+0.25 | 0.56863 | 0.42969 | 0.04613 / 0.11046 | too small, validation not significant |
| C15 EMA-density multiplier | G=6, ρ=+0.25 | 0.56916 | 0.43035 | 0.04631 / 0.11078 | worse |
| C16 seasonal: own Dec–Jan rate | G=6, G_s=8 | 0.56813 | 0.42928 | 0.04594 / 0.11034 | unstable (3/6) |
| C17 age-dependent rate | G=5.5, η=−0.3 | 0.56908 | 0.42904 | 0.04612 / 0.11015 | validation worse |
| C20 scarcity multiplier (data-suggested) | G=6, ρ=−0.15 | 0.56896 | 0.43027 | 0.04652 / 0.11090 | no gain |
| C21 low-activity multiplier | G=6, ρ=−0.1 | 0.56877 | 0.42994 | 0.04642 / 0.11074 | ≈ C00 |
| C22 category-change jump | G=6, J=40 | 0.56838 | 0.42972 | 0.04613 / 0.11059 | unstable (3/6) |
| C23 seasonal + category jump | G=6, G_s=6, J=40 | 0.56838 | 0.42972 | 0.04613 / 0.11059 | = C22 |

C18 (regularized combined) and C19 (hybrid) were not built: no component passed on its own,
so there was nothing to combine.

**Finalists vs C00**

The NLL change is shown ± a player-clustered bootstrap SE. Walk-forward uses six 183-day
windows, with `a` and `c` refit on data that ends one horizon before each window. For scale,
the eci-1 shadow RD gained −0.0047 (validation) and −0.0070 (holdout) over the production RD.

| Model | Validation | Holdout | Return k=1/3/5/10 (holdout) | Walk-forward better |
|---|---:|---:|---|---:|
| C01 | −0.00021 ± 0.00017 | −0.00036 ± 0.00017 | −0.0001 / −0.0002 / +0.0000 / +0.0003 | 3/6 |
| C02 | −0.00039 ± 0.00065 | −0.00136 ± 0.00067 | −0.0004 / −0.0009 / −0.0009 / −0.0012 | 5/6 |
| C03 | +0.00003 ± 0.00138 | −0.00160 ± 0.00132 | −0.0008 / −0.0017 / −0.0018 / −0.0003 | 2/6 |
| C07 | +0.00006 ± 0.00025 | +0.00018 ± 0.00022 | +0.0001 / +0.0000 / −0.0002 / −0.0006 | 4/6 |
| C11 | +0.00030 ± 0.00018 | +0.00047 ± 0.00017 | +0.0001 / +0.0003 / +0.0000 / −0.0001 | 3/6 |
| C14 | −0.00017 ± 0.00015 | −0.00029 ± 0.00014 | −0.0000 / −0.0003 / −0.0003 / −0.0006 | 6/6 |
| C16 | −0.00067 ± 0.00016 | −0.00069 ± 0.00017 | −0.0001 / −0.0004 / −0.0004 / −0.0001 | 3/6 |
| C17 | +0.00029 ± 0.00040 | −0.00094 ± 0.00043 | −0.0001 / −0.0006 / −0.0002 / −0.0008 | 4/6 |
| C21 | −0.00003 ± 0.00016 | −0.00004 ± 0.00011 | ≈ 0 | 3/6 |
| C22 | −0.00042 ± 0.00013 | −0.00026 ± 0.00011 | −0.0001 / −0.0001 / −0.0002 / +0.0001 | 3/6 |

**Adoption rule** (fixed before looking at the holdout): a change is adopted only if all three
hold:

- validation improves by at least 2 SE;
- the holdout agrees;
- at least 5 of the 6 walk-forward windows improve.

No candidate passes:

- **C14** passes walk-forward (6/6), but its validation gain is 1.1 SE and it is worth about 3%
  of what the shadow RD gained. It would add a calendar dependency to every daily refresh for
  that.
- **C16 and C22** pass on validation and holdout but split 3/6 in walk-forward. Their best
  fit-split parameter is the smallest effect in the grid, and the effect grows only in recent
  years. That is non-stationary, not a stable rule.

## E. Feature contribution and redundancy

Pearson correlation with calendar days, over 97,365 gaps of 28 days or more:

| Feature | Correlation with calendar days |
|---|---:|
| Any-klasman weeks | 0.90 |
| Eligible weeks (age, gender, play-up) | 0.83 |
| Natural-age weeks | 0.78 |
| Dec–Jan days | 0.73 |
| Weeks in visited cities | 0.50 |
| EMA | 0.50 |
| Expected entries | 0.47 |
| Standardized deficit | 0.43 |

- EMA and expected entries correlate at 0.98, so they are the same signal.
- VIF within {days, eligible weeks, EMA, Dec–Jan days}: 4.9 / 4.3 / 1.8 / 2.2.

| Feature | Incremental value (validation) | Redundancy | Statistical confidence | Included |
|---|---|---|---|---|
| Calendar days | baseline | – | – | yes (eci-1) |
| Eligible opportunities (additive) | +0.00006 (worse) | r = 0.83 with days | none | no |
| Opportunity density (multiplicative, C14) | −0.00017 | moderate | 1.1 SE | no |
| EMA deficit (C11) | +0.00030 (worse) | r = 0.98 with expected entries | worse at 1.7 SE | no |
| Standardized deficit (C12) | +0.00032 (worse) | r = 0.91 with EMA | worse | no |
| Geographic weighting (C08) | +0.00031 (worse) | – | worse | no |
| Season Dec–Jan (C16) | −0.00067 | r = 0.73 with days | 4 SE, unstable over time | no (watch) |
| Category-change jump (C22) | −0.00042 | overlaps season | 3 SE, unstable over time | no (watch) |

**No double decay.** Growth is applied once per gap, from the last match to the next match or
to the day of evaluation. Snapshot features cover only weeks before the snapshot.

## F. Controlled return-from-inactivity comparisons

**Measure:** the excess-dispersion ratio ρ = Σ(S² − V − c·K) / Σ(a²·s²·J²) under eci-1.

- ρ = 1: eci-1 predicts the group's rating error correctly.
- ρ > 1: the group is less reliable than eci-1 says.

**Method:** groups are directly standardized over strata of prior shadow RD × age group ×
career length (for the return target: activity in the past 365 days instead of career length).
The 95% intervals come from a player-clustered bootstrap.

All comparisons are at a 45–75-day gap (≈ 60 days):

| Comparison | n (A / B) | ρ_A | ρ_B | B − A [95% CI] |
|---|---:|---:|---:|---|
| 0 eligible weeks vs ≥ 4 (snapshot) | 1,413 / 17,952 | 1.02 | 0.75 | −0.27 [−0.52, +0.35] |
| ≤ 2 eligible weeks vs ≥ 6 (snapshot) | 13,785 / 7,789 | 0.85 | 0.71 | **−0.15 [−0.26, −0.05]** |
| Expected matches < 2 vs ≥ 6 (snapshot) | 28,731 / 931 | 0.84 | 0.00 | **−0.84 [−1.21, −0.08]** |
| Gap outside Dec–Jan vs inside (snapshot) | 30,022 / 8,005 | 0.80 | 0.86 | +0.06 [−0.02, +0.16] |
| Return k=3: 0 eligible weeks vs ≥ 4 | 1,116 / 10,885 | 0.91 | 0.82 | −0.09 [−0.74, +0.38] |
| Return k=3: expected < 2 vs ≥ 6 | 17,429 / 903 | 0.74 | −0.12 | **−0.85 [−1.67, −0.39]** |
| Return k=10: 0 eligible weeks vs ≥ 4 | 879 / 5,986 | 0.78 | 0.80 | +0.02 [−0.24, +0.23] |
| Return k=10: expected < 2 vs ≥ 6 | 9,644 / 629 | 0.82 | 0.38 | **−0.44 [−0.64, −0.22]** |

Ratio by gap length × opportunity-density tertile (snapshot target, low / mid / high density):

| Gap | Low | Mid | High |
|---|---:|---:|---:|
| 14–44 days | 0.86 | 0.85 | 0.80 |
| 45–89 days | 0.85 | 0.78 | 0.77 |
| 90–179 days | 0.82 | 0.72 | 0.72 |
| 180–365 days | 0.71 | 0.73 | 0.77 |

**Reading**

- **Hypothesis rejected.** It predicted that a gap full of missed opportunities means more
  uncertainty. The opposite holds:
  - gaps with *few* opportunities (winter) have equal or slightly *higher* excess error;
  - players expected to be very active, who simply skipped a few weeks, are *more* reliable
    than eci-1 predicts.
- **Likely mechanism:** juniors keep developing when there is nothing to play. High-EMA players
  are established regulars whose skipped weeks carry no information about their level.
- **Attendance is not a reliability signal.** Confidence must not penalize it, which also
  matches the spec's "confidence is not attendance discipline".

## Segments (best finalists vs eci-1)

Validation and holdout combined, NLL change ± SE. Positive means worse than eci-1.

| Segment | n | C07 opportunities | C11 EMA | C16 season |
|---|---:|---:|---:|---:|
| ≤ 9 yaş | 10,356 | +0.0001 | +0.0007 | −0.0012 |
| 10 yaş | 9,095 | −0.0001 | +0.0002 | −0.0003 |
| 12 yaş | 11,715 | +0.0005 | +0.0003 | −0.0009 |
| 14 yaş | 6,235 | −0.0002 | +0.0001 | +0.0000 |
| Erkek | 20,557 | +0.0003 | +0.0005 | −0.0007 |
| Kadın | 16,844 | −0.0001 | +0.0003 | −0.0007 |
| New (< 15 matches) | 14,571 | +0.0010 | +0.0011 | −0.0010 |
| Established (≥ 50) | 8,873 | +0.0002 | +0.0003 | −0.0007 |
| Infrequent (< 10 matches in 365 days) | 15,628 | +0.0009 | +0.0010 | −0.0009 |
| Long idle (> 180 days) | 4,420 | +0.0015 | +0.0015 | −0.0011 |
| Local (1 city a year) | 12,148 | +0.0009 | +0.0011 | −0.0011 |
| Broad (≥ 4 cities a year) | 9,310 | −0.0001 | +0.0002 | −0.0007 |
| Plays up | 21,122 | −0.0004 | −0.0000 | −0.0004 |
| Age-category transition | 2,694 | −0.0008 | +0.0000 | −0.0006 |

- **C07 and C11 hurt the same groups:** new, infrequent and local players. Opportunity or
  activity terms would put a systematic confidence penalty on players who travel less, which is
  a modelling bias, not information.
- **C16's gain is uniform across segments**, but it is not stable over time (D).

## Decay simulations

**Method.** Scenarios A–F from the brief, using fitted coefficients. Every model is mapped to
eci-1's scale: the same predicted rating error gives the same score. Full table:
`act/out/confidence_decay_comparison.csv`. Chart: `act/out/confidence_decay.svg`.

**Scenario E** (active player, 15 eligible weeks and 30 expected matches in 120 days):

| Days | 0 | 30 | 60 | 120 | 180 | 365 |
|---|---:|---:|---:|---:|---:|---:|
| C00 eci-1 | 95 | 85 | 77 | 65 | 55 | 35 |
| C03 grace 42 days | 96 | 96 | 85 | 62 | 48 | 21 |
| C07 opportunities | 92 | 82 | 74 | 61 | 52 | 31 |
| C11 EMA deficit | 92 | 83 | 75 | 63 | 54 | 34 |
| C14 density multiplier | 94 | 83 | 74 | 61 | 51 | 30 |

**Scenario A** (60 days, 0 eligible weeks) under C07 is 79 at day 60, against 74 in scenario
C. Opportunity models move scores by only about ±5 points, and the data does not support even
that.

## G. Final formula

Unchanged, eci-1:

```
between matches:  s ← min(250, √(s² + 6.0² · idle_days))
after a match:    s ← max(60, √(1 / (1/s² + q² g(s_opp)² E(1−E))))     q = ln10/190
first match:      s = 200
score:            100 · ln(200/s) / ln(200/60), clipped to 0..100; levels 90/75/60/40
```

- No calendar input.
- No reason codes added: `LIMITED_TOURNAMENT_OPPORTUNITIES`, `SEASONAL_TOURNAMENT_BREAK` and
  `HIGH_EXPECTED_ACTIVITY_DEFICIT` would describe factors the model does not use.
- The EMA and opportunity definitions are preserved in the research scripts
  (`work/research/eci_activity/`).

## H. Example profiles (anonymized, last snapshot)

Scores on the eci-1 scale. C14 and C16 are shown only for comparison; they are not shipped.

| Player | Days since last match | Eligible weeks in gap | Expected matches | Actual | eci-1 | C14 | C16 | Career matches |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| P01 | 1 | 0 | 0.0 | 0 | 81 | 83 | 84 | 14 |
| P02 | 1 | 0 | 0.0 | 0 | 54 | 56 | 55 | 27 |
| P03 | 21 | 0 | 0.0 | 0 | 92 | 94 | 95 | 90 |
| P04 | 21 | 0 | 0.0 | 0 | 69 | 71 | 71 | 11 |
| P05 | 79 | 6 | 5.8 | 0 | 71 | 70 | 73 | 205 |
| P06 | 85 | 3 | 1.8 | 0 | 73 | 76 | 75 | 35 |
| P07 | 161 | 8 | 12.5 | 0 | 49 | 52 | 50 | 41 |
| P08 | 105 | 5 | 1.3 | 0 | 55 | 56 | 58 | 10 |
| P09 | 182 | 14 | 6.0 | 0 | 56 | 54 | 58 | 38 |
| P10 | 193 | 15 | 4.6 | 0 | 45 | 43 | 46 | 95 |

Differences stay within ±3 points. Under eci-1, every one of these players gets the current
explanation, based only on match count and days since the last match.

## I. Implementation summary

**Code**

| | |
|---|---|
| Created | This document and `work/research/eci_activity/*.py` (research only: not imported by the pipeline, tests, site or worker) |
| Modified | `docs/ELO_CONFIDENCE.md` (pointer), `CLAUDE.md` (docs map) |
| Unchanged | `elo_confidence.py`, `build_ratings.py`, `metrics.js`, UI, schema, D1, worker |

**Effects**

- Production Elo, RD, ranks, probabilities and Analiz are untouched by construction.
- The test suite was rerun.
- Runtime cost: none.
- Research cost: about 70 minutes of CPU for all candidates.

**Limitations**

- **Realized calendar:** the calendar is reconstructed from completed events, which may
  understate what was scheduled. Its main use, "the gap had no eligible event", is robust to
  this: an event with no matches gave no chance to play either.
- **Year-only ages in the replay:** the eci-1 study showed exact dates do not change the
  conclusions.
- **Data volume:** Dec–Jan effects rest on 8 winters. 2020–21 are COVID years.

## J. Decision log

| Decision | Why |
|---|---|
| Keep eci-1 unchanged | No candidate meets the adoption rule: validation gain ≥ 2 SE, holdout agrees, ≥ 5/6 walk-forward windows |
| Reject tournament-opportunity terms (C04–C08) | No gain, or worse; r = 0.83 with calendar days; they penalize local and infrequent players |
| Reject EMA deficit terms (C10–C13, C15) | Worse in every split; the controlled comparison shows high-EMA absentees are *more* reliable |
| Keep EMA as a research artifact only | It is accurate (beats history-only baselines) but carries no reliability information |
| Reject the grace period (C03) | 2/6 walk-forward; hides evidence ageing; 10% of active players would sit at 100 |
| Reject opportunity-density multiplier (C14) | Consistent but tiny (1.1 SE on validation, ~3% of the shadow-RD gain); adds a daily calendar dependency |
| Reject seasonal rate (C16) and category jump (C22) for now | Significant on validation and holdout but 3/6 walk-forward; the fit split prefers no effect (non-stationary) |
| No new reason codes or UI | Only factors that the final model uses may be explained |
| Weekly windows; exclude the weeks of the bracketing matches | Avoids counting overlapping events and the current tournament as missed |

## Watch list (re-test with more data)

1. **Seasonal / category-transition growth.** C16 and C22 gained 3–4 SE on the last two
   windows, but not before.
   - Re-run `cm_season.py` and `final.py` after the 2027 winter.
   - Adopt only if walk-forward reaches 5/6.
   - If adopted, the honest explanation is "kış arası / kategori geçişi: seviye değişmiş
     olabilir". It is not about opportunities.
2. **Scheduled calendar.** Archiving `calendar_*.json` yearly would allow a scheduled
   (not realized) opportunity test in 2028.

## Reproduce

Research scripts, stdlib only. Run them on a release DB copy; they read birth years only.

```bash
export ECI_WORK=/path/to/scratch                     # outputs and pickles go here, never into the repo
cd work/research/eci_activity
python3 replay.py  /path/to/tennos.db                # replay and verify vs stored history (0 mismatches)
python3 dataset.py 30                                # eci-1 snapshot targets
python3 cal.py     /path/to/tennos.db                # realized calendar and availability tables (B)
python3 feat.py                                      # as-of gap and participation features
python3 ema.py                                       # EMA models (C)
python3 cm.py                                        # candidate families C00–C17 (D), ~15 min
python3 cm_extra.py; python3 cm_season.py            # C20/C21, C16b/C22/C23
python3 cohort.py                                    # controlled comparisons and correlations (E, F)
python3 final.py                                     # bootstrap, walk-forward, segments (D, segments)
python3 sim.py; python3 export.py                    # simulations, CSV outputs, anonymized examples
```

Outputs land in `$ECI_WORK/act/out/`:

- `activity_model_comparison.csv`
- `expected_match_activity_metrics.csv`
- `confidence_decay_comparison.csv`
- `confidence_activity_ablation.csv`
- `return_from_inactivity_analysis.csv`
- `confidence_activity_segments.csv`
- `confidence_activity_parameters.json`
- `example_players_anonymized.csv`

`tournament_opportunity_analysis` is printed by `cal.py`. These outputs are not committed.
