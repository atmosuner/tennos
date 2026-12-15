# Tennos — Product Vision

Status: PROPOSED (product strategy, 15 Dec 2026). The owner has not approved it yet.
Related: [PRODUCT_GAP_ANALYSIS.md](PRODUCT_GAP_ANALYSIS.md) · [PRODUCT_FEATURE_CATALOG.md](PRODUCT_FEATURE_CATALOG.md) ·
[PRODUCT_ROADMAP.md](PRODUCT_ROADMAP.md) · [UX_INFORMATION_ARCHITECTURE.md](UX_INFORMATION_ARCHITECTURE.md) ·
[ANALYTICS_SPECIFICATION.md](ANALYTICS_SPECIFICATION.md) · [PRODUCT_METRICS.md](PRODUCT_METRICS.md)

Labels used in all product documents:

| Label | Meaning |
|---|---|
| **VERIFIED** | Confirmed in the current code or data (path cited) |
| **INFERRED** | A reasonable reading of the available evidence |
| **PROPOSED** | A recommended future direction |
| **NEEDS INVESTIGATION** | Not enough evidence yet |

## 1. Vision

> Every junior tennis family in Türkiye can understand, from real match results, where their
> child stands, how they are progressing, and which competitive choices make sense next,
> without needing to understand Elo.

## 2. Mission

Turn the public İ-KORT competition record into trustworthy, evidence-labelled competitive
intelligence. The audiences are families (first) and coaches (second). Tennos uses one shared
analytics engine for both.

## 3. What Tennos is today (VERIFIED)

Tennos (UI name "Kortex") is a static web app at https://atmosuner.github.io/tennos/. It
covers Turkish junior tennis for ages 8–14, using İ-KORT data refreshed daily:
- **Data:** ~2.4k tournaments, ~333k matches and ~37.6k players (`README.md`).
- **Rating:** a junior-specific Elo with age growth, play-up, Glicko-style step size and
  tier/score-margin multipliers. Its constants were chosen by backtest (`docs/ELO_MODEL.md`,
  `work/build_ratings.py`).
