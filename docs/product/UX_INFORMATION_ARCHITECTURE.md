# Tennos — UX & Information Architecture

Status: PROPOSED, 15 Dec 2026. Incremental: every existing screen stays. New screens reuse
existing routes and components (`work/web/index.html`). UI copy stays in Turkish.

## 1. Current navigation (VERIFIED `index.html` `<nav id="nav">`)

`Özet (#/)` · `Oyuncular (#/rankings)` · `Turnuvalar (#/tournaments)` · `Kulüpler (#/clubs)` ·
`Karşılaştır (#/compare)` · `Analiz (#/analysis)`

Deep routes: `#/player/{id}` (`?elo=1` opens the Elo raporu), `#/tournament/{id}`,
`#/club/{id}`, `#/players`. There is no personal route.

## 2. Proposed navigation

```mermaid
flowchart TD
  Home["Özet #/ — becomes 'Oyuncum' when a player is followed (F-101)"]
  Home --> Me["Oyuncum: dashboard of the 'mine' player"]
  Home --> Gen["General insights (existing home, F-014) — below the dashboard"]
  Nav[Main navigation] --> Home
  Nav --> Follow["Takip (F-102): followed players; squad table later (F-401)"]
  Nav --> Players["Oyuncular #/rankings (existing)"]
  Nav --> Tours["Turnuvalar #/tournaments (existing) + 'Açık turnuvalar' tab (F-301)"]
  Nav --> Cmp["Karşılaştır #/compare (existing)"]
  Nav --> An["Analiz #/analysis (existing)"]
  Nav --> Clubs["Kulüpler #/clubs (existing; moved to the overflow menu on mobile)"]
  Me --> Profile["Profil #/player/id (existing, with summary strip F-104)"]
  Profile --> Elo["Elo raporu (existing)"]
  Me --> Dev["Gelişim section (F-205, F-201–F-204)"]
  Me --> Peers["Seviyemdekiler (F-208)"]
  Me --> Opp["Açık turnuvalar → Analiz prefilled (F-301)"]
  Opp --> An
  Peers --> Cmp
```

**Rationale.**
- Families get one destination ("Oyuncum") without losing the analyst routes.
- "Takip" makes the follow list visible and is the seed of the coach view.
- Clubs are lowest in family value (`PRODUCT_GAP_ANALYSIS.md` F-013), so they move to the
  mobile overflow only; the desktop navigation keeps them.

## 3. Screen inventory

| Screen | Primary user | Purpose / question answered | Key information | Main actions | Reused | New | Empty / loading / error | Mobile |
|---|---|---|---|---|---|---|---|---|
| **Oyuncum (dashboard)** F-101 | Family | "Where is my child today, and what changed?" | Status strip (age percentile, Elo + 3-month Δ, official position, form); since-last-visit digest; last tournament card; development summary; next tournament action | Open profile, Elo raporu, compare with a rival, Analiz for an open tournament, unfollow | `player` route, last-tournament card logic, form band, `cat_stats` gauge, tooltips | Dashboard layout, F-103 digest, F-104 tiles | **Empty:** "Oyuncunuzu bulun ve takip edin" + search. **Loading:** skeleton tiles (the existing `.loading` pattern). **Error:** the existing worker-fallback message; tiles show "veri alınamadı" individually | Single column; status tiles 2×2; digest collapsible; ≤ 1 screen to the first insight |
| **Takip** F-102 / F-401 | Family, coach | "Who am I following and how are they doing?" | Name, club, Elo, Δ since the last visit, last match date | Set "mine", remove, compare two, export/import | rankings row renderer (`rankTable`) | follow store, export code | **Empty:** explain following. **Error:** storage disabled → message | Card list instead of a table |
| **Profil** (existing) | Both | "Full detail of one player" | Existing content | Existing + follow | All existing | Summary strip at the top (F-104), follow button | Existing | Existing responsive rules; strip stacks |
| **Gelişim** (section of the dashboard and profile) F-205/F-201–F-204 | Family, coach | "Is the player progressing, against whom, where?" | 3/6/12-month Elo Δ, percentile, expected vs actual, opponent-level bands, tier results, close matches — each with n and a confidence label | Switch period; open the Elo raporu | Elo raporu band table, compare G-M logic | Shared metric functions | Below the minimum sample: "Yeterli veri yok" per tile | Period switch as segmented control |
| **Seviyemdekiler** F-208 | Family, player | "Who is around my level and age?" | ≤ 50 peers: Elo, birth year, club, last match | Follow, compare | rankings filters, core-DB SQL | peer query (A-09) | **Empty:** "Benzer seviyede aktif oyuncu yok" | Card list |
| **Açık turnuvalar** F-301 | Family, coach | "Which open tournaments fit us?" | Eligible categories, dates, deadlines, field strength once entries exist | Open Analiz prefilled | tournaments list, Analiz | eligibility filter, upcoming source (I-3.1) | **Empty:** "Şu an açık turnuva bulunamadı"; cancelled events hidden | List |
| **Rakip kartı** F-303 | Family, coach | "Who is this opponent?" | Elo trend, 12-month form, opponent-level bands, H2H/common vs my player | Full compare | compare routes | card layout | Unrated opponent → caveat text (existing compare caveats) | Bottom sheet |
| **Analiz** (existing) | Coach, family | Field strength, probabilities, path | Existing | Existing | All | Entry from the dashboard with params | Existing | Existing |
| **Karşılaştır / Turnuvalar / Kulüpler / Oyuncular** | Both | Existing | Existing | Existing + follow buttons | All | Follow button | Existing | Existing |
| **Yardım** F-105 | Family | "What does this number mean?" | Elo, klasman, percentile, probability, confidence | — | tooltip pattern | help page | — | — |
| **Coach squad** F-401 (Phase 4) | Coach | "How is my squad?" | Table of followed players + alerts | Sort, open dashboards | Takip | squad columns | ≤ 30 players; progress indicator | Horizontal scroll on the table |
| **AI assistant** F-502 (Not now) | Both | Free questions | — | — | — | — | — | — |

