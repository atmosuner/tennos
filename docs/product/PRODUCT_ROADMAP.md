# Tennos — Product Roadmap

Status: PROPOSED, 15 Dec 2026; what is built so far (16 Dec 2026) is listed at the top of
[PRODUCT_FEATURE_CATALOG.md](PRODUCT_FEATURE_CATALOG.md). Features: [PRODUCT_FEATURE_CATALOG.md](PRODUCT_FEATURE_CATALOG.md).
Metrics: [PRODUCT_METRICS.md](PRODUCT_METRICS.md). The roadmap has no calendar dates: scope is
given as complexity (S/M/L/XL). The owner sets the sequence and dates after approving it.

## 1. Strategy in one paragraph

The analytics engine is already strong and backtested. What is missing is the family
*experience*:
- a personal entry point (follow + dashboard);
- plain-language, confidence-labelled status;
- continuity ("since your last visit");
- easy access to the existing Analiz.

Phase 1 builds that layer almost entirely from existing routes. Phases 2–3 surface analytics
that already exist in expert screens (Elo raporu bands, compare G-M, AI-prompt score quality)
as consistent metrics. Ranking simulation, the AI assistant and notifications wait for
verified data or an architecture decision.

## 2. Prioritisation model

Scores are 1–5. "Effort" is inverted: 5 = smallest.
**Score = 3·User value + 2·Strategic importance + 1·Differentiation + 2·Data readiness +
1·Technical feasibility + 1·Effort** (max 50).

| Band | Score |
|---|---|
| Must | ≥ 42 (or an enabling exception, stated below) |
| Should | 35–41 |
| Could | 28–34 |
| Not now | < 28 |

**Gates** (override the score):
- **Data gate:** Data readiness ≤ 2 → at most "Should, after investigation"; if the data does
  not exist at all → Not now.
- **Architecture gate:** a feature needing accounts, a server-side sender or a new service is
  Not now until the owner approves that architecture.
- **Model gate:** anything that changes Elo/matchup constants needs a backtest first
  (`CLAUDE.md` invariant 3).

| ID | Feature | UV | SI | Diff | DR | TF | Eff | Score | Priority | Note |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| F-101 | Family Dashboard | 5 | 5 | 4 | 5 | 5 | 3 | 47 | **Must** | |
| F-104 | Plain-language status strip | 5 | 4 | 3 | 5 | 5 | 4 | 45 | **Must** | |
| F-102 | Follow players (local) | 4 | 5 | 2 | 5 | 5 | 5 | 44 | **Must** | |
| F-208 | Around my level | 4 | 4 | 4 | 5 | 5 | 4 | 43 | Should | Must-level score; Phase 2 because it builds on F-102 |
| F-103 | Since your last visit | 5 | 4 | 4 | 4 | 4 | 3 | 42 | Should | Phase 1 if capacity allows |
| F-201 | Results by opponent level (surface Elo raporu bands) | 4 | 3 | 3 | 5 | 5 | 5 | 41 | Should | |
| F-106 | Evidence-labelled profile AI | 4 | 4 | 3 | 5 | 4 | 3 | 40 | Should | |
| F-205 | Development card 3/6/12 m | 5 | 4 | 4 | 3 | 4 | 3 | 40 | Should | percentile history needs A-02 option |
| F-301 | Tournament opportunities | 5 | 5 | 5 | 2 | 3 | 3 | 40 | Should, after investigation | data gate: no reliable upcoming source |
| F-303 | Opponent scouting card | 4 | 3 | 3 | 5 | 4 | 3 | 38 | Should | |
| F-202 | Expected vs actual | 4 | 3 | 3 | 4 | 4 | 4 | 37 | Should | needs `expected` in the `player` payload |
| F-105 | Glossary | 3 | 3 | 1 | 5 | 5 | 5 | 36 | Should | |
| F-204 | Results by tier | 3 | 3 | 3 | 5 | 4 | 4 | 36 | Should | |
| F-203 | Close / decisive matches | 3 | 2 | 2 | 5 | 5 | 5 | 35 | Should | |
| F-505 | Identity duplicate resolution | 4 | 4 | 2 | 3 | 4 | 3 | 35 | Should | owner decisions per pair |
| F-504 | Usage measurement | 2 | 5 | 1 | 5 | 4 | 4 | 35 | **Must (enabling)** | without it no success metric can be read |
| F-206 | Milestones | 3 | 3 | 3 | 4 | 4 | 4 | 34 | Could | |
| F-302 | History in similar events | 3 | 3 | 3 | 4 | 4 | 4 | 34 | Could | |
| F-501 | Family report | 4 | 3 | 3 | 3 | 4 | 3 | 34 | Could | |
| F-401 | Squad overview | 3 | 2 | 3 | 5 | 4 | 3 | 33 | Could | secondary audience |
| F-207 | Player DNA | 3 | 3 | 4 | 3 | 4 | 3 | 32 | Could | after F-201–F-205 |
| F-402 | Report PDF | 3 | 2 | 2 | 4 | 4 | 3 | 30 | Could | |
| F-304 | Ranking simulator | 4 | 4 | 4 | 1 | 2 | 1 | 29 | **Not now** | data gate |
| F-502 | AI assistant | 4 | 3 | 4 | 2 | 2 | 1 | 29 | **Not now** | architecture gate |
| F-503 | Notifications | 4 | 3 | 2 | 3 | 1 | 1 | 28 | **Not now** | architecture gate (accounts/contacts) |
| F-209 | Similar trajectories | 3 | 2 | 4 | 2 | 3 | 2 | 26 | Not now | method NEEDS INVESTIGATION |
| F-506 | Surface Elo | 2 | 2 | 3 | 3 | 3 | 2 | 24 | Not now | model gate |
| F-305 | Season planning | 3 | 3 | 3 | 1 | 2 | 1 | 23 | Not now | data gate |