- **Screens:**
  - rankings and player directory;
  - a rich player profile (Elo + klasman chart, Elo raporu, form band, matches, AI evaluation);
  - compare (H2H, common opponents, rule-based analysis, AI commentary, PDF);
  - Analiz (win probability vs every entrant, field strength, KS-vs-Elo mismatch, bracket path
    simulation);
  - tournaments;
  - clubs;
  - home insights.

  Details are in [PRODUCT_GAP_ANALYSIS.md §2](PRODUCT_GAP_ANALYSIS.md#2-current-state-inventory).

**Maturity (INFERRED).** The analytics engine is strong. The product experience is
analyst-oriented: rich, dense, and organised around data objects (player, tournament, club)
rather than around a family's recurring questions. The site has no personal entry point
("my child") and no memory of who the visitor cares about. It also has no usage measurement.

## 4. Positioning

**For** Turkish junior tennis families and coaches,
**who** see official İ-KORT lists but cannot tell real level from points collected,
**Tennos is** a competitive-intelligence companion
**that** explains a player's true level, progress and next competitive opportunities from
every recorded match,
**unlike** İ-KORT (official records and points, no analysis), UTR or ITF WTN (global ratings
with little Turkish junior coverage below ITF level), and SwingVision (video stroke analysis),
**Tennos** is built on the complete Turkish 8–14 match record, with a rating designed for
growing children and predictions that are backtested and honest about uncertainty.

## 5. Target audiences

| Audience | Priority | Needs | Data literacy |
|---|---|---|---|
| **Families** (parents of 8–14 players) | Primary | Is my child progressing? How do they compare with peers of the same age? Which tournaments make sense? What happened last weekend? | Low–medium; must not need Elo knowledge |
| **Coaches** (club / academy) | Secondary | Several players at once, opponent scouting, draw analysis, development evidence for conversations with parents | Medium–high |
| **Players** (older juniors) | Tertiary | Rivals, records, progress | Medium |

INFERRED: Families are the largest and most frequent group. The app is built by a tennis
parent, and the most-linked screens (profile 27×, compare 13× in `index.html` links) serve
family questions. No usage data exists to confirm this (`PRODUCT_METRICS.md`).

## 6. User problems

1. **Level is opaque.** Official klasman puanı rewards volume and the rounds reached. It does
   not show who was beaten, so parents cannot judge real level.
2. **Progress is hard to see.** Children grow, so a ranking that falls while level rises is
   common. Families lack an age-fair view; the `adj_pct` percentile exists but is buried.
3. **Too much to read.** The profile already holds most of the answers (12-month W-L, form,
   Elo raporu, AI text), but it is long and technical.
4. **No continuity.** Every visit starts from search. The site doesn't remember "my child" or
   rivals, and doesn't say what changed since the last visit.
5. **Tournament choices are uninformed.** Analiz answers "how strong is this field for us"
   very well, but families must already know it exists and which tournament to enter.
6. **AI text can sound more certain than the data.** The profile AI produces level labels and
   action plans from a prompt that mixes facts and instructions, with no number check
   (`work/web/aiprompt.js`).

## 7. Value proposition

| For families | For coaches |
|---|---|
| "Where is my child today?" in one screen, age-fair | Squad overview of followed players |
| "What changed since last time?" without searching | Opponent scouting from real results |
| Honest progress signals with sample-size caveats | Draw-path and field-strength analysis (existing Analiz) |
| Tournament fields explained in plain language | Shareable, factual reports for parent meetings |

## 8. Product principles

1. **One engine, many views.** Every number comes from the existing pipeline
   (`build_ratings.py`, `dbcore.js`, `serve.py` mirrors). New screens reuse routes; they don't
   fork logic.
2. **Family-first language, analyst depth one click away.** Every summary links to the
   existing detailed view (Elo raporu, compare, Analiz).
3. **Evidence labels everywhere.** Each insight is a *fact*, a *statistical finding* (with n
   and a confidence label), an *interpretation* or a *recommendation*. Below the minimum
   sample size, show "not enough data", never a number.
4. **Results-only honesty.** Tennos sees match results and scores, not strokes. It never labels
   playing style (forehand, serve, aggression).
5. **No accounts until needed.** Personalisation starts in `localStorage`. Accounts, sync and
   notifications are later decisions with privacy review.
6. **Protect children's data.** Birth year only on screen. Birth dates stay formula-only and
   encrypted (`docs/SECURITY.md`). There is no public "follow" social graph.
7. **Preserve validated models.** Elo/matchup constants change only through
   `work/backtest.py` and an owner decision (`CLAUDE.md` invariant 3).
8. **Static-first architecture.** GitHub Pages + sql.js + D1/worker stays. New work prefers
   precomputation in `build_web_db.py` or dbcore routes over new services.

## 9. Differentiation

| Differentiator | Evidence |
|---|---|
| Complete Turkish 8–14 match record (incl. eleme, weekend leagues, consolation from PDFs) | VERIFIED `docs/PIPELINE.md` |
| Junior-specific Elo: age growth, play-up factor, backtested | VERIFIED `docs/ELO_MODEL.md` |
| Leakage-safe tournament win probabilities and bracket path simulation | VERIFIED `docs/UI.md` Analiz, `ELO_MODEL.md` |
| Age-fair percentile (±6 months, same gender) | VERIFIED `player_ratings.adj_pct` |
| Official points vs real level side by side (klasman vs Elo) | VERIFIED profile chart, Analiz KS-vs-Elo chip |

Competitors with similar ideas are compared in
[PRODUCT_GAP_ANALYSIS.md §5](PRODUCT_GAP_ANALYSIS.md#5-competitor-benchmark).

## 10. Strategic boundaries (not doing)

- **No video or stroke analytics.** That is SwingVision's domain; Tennos has no such data.
- **No playing-style or technique claims** from results data.
- **No user-generated match entry** in the family MVP (the data-quality and moderation cost
  is high).
- **No public social features** (followers, comments) around minors.
- **No coaching/training content.** Tennos gives competitive evidence, not drills.
- **No new framework, build step or backend** unless a feature cannot work without one
  (`PRODUCT_ROADMAP.md` records each such case).

## 11. Success definition

Tennos succeeds when a family opens it after each tournament weekend, understands what
changed in one screen, and trusts it enough to use it for the next tournament choice. Coaches
should use it to prepare matches and parent conversations.

Measurable definitions are in [PRODUCT_METRICS.md](PRODUCT_METRICS.md). No baseline exists
today: the site has no usage measurement (VERIFIED: no analytics script in
`work/web/index.html`).
