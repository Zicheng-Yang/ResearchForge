# Tasks: ResearchForge

Legend: `[x]` done and evidenced by code or a log in `docs/logs/`, `[ ]` open (needs the owner or later work). Results of test runs are in `docs/logs/pytest_latest.json`.

## Phase 0: Specs and steering
- [x] 0.1 Write requirements, design, tasks (`.kiro/specs/researchforge/`)
- [x] 0.2 Write steering files (`.kiro/steering/`)
- [x] 0.3 Add Kiro hook for tests after code edits (`.kiro/hooks/`). The hook file exists and is now disabled. It ran 17 times during development; the runs are listed in the Hooks section of `docs/KIRO_USAGE_WRITEUP.md`.

## Phase 1: Core (P0)
- [x] 1.1 Data model and enums (`models.py`) _R1_
- [x] 1.2 Unit helpers (`units.py`) _R2.3, R4 RF-UNT_
- [x] 1.3 Safe expression evaluator (`safe_expr.py`) _R2.6, P11_
- [x] 1.4 Formula library (`formulas.py`) _R2.5, R2.8_
- [x] 1.5 Numerics (`numerics.py`) _R2.1, R2.2, P1, P2_
- [x] 1.6 Loader, CSV import, hashing, path safety (`loader.py`) _R4, R8_
- [x] 1.7 Verification runner (`verification.py`) _R2.2, R2.7_
- [x] 1.8 Auditor with all RF-* checks (`auditor.py`) _R4_
- [x] 1.9 Evidence graph (`graph.py`) _R1_
- [x] 1.10 Fix functions (`fixes.py`) _R6.5_
- [x] 1.11 Demo builder and two demo projects (`demo_builder.py`, `demo_data/`) _R6_
- [x] 1.12 Report builder (`report.py`) _R5_
- [x] 1.13 Category labels for findings (`labels.py`)

## Phase 2: Interface (P0)
- [x] 2.1 Plot builders (`plots.py`) with per-point row and source hover _R3_
- [x] 2.2 Overview with guided workflow and deep links _R7.2_
- [x] 2.3 Evidence Graph page _R1.5_
- [x] 2.4 Numerical Verification page, calculator, parameter editor _R2_
- [x] 2.5 Data Explorer with CSV upload and downloads _R3_
- [x] 2.6 Consistency Audit page with guided and manual corrections _R4, R6.5_
- [x] 2.7 Export Report page _R5_

## Phase 3: Tests (P1)
- [x] 3.1 Unit tests for formulas, units, numerics, loader
- [x] 3.2 Auditor tests on DEMO_CLEAN and DEMO_CONFLICT (each defect individually)
- [x] 3.3 Correction and recompute workflow tests, with an independent plain-arithmetic oracle
- [x] 3.4 Hypothesis property tests P1 to P11
- [x] 3.5 Report export and repeatability tests
- [x] 3.6 Streamlit AppTest smoke tests of the real `app.py`
- [x] 3.7 Launch check against a real server (`scripts/launch_check.py`, `docs/logs/launch_check.json`)
- [x] 3.8 Browser screenshots with headless Edge (`scripts/take_screenshots.py`, `docs/screenshots/`)
- [x] 3.9 Regression tests after the first QA snapshot (`tests/test_regression_review.py`)
- [x] 3.10a Install from an empty environment on the development machine: a fresh virtual environment, `pip install -r requirements.txt`, `pip check` (`delivery/TEST_RESULTS.md`)
- [ ] 3.10b Second machine or continuous integration (independent QA)

