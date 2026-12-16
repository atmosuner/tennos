# Tennos — Product Feature Catalog

Status: PROPOSED, 15 Dec 2026. IDs are stable; other documents reference them.

**Built so far (16 Dec 2026, live; details in `docs/UI.md`).** The owner rejected the full
redesign look; these were built in the classic look instead:
- **F-101** as the menu's Oyuncum (opens my player's profile) and the Profil / Elo raporu tabs,
  not a separate dashboard. The profile Elo chart (F-004) was removed; the Elo raporu has it.
- **F-102** done: device-only list, roles mine / team / other, move by a short code (`K2-…`) or
  a share link (`#/takip?k=…`).
- **F-103** dropped (owner): the profile always shows the last tournament instead.
- **F-105** done: Sözlük page (`#/sozluk`) with "?" links from the profile.
- **F-201, F-204, F-205** done as the Gelişim card (3/6/12 ay, Rakip and Kademe tables).
- **F-202** partly: wins vs expected in Son turnuva and the Gelişim footnote.
- **F-203** partly: tie-break table (set / maç). A close/one-sided table was tried and removed.
- **F-006** most-met opponents replaced by the Maçlar | Rakipler view.
- **F-401** done as Takip (table, roles, pick two to compare).
- **F-402** partly: print styles for any profile (no separate report).
- **F-104** status strip and **F-106** evidence-labelled profile AI: built on `dev` for review.
- Not built: F-2xx beyond the above, F-3xx, F-5xx.

**ID ranges:**
- F-0xx: existing.
- F-1xx: family foundation.
- F-2xx: player intelligence.
- F-3xx: tournament intelligence.
- F-4xx: coach.
- F-5xx: platform / AI / data.

**Classification** (brief §4.1): EXISTING · UX UPGRADE · ENHANCEMENT · NEW FEATURE ·
ARCHITECTURE REQUIRED · NEEDS INVESTIGATION.

