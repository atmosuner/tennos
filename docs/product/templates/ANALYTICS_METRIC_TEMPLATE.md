# Analytics Metric: [Metric Name]

<!-- For metrics shown to users (A-xx, ANALYTICS_SPECIFICATION.md). Product-usage metrics
(M-xx) go in PRODUCT_METRICS.md. A metric must read existing model outputs; changing the
Elo/matchup model needs work/backtest.py and an owner decision. -->

- Metric ID: <!-- A-12 -->
- Category: <!-- level / progress / performance / tournament / data quality -->
- Status: <!-- Proposed / Approved / Implemented -->
- Target audience: <!-- Family / Coach -->

## Business Question
<!-- One question in the family's words, e.g. "Is my child beating stronger players more often?" -->

## Definition

## Formula
<!-- Exact, with windows and edge rules (walkovers excluded from W-L; retirements count as
rated but not in W-L; scores oriented by p1_id, never by `won`). -->

## Required Data

## Data Source
<!-- Table/column + route, e.g. player_rating_history.expected via dbcore `player` (VERIFIED/NEEDS INVESTIGATION). -->

## Calculation Method
<!-- Location: dbcore.js (+ serve.py mirror + parity test) / build_web_db precompute / browser on core DB. -->

## Sample Size
<!-- Apply A-00: < 5 → "Yeterli veri yok"; 5–9 low; 10–29 medium; ≥ 30 high. -->

## Confidence / Uncertainty

## Interpretation
<!-- What a family may conclude, and what they must not (no technique or style claims). -->

## Limitations

## Example Output
<!-- Turkish UI string with n and the confidence label. -->

## Validation Rules
<!-- Equality with an existing screen, golden players, parity test name. -->

## Related Metrics