The scores are the author's judgement from repository evidence. They are not user research.
They should be re-scored once F-504 provides usage data.

## 3. Phases

```mermaid
flowchart LR
  subgraph P1[Phase 1 — Family Foundation]
    F102[F-102 Follow] --> F101[F-101 Dashboard]
    F104[F-104 Status strip] --> F101
    F105[F-105 Glossary] --> F104
    F102 --> F103[F-103 Since last visit]
    F504[F-504 Measurement]
  end
  subgraph P2[Phase 2 — Player Intelligence]
    F201[F-201 Opponent level] --> F207[F-207 Player DNA]
    F202[F-202 Expected vs actual] --> F205[F-205 Development]
    F203[F-203 Close matches] --> F207
    F204[F-204 By tier] --> F207
    F205 --> F207
    F102 --> F208[F-208 Around my level]
    F106[F-106 Evidence AI]
    F206[F-206 Milestones]
  end
  subgraph P3[Phase 3 — Tournament Intelligence]
    INV1{{Upcoming source investigation}} --> F301[F-301 Opportunities]
    F201 --> F303[F-303 Scouting]
    F204 --> F302[F-302 Similar events]
    INV2{{Points rules investigation}} -.-> F304[F-304 Ranking simulator]
  end
  subgraph P4[Phase 4 — Coach]
    F103 --> F401[F-401 Squad]
    F205 --> F402[F-402 Report PDF]
  end
  subgraph P5[Phase 5 — Platform & AI]
    F106 --> F501[F-501 Family report]
    F106 --> F502[F-502 AI assistant]
    F503[F-503 Notifications]
  end
  F101 --> F301
```

### Phase 1 — Family Foundation (Must)

| Initiative | I-1.1 Follow + Dashboard | I-1.2 Status strip + glossary | I-1.3 Since last visit | I-1.4 Measurement |
|---|---|---|---|---|
| Features | F-102, F-101 | F-104, F-105 | F-103 | F-504 |
| Objective | A personal entry point | Plain, age-fair status | Post-weekend continuity | Know whether Phase 1 works |
| User problem | Every visit starts from search | The profile is dense and technical | "What happened?" needs digging | No usage evidence |
| Classification | NEW (reuse) | UX UPGRADE | NEW (client-side) | ARCHITECTURE REQUIRED (small) |
| Audience | Families | Families | Families, coaches | Owner |
| Dependencies | — | — | F-102 | Owner choice of tool |
| Data | `player` route, `cat_stats` | `adj_pct`, `rating_rd`, history, klasman | snapshot + data version | aggregate events |
| Technical implications | index.html only; new hash route; localStorage | index.html; tooltip pattern | index.html; localStorage schema versioned | A cookieless counter or worker aggregate; update `docs/SECURITY.md` |
| Complexity | M | S–M | M | S–M |
| Acceptance | catalog F-101/F-102 | catalog F-104/F-105 | catalog F-103 | No personal data in events; documented |
| Success metrics | M-01, M-03, M-04 | M-03, M-05 | M-06 | prerequisite for all |

**Release criteria for Phase 1:**
- Owner review on 3 golden players.
- Mobile check at 390 px.
- No new network calls beyond existing routes (except F-504).
- Tests pass (`python3 -m unittest discover -s tests`).
- `docs/UI.md` updated.

### Phase 2 — Player Intelligence (Should)

| Initiative | I-2.1 Performance metrics | I-2.2 Development | I-2.3 Discovery | I-2.4 Evidence AI | I-2.5 Identity cleanup |
|---|---|---|---|---|---|
| Features | F-201, F-202, F-203, F-204 | F-205, F-206 | F-208 | F-106 | F-505 |
| Objective | Consistent, sample-labelled performance view | Measured progress over 3/6/12 m | Find relevant peers and rivals | Trustworthy narrative | One child = one history |
| Classification | UX UPGRADE / ENHANCEMENT | ENHANCEMENT / NEW | NEW | ENHANCEMENT | ENHANCEMENT (data) |
| Dependencies | A-00, A-03…A-05; `expected` added to the `player` payload (dbcore + serve mirror + test) | A-01, A-02 option decision | F-102, A-09 | — | owner decisions |
| Technical implications | dbcore field addition → worker deploy (CI), `dbcore.js?v` bump | possibly a `web_precomputed` percentile history → `DB_SCHEMA_VER` bump | browser SQL on core DB | `aiprompt.js` → worker deploy (CI) | override file + deterministic rebuild; backtest to confirm no harm |
| Complexity | M | M | S–M | M | M |
| Acceptance | values equal the Elo raporu/compare/AI-prompt counts (parity tests) | periods with < 5 matches labelled | ≤ 50 peers, inactive excluded | five sections, number check, 10 samples reviewed | `identity_check` same_name_birth drops by the merged count |
| Success metrics | M-07 | M-07, M-08 | M-09 | M-12 | data quality (DQ-1) |

