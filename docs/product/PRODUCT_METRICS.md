# Tennos — Product Metrics

Status: PROPOSED, 15 Dec 2026.

**Measurement today: none** (VERIFIED: no analytics script in `work/web/index.html`; the site
is static on GitHub Pages). Every baseline below is **TO BE MEASURED**. Nothing here can be
measured until F-504 (privacy-friendly measurement) is approved and built.

## 1. Measurement principles (PROPOSED, needs owner approval)

1. **No personal data.** No cookies, no player ids, no names, no IP storage in events. Events
   carry a screen name and coarse properties only (e.g. `has_followed_player: true`).
2. **Device-level counts, not people.** Without accounts, "users" = browsers. Returning
   browsers are counted with a random id kept in `localStorage` and never sent with player
   data. Alternatively, use only aggregate daily counts. This is an owner decision
   (DEC-001 in the decision log template example).
3. **Candidate sources** (to choose in F-504):
   - a cookieless page-analytics service (a new external dependency → owner decision and
     `docs/SECURITY.md` update);
   - worker-side aggregate counters per route (no new vendor; the worker already sees `/db/*`
     and `/ai/*` calls, but not pure core-DB screens);
   - existing Cloudflare dashboard request counts (route-level only).

## 2. Metric catalog

| ID | Metric | Definition | Formula | Source | Frequency | Audience | Interpretation | Misleading factors |
|---|---|---|---|---|---|---|---|---|
| M-01 | Activation: followed player | Share of new browsers that follow ≥ 1 player within their first session | browsers with a `follow` event in session 1 / new browsers | F-504 events | weekly | owner | The dashboard value prop is understood | Coaches following many; cleared storage counts as new |
| M-02 | Activation: "mine" set | Share of following browsers that mark one player as "mine" | `set_mine` / browsers with ≥ 1 follow | F-504 | weekly | owner | Family use (vs analyst browsing) | Players marking themselves |
| M-03 | Dashboard engagement | Dashboard views per active browser per week | dashboard views / weekly active browsers | F-504 | weekly | owner | Habit formation | Auto-open on home inflates views; use "interaction within the dashboard" as a secondary metric |
| M-04 | Post-weekend return | Share of browsers with a "mine" player that return within 3 days after that player has new matches | returning browsers / browsers whose player got new matches | F-504 + F-103 digest event (client knows "new matches" without sending ids) | weekly | owner | Continuity value | Tournament calendar seasonality |
| M-05 | Profile engagement | Profile views; share that open the Elo raporu / glossary | `profile_view`, `elo_report_open`, `help_open` | F-504 | weekly | owner | Depth of interest; confusion signals | Direct links shared in chats |
| M-06 | Digest usefulness | Share of digest impressions followed by a click into a match, opponent or compare | clicks from digest / digest impressions | F-504 | weekly | owner | The digest drives exploration | Empty digests |
| M-07 | Performance section use | Opens of the Gelişim section and period switches | events | F-504 | monthly | owner | Interest in development analytics | Curiosity clicks |
| M-08 | Watchlist size | Median followed players per following browser; share with ≥ 5 (coach signal) | from a local count sent as a bucket (1, 2–4, 5–14, 15+) | F-504 | monthly | owner | Family vs coach mix | Exploratory follows |
| M-09 | Comparison usage | Compare runs per week; share started from the dashboard/peers | `compare_run` with an `origin` property | F-504 | weekly | owner | Discovery → comparison funnel | Repeated runs of the same pair |
| M-10 | Tournament intelligence usage | Analiz runs per week; share started from "Açık turnuvalar" | `analysis_run` with `origin` | F-504 + worker `/ikort/tournament` counts | weekly | owner | Decision support adoption | Tournament-season peaks |
| M-11 | Development report engagement | Reports generated / printed per month | `report_generate`, `report_print` | F-504 | monthly | owner | Reports are valued | Printing ≠ reading |
| M-12 | AI quality and engagement | AI evaluations per week; share with number-check warnings; share regenerated | worker `/ai/*` counts (aggregate), client `ai_flagged` event | worker + F-504 | weekly | owner | Trust; hallucination rate | Cached answers are not Groq calls; count both |
| M-13 | Retention | Share of browsers active in week N that are active in week N+4 | cohort table | F-504 | monthly | owner | Lasting value | Storage clearing, device changes |
| M-14 | Coach adoption | Browsers with ≥ 5 follows using the squad view (F-401) weekly | events | F-504 | monthly | owner | Coach segment size | Families following many rivals |
| M-15 | AI assistant engagement (future) | Questions per active browser; answered-with-evidence rate | worker logs (aggregate) | F-502 | weekly | owner | Assistant usefulness | Novelty spikes |

## 3. Quality and guardrail metrics (measurable today from existing jobs)

| ID | Metric | Definition | Source (VERIFIED) | Target |
|---|---|---|---|---|
| DQ-1 | Identity anomalies | `same_name_birth`, `two_genders`, `too_old` counts | `work/identity_check.py` step summary | Non-increasing; drops after F-505 |
| DQ-2 | Data freshness | Newest match age; D1 version age | `work/health_check.py` (daily) | ≤ 21 days; ≤ 36 h |
| DQ-3 | Pipeline safety | Check outputs pass/fail; rejected archives | `daily-refresh.yml`, `outputs-backup` release | No rejection without explanation |
| DQ-4 | Prediction quality | Test log-loss of ratings | `work/backtest.py` baseline (0.40600 on 15 Dec 2026 data) | No regression after model changes |
| DQ-5 | Python↔JS parity | Tests green | `tests/` in CI | 100% |

## 4. Reading the metrics

- Judge Phase 1 on M-01, M-03 and M-04 together. A high M-03 with a low M-04 means people
  look but don't return after tournaments.
- Seasonality: junior tournaments cluster around school holidays; compare weeks
  year-over-year, not consecutively.
- Small numbers: the audience is a niche (≈ 37.6k players in the data; active families are
  fewer). Report counts with ranges, not only percentages.