**Priority:** Must / Should / Could / Not now. The scoring is in
[PRODUCT_ROADMAP.md §2](PRODUCT_ROADMAP.md#2-prioritisation-model).

**Complexity:** S (≤ 2 dev-days) · M (≤ 1 week) · L (≤ 3 weeks) · XL (> 3 weeks or a new
architecture). These are scope estimates, not dates.

## 1. Existing capabilities (keep; do not re-plan)

| ID | Feature | Classification | Status | Screens | Proposed change |
|---|---|---|---|---|---|
| F-001 | Elo rankings with filters | EXISTING | Live | `#/rankings` | Linked from dashboard "around my child" (F-208) |
| F-002 | Player directory and search | EXISTING | Live | `#/players`, search | Adds "follow" button (F-102) |
| F-003 | Player profile stat cards, photo, category gauge, last tournament | EXISTING → UX UPGRADE | Live | `#/player/{id}` | Summary strip on top (F-104) |
| F-004 | Elo + klasman chart | EXISTING → UX UPGRADE | Live | profile | Family default = Elo only, with the age-percentile band explained (F-104/F-105) |
| F-005 | Elo raporu | EXISTING | Live | profile `?elo=1` | None |
| F-006 | Matches, form band, yearly W/L, stage record, most-met opponents | EXISTING | Live | profile | Expected-vs-actual chips (F-202) |
| F-007 | Klasman puan dökümü (live) | EXISTING | Live | profile, Analiz | Input to F-304 investigation |
| F-008 | Profile AI evaluation | EXISTING → ENHANCEMENT | Live | profile | F-106 |
| F-009 | Compare: H2H, common, chart, rule-based analysis | EXISTING | Live | `#/compare` | Reused by F-303 |
| F-010 | Compare AI commentary + number check + PDF | EXISTING | Live | compare | Pattern for F-106, F-501 |
| F-011 | Analiz: win probabilities, field strength, KS-vs-Elo, points source, bracket path | EXISTING → UX UPGRADE | Live | `#/analysis` | Entry from dashboard (F-301) |
| F-012 | Tournament directory and detail | EXISTING | Live | `#/tournaments`, `#/tournament/{id}` | None |
| F-013 | Clubs, club compare, club opponents | EXISTING | Live | `#/clubs`, `#/club/{id}` | None |
| F-014 | Home insights | EXISTING → UX UPGRADE | Live | `#/` | Moves under the dashboard when a player is followed |
| F-015 | Age-fair percentile `adj_pct` | EXISTING → UX UPGRADE | Live | profile, compare | Headline metric of F-104 |
| F-016 | Themes, tooltips | EXISTING | Live | global | None |

Evidence for each row: [PRODUCT_GAP_ANALYSIS.md §2.2](PRODUCT_GAP_ANALYSIS.md#22-capability-inventory).

## 2. Family foundation (Phase 1)

### F-101 Family Dashboard ("Oyuncum")
- **Description.** A personal home for one followed player. It shows:
  - a status strip (F-104);
  - what changed since the last visit (F-103);
  - the last tournament weekend;
  - 3-month development (F-205, once available);
  - the next tournament action (F-301);
  - links into the existing profile, Elo raporu, compare and Analiz.
- **User problem.** Each visit starts from search; answers are spread over a long profile.
- **Audience.** Families (primary); players.
- **Classification.** NEW FEATURE (composition of existing routes; no new data).
- **Status.** Not started. **Priority:** Must. **Complexity:** M.
- **Dependencies.** F-102 (who to show), F-104. F-103 and F-301 are optional add-ins.
- **Required data.** dbcore `player` route (existing). Its fields are `rating`, `player`,
  `recentMatches`, `ratingHistory`, `klasmanHistory` and `lastFinals`, plus `/cat_stats`.
- **Expected value.** It turns Tennos from a lookup tool into a habit after each tournament
  weekend.
- **Related screens.** `#/` (when a player is followed) or `#/me`.
- **Acceptance criteria.**
  - Given a followed player, when the visitor opens the site, then the dashboard shows the
    status strip, last-weekend card and links within one screen height on a 390 px phone.
  - Given no followed player, then the existing home is shown with a "Follow your player"
    call to action.
  - Every number on the dashboard equals the same number on the profile for the same data
    version.
  - Dashboard load issues no more route calls than the profile does.

### F-102 Follow players (device-local watchlist)
- **Description.** A "Takip et" button on profile, rankings and search results. It stores
  `{id, name, role: 'mine'|'rival'|'other', addedAt}` in `localStorage`. One player can be
  marked "mine" (the dashboard subject). Rivals and others can be up to ~30. Export/import as
  a short code or link.
- **User problem.** No memory of the players a family cares about.
- **Audience.** Families, coaches (squad = many follows).
- **Classification.** NEW FEATURE. **Priority:** Must. **Complexity:** S.
- **Dependencies.** None.
- **Required data.** Player ids only. Nothing leaves the device.
- **Expected value.** It is the prerequisite for the dashboard, the change digest, discovery
  and the coach view.
- **Acceptance criteria.**
  - Follow and unfollow work from profile, rankings and search.
  - The list survives a reload.
  - With storage disabled, the button explains that following needs browser storage.
  - No network request contains the follow list.
  - Export → import on another device restores the same list.

### F-103 Since your last visit
- **Description.** The app stores, per followed player, a snapshot: data version, Elo,
  `adj_pct`, category rank, match count and the last match id. On the next visit it lists the
  changes: new matches (W/L, the opponents' Elo at the time), Elo Δ, percentile Δ, rank Δ and
  upsets (the existing tournament-page rule `isUpset`: a ≥ 50 Elo gap going in, A-07).
- **User problem.** "What happened this weekend?" needs manual digging.
- **Audience.** Families, coaches.
- **Classification.** NEW FEATURE (client-side diff). **Priority:** Should. **Complexity:** M.
- **Dependencies.** F-102; the data version (`web_precomputed.meta.version`, VERIFIED).
- **Required data.** dbcore `player` route; snapshot in `localStorage`.
- **Acceptance criteria.**
  - After a data refresh with new matches for a followed player, the digest lists exactly
    those matches, in playing order.
  - Without new data the digest says "no new results since {date}".
  - Upset thresholds are documented in `ANALYTICS_SPECIFICATION.md` (A-07).

### F-104 Plain-language status strip
- **Description.** Four tiles, each with a one-line explanation and a confidence label:
  1. **Level for age:** `adj_pct` → "better than X% of players born within ±6 months";
     hidden if `adj_pct` is null.
  2. **Elo** with a 3-month Δ.
  3. **Official position:** klasman rank where available (12/14 yaş); otherwise "no official
     list for this age".
  4. **Form:** last 10 played matches, wins against expectation (A-03).
- **User problem.** Families cannot read the dense profile.
- **Audience.** Families. **Classification.** UX UPGRADE. **Priority:** Must. **Complexity:** S–M.
- **Dependencies.** None (all fields exist). **Required data.** `player_ratings` (adj_pct, adj_n,
  rating_rd), `player_rating_history`, `klasman_puan`.
- **Acceptance criteria.**
  - Each tile shows n and a confidence label using rule A-00.
  - Below the minimum sample the tile shows "Yeterli veri yok".
  - The texts contain no Elo jargon beyond the word "Elo" and a tooltip.

### F-105 Glossary and explanations
- **Description.** Short Turkish explanations (Elo, klasman puanı, percentile, Analiz
  probability, confidence). They use the existing tooltip pattern (`title`/`data-tip`,
  `docs/UI.md`) and add one help page.
- **Classification.** UX UPGRADE. **Priority:** Should. **Complexity:** S.
- **Acceptance criteria.**
  - Every F-104 tile has a tooltip.
  - The help page is reachable from the dashboard.
  - The texts are reviewed by the owner for accuracy against `docs/ELO_MODEL.md`.

### F-106 Evidence-labelled profile AI
- **Description.** Rework the profile prompt (`aiprompt.js`) into the compare pattern:
  - cleaned facts in, with sections **Gözlenen** (facts), **İstatistiksel bulgu** (with n),
    **Yorum**, **Öneri** and **Güven**;
  - the "Seviye" label is dropped unless defined by rule (percentile bands);
  - the 6-month plan is limited to competitive choices (opponent levels, match volume);
  - a number check (`cmpAiCheck`) is added.
- **User problem.** AI text can overstate certainty (gap G-4).
- **Classification.** ENHANCEMENT. **Priority:** Should. **Complexity:** M.
- **Dependencies.** None. Worker deploy via CI (VERIFIED: `deploy-worker.yml` watches
  `aiprompt.js`).
- **Acceptance criteria.**
  - The output always contains the five sections.
  - Numbers not in the facts are flagged in the UI.
  - Facts with n below the A-00 minimum are passed to the model as "yetersiz veri" (not
    enough data).
  - Owner review of 10 sample outputs before release.

## 3. Player intelligence (Phase 2)

| ID | Feature | Description | Classification | Priority | Complexity | Dependencies | Data | Acceptance (summary) |
|---|---|---|---|---|---|---|---|---|
| F-201 | Results by opponent level | W-L, expected and Elo Δ vs opponents ≥ 80 above / within ±80 / ≥ 80 below, per period, with n | UX UPGRADE (VERIFIED: already in the Elo raporu band table; surface it on the dashboard) | Should | S | A-04 | `player_rating_history` (`expected`, `opponent_id`, `rating_before`) | Bands with n < 5 show "az veri"; equals compare's numbers for the same player |
| F-202 | Expected vs actual | Wins minus expected wins (Σ expected) for 3/12 months; per-match "beklenenin üstü/altı" chip | ENHANCEMENT (compare G-M has 12 months) | Should | S | A-03 | history | Same value as compare G-M for the same window |
| F-203 | Close and decisive matches | Record in deciding sets / match tie-breaks; dominant wins and losses | ENHANCEMENT (counted today only inside the AI prompt) | Should | S | A-05 | `sets_json`, `game_share` | Counts equal the AI prompt's counts; n shown |
| F-204 | Results by tournament tier | W-L and Elo Δ by tier (Haftasonu, Kat.2, Kat.1, Süper/MTB/TŞ) | ENHANCEMENT | Should | S | `tier_of` logic mirrored (`ELO_RPT.SUPER`, VERIFIED) | `tournaments.category`, history | Tier mapping identical to `build_ratings.tier_of`; tested |
| F-205 | Development card 3/6/12 months | Elo Δ, percentile Δ, opponent-level Δ, expected-vs-actual trend; "measurable competitive change" only | ENHANCEMENT | Should | M | A-01, A-02, A-06 | history, `adj_pct` history (**NEEDS INVESTIGATION**: only the current `adj_pct` is stored) | Periods with < 5 matches say so; no technique wording |
| F-206 | Milestones | Career-high Elo, first win vs a +150 opponent, first main-draw win, first final/title, 50/100 matches | NEW FEATURE | Could | S–M | F-102, A-08 | history, `finalsOf`, matches | Each milestone links to its match; deterministic |
| F-207 | Player DNA (competitive profile) | Structured, evidence-labelled profile from F-201…F-205: confirmed patterns / possible tendencies / unknown (needs match-level data) | NEW FEATURE | Could | M | F-201…F-205, A-00 | as above | Never shows style or technique; every item cites metric, n, confidence |
| F-208 | Around my level (discovery) | Players with Elo within ±75 and birth year ±1, same gender, active 365 d; sortable; "follow" and "compare" actions | NEW FEATURE | Should | S–M | F-102, A-09 | `player_ratings` (core DB, in browser) | Runs fully in sql.js; excludes inactive players; ≤ 50 rows |
| F-209 | Similar trajectories | Players whose Elo at the same age was similar 12 months ago, and where they are now | NEW FEATURE | Not now | M–L | A-10 (method **NEEDS INVESTIGATION**: exact ages are formula-only, so year granularity must be used) | history, birth year | Uses birth year only; documented uncertainty |

## 4. Tournament intelligence (Phase 3)

| ID | Feature | Description | Classification | Priority | Complexity | Dependencies | Data | Acceptance (summary) |
|---|---|---|---|---|---|---|---|---|
| F-301 | Tournament opportunities for my player | List open/upcoming tournaments matching the followed player's category, with registration and withdrawal deadlines; one tap to the existing Analiz with the player preselected | ENHANCEMENT + ARCHITECTURE REQUIRED (small) | Should | M | F-102; a **reliable upcoming source**: the stored "güncel" rows are all cancelled (VERIFIED 15 Dec 2026), so a worker route reading ikort's current-tournament list live (same pattern as `/ikort/tournament/{id}`) is needed — **NEEDS INVESTIGATION** of the ikort page | live ikort list via worker; deadlines (`reg_close_date`, `withdraw_date`, VERIFIED in web DB); Analiz routes | Shows only categories the player may enter (birth-year rule); hides cancelled events; opens Analiz prefilled |
| F-302 | History in similar events | The player's results by tier and city over 12 months, next to the field strength of the target tournament | ENHANCEMENT | Could | S–M | F-204, `fieldStrength` (VERIFIED) | history, tournaments | Uses the same tier mapping as F-204 |
| F-303 | Opponent scouting card | For any entrant or rival: Elo trend, 12-month form, results by level, H2H/common vs my player. Reuses compare routes | UX UPGRADE | Should | M | F-201, F-202; compare routes | `/elo_report`, `/common`, `/h2h`, `/matchup` | Opens from Analiz rows and the follow list; no new routes |
| F-304 | Ranking simulator | "If X reaches round R at tournament T, the klasman puanı becomes…" | ARCHITECTURE REQUIRED + NEEDS INVESTIGATION | Not now | L–XL | Verified points table per tier/round, counting rules (best N, 52 weeks), expiry; owner decision | `klasman_puan`, live dökümü | Prerequisite: reproduce ≥ 95% of published weekly totals from rules before any UI |
| F-305 | Season planning | Calendar of target tournaments with expected field strength | NEW FEATURE | Not now | L | F-301, a future calendar source | ikort calendar (**NEEDS INVESTIGATION**) | — |

## 5. Coach experience (Phase 4)

| ID | Feature | Description | Classification | Priority | Complexity | Dependencies | Acceptance (summary) |
|---|---|---|---|---|---|---|---|
| F-401 | Squad overview | Table of all followed players: Elo, 3-month Δ, percentile, form, last tournament, upcoming entries; sort and filter; links to dashboard/profile | NEW FEATURE | Could | M | F-102, F-103, F-104 | ≤ 30 players load in < 5 s on D1 (batched `player` calls) or via a new batched route (ARCHITECTURE REQUIRED if slower) |
| F-402 | Coach / family report PDF | Printable single-player report using the `cmpPdf` print pattern | NEW FEATURE | Could | M | F-205, F-201 | Same numbers as on screen; prints on A4 |

## 6. Platform, AI and data (Phase 5 and enabling work)

| ID | Feature | Description | Classification | Priority | Complexity | Dependencies | Acceptance (summary) |
|---|---|---|---|---|---|---|---|
| F-501 | Family development report (monthly) | Rule-based report: status, changes since last report, significant wins/losses, areas to monitor; optional AI narrative via the F-106 pattern | NEW FEATURE | Could | M | F-103, F-205, F-106 | Generated on demand in the browser; no e-mail infrastructure in the MVP |
| F-502 | AI tennis assistant | Questions answered by calling curated analytics functions (no SQL from user text) in the worker, with facts, n and confidence in the answer | ARCHITECTURE REQUIRED | Not now | XL | F-106 proven; the curated function catalog = A-01…A-10; Groq quota (1000 req/day, `cloudflare-worker.js`) | Every answer lists its function calls; refuses technique questions |
| F-503 | Push / e-mail notifications | Alerts for followed players | ARCHITECTURE REQUIRED | Not now | XL | Accounts or contact storage, privacy review, a scheduled sender | Owner decision first |
| F-504 | Privacy-friendly usage measurement | Aggregate page-view/event counts without personal data (e.g. a cookieless counter or worker-side aggregate counts) | ARCHITECTURE REQUIRED | Must (before judging Phase 1) | S–M | Owner decision on tool and privacy text | No cookies, no player ids in events, documented in `docs/SECURITY.md` |
| F-505 | Identity duplicate resolution | Owner-reviewed merges of same-child id pairs (45 candidates) via an override file, applied in `build_db`/`build_ratings` | ENHANCEMENT (data) | Should | M | Owner decisions per pair; a rating rebuild (deterministic) | Merged histories rate as one; `identity_check` counts drop; backtest neutral or better |
| F-506 | Surface-specific Elo | Separate or blended surface ratings | NEEDS INVESTIGATION | Not now | L | Backtest with `work/backtest.py` extension; `tournaments.surface` | Only if test log-loss improves (`CLAUDE.md` invariant 3) |
