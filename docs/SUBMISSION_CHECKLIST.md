# Submission checklist (Kiroween 2026, Frankenstein)

Deadline: **December 4, 2026, 14:00 Pacific** (December 5, 06:00 Beijing time). Rule source: the official rules page as summarised by the coordinating agent. The development agent could not fetch the rules page itself (HTTP 403). Read the live rules before submitting.

Legend: [x] done and evidenced, [ ] open, [owner] needs the repository owner or the user.

## Software

- [x] Working application, runs locally (`python -m streamlit run app.py`). Evidence: `docs/logs/launch_check.json`.
- [x] Automated tests pass. Evidence: `docs/logs/pytest_latest.json`.
- [x] Two synthetic demo projects, labelled `SYNTHETIC DEMO DATA`.
- [x] The four major defects of the independent review of the first release candidate (misleading status badge, NaN parameter passing silently, blank cell hiding an out-of-range value, malformed equation crashing the audit) are fixed in the second candidate, with regression tests. The review of the second candidate confirmed three of them and found a regression in the fourth. Evidence: `delivery/DEFECT_RESOLUTION_REPORT.md`, rows 10 to 13.
- [x] The two regressions that the review of the second candidate found (a parameter without a value in `project.json` read as 0; a tolerance that was not checked) are fixed in the third candidate, with 42 regression tests. Evidence: `delivery/DEFECT_RESOLUTION_REPORT.md`, rows 14 and 15.
- [x] Independent targeted review of the third release candidate (`RELEASE_CANDIDATE_R3`): Gemini's final gate review passed on 3 December 2026 (both fixes reproduced independently through the real `load_project()` path, 42 regression tests passed, no new blockers, recommendation GO). The second candidate is superseded.
- [x] [owner] Hosted app URL, free, no login: https://researchforge-science.streamlit.app/ (opened and exercised from outside on 3 December 2026). Open it shortly before the judging period so it is awake. See `docs/DEPLOYMENT_GUIDE.md`.
- [x] The hosted app was opened and exercised end to end from outside on 3 December 2026: both demo projects, the first two guided corrections, the three labelled statuses and the three report formats, checked against the reference values of the release candidate (28 external checks passed).

## Repository (GitHub, public)

- [x] `LICENSE` (MIT) at the root. The licence choice was confirmed by the owner; GitHub shows the MIT licence.
- [x] [owner] Licence choice confirmed on 3 December 2026: MIT.
- [x] `.kiro/` at the root with specs, steering and a hook. `.gitignore` does not exclude it.
- [x] README with install, run, tests and limitations.
- [x] [owner] Public repository created and pushed: https://github.com/Zicheng-Yang/ResearchForge (commit `c34bad02...`, tree identical to the third release candidate). GitHub shows the MIT licence in the About box.
- [x] [owner] The pushed tree was checked: it is byte-identical to the third release candidate, and a private-content scan of the exported files found 0 e-mail addresses, 0 local paths and 0 credentials. `delivery/PUBLIC_RELEASE_MANIFEST.txt` lists what is public.

## Devpost form

- [ ] [owner] Project name, tagline, category Frankenstein. Text in `docs/DEVPOST_FINAL_DRAFT.md`.
- [x] [owner] Hosted app URL: https://researchforge-science.streamlit.app/
- [x] [owner] GitHub URL: https://github.com/Zicheng-Yang/ResearchForge
- [x] [owner] YouTube URL of the demo video (public): https://youtu.be/COyqYZXBwJg. Script in `docs/DEMO_VIDEO_SCRIPT.md`.
- [ ] [owner] "How Kiro was used" text. Draft in `docs/KIRO_USAGE_WRITEUP.md`. Add the Kiro credit number from the dashboard if you want to state it.
- [ ] [owner] Optional blog post for the bonus prize: public, third-party platform, published during the submission period, mentions Kiroween 2026. Draft in `docs/BLOG_POST_DRAFT.md`.
- [ ] [owner] Student prize: only if every team member qualifies. Decide yourself.
- [ ] [owner] No login is needed for judges, so no credentials go into the form.

## Video

- [x] [owner] Demo video published: https://youtu.be/COyqYZXBwJg
- [x] [owner] Uploaded to YouTube as public. The link was checked from outside while logged out (HTTP 200, title "ResearchForge — Scientific Evidence & Reproducibility Auditor | Kiroween 2026"). Double-check the running time against the 3:00 limit before submitting.

## Honesty check before pressing Submit

- [ ] No text says "first", "only", "proves", "validates the science" or "AI-powered".
- [ ] The text says the software has no runtime AI and was built with AI assistance. It names Kiro as the development tool and Gemini and ZCode as review and fix support, and says that the reference test cases came from private research material, as in the README and the Devpost draft.
- [ ] No text claims a feature that is not implemented: combining several CSV files in one figure, reading prose or PDFs, runtime AI reasoning.
- [ ] Every number in the text matches the latest log (`docs/logs/`): 474 tests, 29 consistency rules, 48 packages, the counts and fingerprints of `audit_demo.txt`.
- [ ] The text does not claim more Kiro hook runs than the 17 documented in `docs/KIRO_USAGE_WRITEUP.md`. The hook is disabled in the repository.
