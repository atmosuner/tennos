# Product Decision: [Title]

<!-- Copy to docs/product/decisions/DEC-nnn-short-title.md. One decision per file; never
rewrite an approved decision: supersede it with a new one. Model (Elo/matchup) decisions
also go into docs/ELO_MODEL.md with backtest numbers. -->

- Decision ID: <!-- DEC-001 -->
- Date:
- Status: Proposed / Approved / Rejected / Superseded

## Context

## Problem

## Options Considered
| Option | Pros | Cons | Data / tech impact |
|---|---|---|---|
| A | | | |
| B | | | |

## Decision

## Rationale

## Impact on Users

## Technical Impact
<!-- Routes, mirrors, DB_SCHEMA_VER, D1 load, worker deploy, dependencies added (stdlib-only rule). -->

## Data Impact
<!-- klasman_puan untouched? birth-date rule respected? identity merges reversible? -->

## Risks

## Revisit Conditions
<!-- e.g. "when M-01 < X after 8 weeks", "if İ-KORT publishes the points table". -->

---

### Example (filled, Proposed)

- Decision ID: DEC-001
- Status: Proposed
- **Context.** Phase 1 success can't be measured: the site has no analytics (VERIFIED).
- **Options.**
  - A) A cookieless external analytics service.
  - B) Worker-side aggregate counters only.
  - C) No measurement.
- **Decision.** Owner to choose. B is the recommendation for a first step: no new vendor, no
  personal data. It misses screens served purely from the core DB.
- **Revisit.** If B cannot measure M-01/M-03, reconsider A with a privacy text in
  `docs/SECURITY.md`.