## 4. User journeys

### 4.1 Family: first visit → habit

```mermaid
sequenceDiagram
  participant P as Parent
  participant T as Tennos
  P->>T: Opens site (Özet)
  T-->>P: Generic home + "Oyuncunuzu takip edin"
  P->>T: Searches child, taps "Takip et · Benim oyuncum"
  T-->>P: Oyuncum dashboard (status strip, last tournament)
  Note over T: Snapshot saved locally (F-103)
  P->>T: Returns after the weekend tournament
  T-->>P: "Son ziyaretinizden beri: 3 maç, 2G 1M, Elo +38, yaşıtlarına göre %88 → %90"
  P->>T: Taps an opponent → Rakip kartı → Karşılaştır
  P->>T: Taps "Açık turnuvalar" → Analiz prefilled
```

### 4.2 Family: tournament decision
Oyuncum → Açık turnuvalar (eligible only) → Analiz (field strength, KS-vs-Elo, path)
→ follow a likely opponent → Rakip kartı.

### 4.3 Coach: preparing a weekend
Takip (squad) → sort by upcoming entries → Analiz per player → Rakip kartı for likely
round-1/2 opponents → print a report (F-402, Phase 4).

## 5. Family experience rules

1. **Lead with the age-fair percentile, not raw Elo.** Elo rises with age (`docs/ELO_MODEL.md`
   drift), so raw Elo alone misleads.
2. **One sentence per tile**, with n and a confidence label (A-00). No tables on the
   dashboard.
3. **Facts first, interpretation second**, visibly separated ("Gözlenen" / "Yorum").
4. **Never** show style or technique wording.
5. **Every summary links to the existing detail** (profile, Elo raporu, compare, Analiz).

## 6. Coach experience rules

- Same metrics, denser layout (tables, sortable).
- Bulk views must not multiply D1 reads without caching (the `/db/*` edge cache keyed by data
  version, VERIFIED `cloudflare-worker.js`).

## 7. Reusable components (VERIFIED in `index.html`)

| Component | Function(s) | Reused by |
|---|---|---|
| Stat card / gauge | profile cards, `/cat_stats` gauge | F-104 |
| Form band | profile "Son Form Bandı" | F-101 |
| Last-tournament card | `lastT` in `player()` | F-101, F-103 |
| Match line / card | `matchCard`, `upsetBadge` | F-103 digest |
| Rankings table | `rankTable`, `pagerHtml` | Takip, F-208 |
| Compare basket | `addToCmp`, `renderCmpBar` | F-208, F-303 |
| Elo raporu bands | `drawEloReport` area | F-201 |
| Rule-based text helpers | `trGen`, `trDat`, `cmpAnalysisHtml` patterns | F-104, F-501 |
| AI flow with number check | `cmpAiRun`, `cmpAiCheck` | F-106, F-501 |
| Print-to-PDF | `cmpPdf` | F-402, F-501 |
| Tooltips | `title`/`data-tip` → `.tt` | F-105 |

## 8. Mobile-first considerations

- Design the dashboard at 390 px first; the current CSS breakpoints are 640/700/760/980 px
  (VERIFIED `@media` rules).
- The first insight must be above the fold; charts are below and collapsed by default
  (Chart.js loads lazily where possible).
- Touch targets ≥ 44 px for follow and compare actions.
- Offline/slow networks: the core DB is cached after the first load (sql.js boot). The
  dashboard shows core-DB facts (rank, Elo, percentile) before the D1 route returns match
  detail.
- Accessibility: every color-coded W/L also has text (G/M); the existing tooltips must stay
  reachable by focus.