Player DNA (F-207) is the capstone of Phase 2, only once F-201–F-205 are live and validated.

### Phase 3 — Tournament Intelligence

| Initiative | I-3.1 Upcoming source (investigation) | I-3.2 Opportunities | I-3.3 Scouting | I-3.4 Ranking-points investigation |
|---|---|---|---|---|
| Features | enabler for F-301 | F-301, F-302 | F-303 | enabler for F-304 |
| Objective | A reliable list of open tournaments with deadlines | "Which tournaments make sense for us?" | Know an opponent in one card | Decide whether a ranking simulator is possible |
| Classification | NEEDS INVESTIGATION → ARCHITECTURE REQUIRED (small worker route) | ENHANCEMENT | UX UPGRADE | NEEDS INVESTIGATION |
| Data | ikort current-tournament page (live) | deadlines (VERIFIED in web DB), Analiz | compare routes | TTF points table, counting and expiry rules; `klasman_puan` weekly lists |
| Acceptance | cancelled events excluded; deadlines parsed | opens Analiz prefilled; only eligible categories | no new routes | reproduce ≥ 95% of published weekly totals from rules |
| Complexity | S–M | M | M | M (investigation) / L–XL (build) |

### Phase 4 — Coach Experience (Could)

- **F-401 Squad overview** builds on F-102/F-103. If loading 30 players via the `player` route
  is too slow, a batched dbcore route is needed: ARCHITECTURE REQUIRED (a D1 read-cost
  review).
- **F-402 Report PDF** uses the existing print pattern.

### Phase 5 — Platform & AI (Could / Not now)

- **F-501 Family report** (Could): rule-based first; AI narrative only through the F-106
  pattern.
- **F-502 AI assistant** (Not now). Prerequisites:
  - F-106 has proven evidence-labelled output;
  - the curated function catalog = metrics A-01…A-11;
  - Groq quota is planned (1000 requests/day on the current model, `cloudflare-worker.js`).
- **F-503 Notifications** (Not now): needs accounts or contact storage, a sender and a privacy
  review — an owner decision.

## 4. Milestones

| Milestone | Exit criteria |
|---|---|
| M1 "My player" | F-102 + F-101 + F-104 live; measurement live (F-504) |
| M2 "What changed" | F-103 live; first 4 weeks of M-06 measured |
| M3 "Understand performance" | F-201–F-205 live with parity tests; F-106 released |
| M4 "Choose tournaments" | Upcoming source verified; F-301 + F-303 live |
| M5 "Coach" | F-401 (+ F-402) live, if coach usage is evident in M-14 |

## 5. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Identity duplicates split a child's history | Families distrust the dashboard | I-2.5 early; show "possible duplicate" notes from `identity_check` output |
| Elo drift confuses families ("Elo up, rank down") | Misreading progress | Lead with the age percentile (A-02); explain drift (F-105) |
| Small samples produce noisy "insights" | Wrong conclusions | A-00 rules enforced in code; parity tests |
| AI overstatement | Trust damage, sensitive for minors | F-106 structure + number check; no style labels |
| Ranking simulator built on unverified rules | Confidently wrong answers | Investigation gate (I-3.4) |
| D1 free-plan limits (reads/writes) | Throttling as usage grows | Reuse cached `/db/*` routes; batch only if needed (`docs/DEPLOYMENT.md` limits) |
| No upcoming-tournament data | F-301 blocked | I-3.1 first |
| Privacy expectations around minors | Reputational | Device-local follow lists; no social features; measurement without personal data |

## 6. Deferred features (and why)

| Feature | Reason |
|---|---|
| F-304 Ranking simulator | Points table and expiry rules not verified; lists exist only for 12/14 yaş |
| F-305 Season planning | No calendar source |
| F-502 AI assistant | Needs proven evidence-labelled AI and a function catalog; quota |
| F-503 Notifications | Needs accounts/contact storage and a privacy decision |
| F-506 Surface Elo | Model change; backtest first |
| F-209 Similar trajectories | Method unverified; birth-year granularity and survivorship bias |
| Video/stroke analytics | Out of scope (no data; SwingVision's domain) |
| Social features | Minors; privacy |

## 7. Success measures

Defined in [PRODUCT_METRICS.md](PRODUCT_METRICS.md). Every baseline is **TO BE MEASURED**
after F-504.
