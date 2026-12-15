# Feature Specification: [Feature Name]

<!-- How to use: copy to docs/product/specs/F-xxx-short-name.md. Keep the Feature ID from
PRODUCT_FEATURE_CATALOG.md. Label claims VERIFIED / INFERRED / PROPOSED / NEEDS INVESTIGATION.
Delete these comments when done. -->

## 1. Overview
- Feature ID: <!-- e.g. F-104 -->
- Status: <!-- Draft / In review / Approved / In build / Released -->
- Priority: <!-- Must / Should / Could / Not now (PRODUCT_ROADMAP.md §2 score) -->
- Classification: <!-- EXISTING · UX UPGRADE · ENHANCEMENT · NEW FEATURE · ARCHITECTURE REQUIRED · NEEDS INVESTIGATION -->
- Owner:
- Target release: <!-- milestone (M1…M5), not a date until scoped -->

## 2. Problem Statement
What user problem are we solving?
<!-- One paragraph plus evidence: repository path, data count, or user feedback. -->

## 3. Target Users
Who will use this feature?
<!-- Family / coach / player; the main one first. -->

## 4. Goals
What outcomes should this feature achieve?
<!-- Link to metric IDs in PRODUCT_METRICS.md (M-xx). -->

## 5. Non-Goals
What is explicitly outside the scope?
<!-- Always consider: no style/technique claims; no accounts; no Elo constant change. -->

## 6. User Stories
As a [user], I want [capability], so that [benefit].
<!-- Story files: templates/USER_STORY_TEMPLATE.md -->

## 7. User Journey
Describe the complete user flow.
<!-- A Mermaid sequenceDiagram is welcome when the flow has more than 3 steps. -->

## 8. Functional Requirements
- FR-001:
- FR-002:

## 9. UX Requirements
- Screen behavior:
- Navigation: <!-- hash route; entry points (UX_INFORMATION_ARCHITECTURE.md) -->
- Mobile behavior: <!-- 390 px first -->
- Empty states:
- Loading states: <!-- existing .loading pattern -->
- Error states: <!-- worker failure → browser fallback behaviour -->
- Accessibility: <!-- text labels for colour, focusable tooltips -->

## 10. Data Requirements
- Required entities:
- Required fields:
- Data sources: <!-- core web DB / dbcore route on D1 / precompute / localStorage / live ikort via worker -->
- Data quality requirements: <!-- identity_check impact? -->
- Historical data requirements: <!-- klasman_puan is cumulative and irreplaceable: read-only -->

## 11. Analytics & Business Rules
- Definitions: <!-- reference ANALYTICS_SPECIFICATION.md A-xx -->
- Formulas:
- Sample-size rules: <!-- A-00 -->
- Confidence rules:
- Limitations:

## 12. Technical Considerations
- Existing components to reuse: <!-- UX_INFORMATION_ARCHITECTURE.md §7 -->
- New components:
- Backend implications: <!-- worker route? CI deploy via deploy-worker.yml -->
- Database implications: <!-- web DB shape → bump DB_SCHEMA_VER; D1 table/key change → full load (free-plan day) -->
- Python ↔ JS mirror: <!-- dbcore.js ↔ serve.py + parity test (tests/_util.py dbcore_call) -->
- Performance considerations: <!-- D1 reads, edge cache keyed by data version -->
- Security and privacy: <!-- birth year only; never birth dates; no player ids in analytics; AI prompts built server-side -->

## 13. Acceptance Criteria
Given [context], when [action], then [expected result].

## 14. Success Metrics
How will success be measured?
<!-- M-xx with baseline "TO BE MEASURED" if unknown. -->

## 15. Dependencies
What must exist before implementation?

## 16. Risks & Open Questions

## 17. Release Checklist
- [ ] Functional validation
- [ ] Data validation (numbers equal on profile / compare / dashboard for the same data version)
- [ ] UX validation
- [ ] Mobile validation (390 px)
- [ ] Security validation (no birth dates, no personal data in events or prompts)
- [ ] Regression tests (`python3 -m unittest discover -s tests`)
- [ ] Documentation updated (`docs/UI.md`, `docs/ELO_MODEL.md` for new constants, catalog status)