## Phase 4: Release preparation (P1/P2)
- [x] 4.1 README, LICENSE (MIT candidate), .gitignore, .gitattributes, requirements
- [x] 4.2 Deployment guide for Streamlit Community Cloud
- [x] 4.3 Submission documents and video script (drafts)
- [x] 4.4a Release scan script `scripts/release_scan.py` (public), internal freeze script `scripts/make_release_candidate.py` (local tool, not committed), public manifest `delivery/PUBLIC_RELEASE_MANIFEST.txt`
- [x] 4.4b Run `release_scan.py` on the staged files: 0 hard findings (`docs/logs/release_scan.txt`, local file)
- [x] 4.4c Local release candidate: commit and tag `RELEASE_CANDIDATE_R1` (local only, no remote, no push). This commit is the candidate. The commit id, tag and file hashes are recorded outside the committed tree, in `RELEASE_CANDIDATE_STATUS.md` and `delivery/RELEASE_CANDIDATE_R1.json`.
- [x] 4.4d Run the full test suite once on the frozen tree and record it. Run by the independent review (Gemini) on an isolated export of the tagged tree: 261 passed, exit code 0. The record is kept outside the committed tree.
- [ ] 4.5 Public GitHub release (needs the owner's approval and account)
- [ ] 4.6 Streamlit Community Cloud deployment (needs the owner's account)
- [ ] 4.7 YouTube demo video (needs the owner)
- [ ] 4.8 Devpost submission (needs the owner)

## Phase 5: Targeted fixes after the independent review (release candidate R2)

Phase 5 was done with ZCode on 3 December 2026, after the independent review of R1 (Gemini) and twelve reference test cases from private research material. It changes only what that review asked for. The application was built with Kiro (phases 1 to 4).

- [x] 5.1 M1: Numerical Verification and the reports show the numerical check, the status of the claim and the overall audit status, with a note when a claim fails while its numbers pass (`researchforge/ui/pages.py`, `researchforge/report.py`)
- [x] 5.2 M2: a declared parameter that is missing, not a number or not finite is reported and never compared (`researchforge/models.py`, `researchforge/auditor.py`, `researchforge/verification.py`)
- [x] 5.3 M3: invalid cells are reported with data row, column and kind of problem; a blocked verification still reports values outside the validity range (`researchforge/loader.py`, `researchforge/verification.py`)
- [x] 5.4 M4: a malformed equation is rejected with a message and does not stop the audit (`researchforge/safe_expr.py`, `researchforge/auditor.py`); last-line guard `RF-INT-001`
- [x] 5.5 Regression tests for 5.1 to 5.4 (`tests/test_r2_targeted_fixes.py`, 171 tests)
- [x] 5.6 Small interface and document corrections from the same review (calculator text, graph caption, upload source note, hash banner, package and check counts, limitation notes); screenshots re-taken
- [x] 5.7 Local release candidate: commit and tag `RELEASE_CANDIDATE_R2` (local only, no remote, no push). The R1 commit and tag are unchanged. The commit id, tag and file hashes are recorded outside the committed tree, in `R2_RELEASE_STATUS.md` and `delivery/RELEASE_CANDIDATE_R2.json`.
- [x] 5.8 Independent targeted review of R2 (Gemini): M1, M3, M4 and Quick Test 9 pass. M2 fails for two regressions of the fix; they are handled in phase 6.

## Phase 6: The two regressions that blocked R2 (release candidate R3)

Phase 6 was done with ZCode on 3 December 2026, after the independent review of R2 (Gemini). It changes only what that review asked for.

- [x] 6.1 A parameter without a value in `project.json` (null, or no `value` key) is kept as missing and never read as 0; a real zero stays a value (`researchforge/models.py`)
- [x] 6.2 A tolerance must be a finite number above zero. One that is given but not usable is reported and never replaced; a claim without a tolerance uses the project default; a project default that is not usable is refused at load (`researchforge/models.py`, `researchforge/verification.py`)
- [x] 6.3 Regression tests for 6.1 and 6.2, each loading a manifest from disk (`tests/test_r3_blocker_fixes.py`, 42 tests)
- [x] 6.4 Local release candidate: commit and tag `RELEASE_CANDIDATE_R3` (local only, no remote, no push). The R1 and R2 commits and tags are unchanged. The commit id, tag and file hashes are recorded outside the committed tree, in `R3_RELEASE_STATUS.md` and `delivery/RELEASE_CANDIDATE_R3.json`.
- [ ] 6.5 Independent targeted review of R3
