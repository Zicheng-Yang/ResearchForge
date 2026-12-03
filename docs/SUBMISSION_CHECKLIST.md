# Submission checklist (Kiroween 2026, Frankenstein)

Deadline: **December 4, 2026, 14:00 Pacific** (December 5, 06:00 Beijing time). Rule source: the official rules page as summarised by the coordinating agent. The development agent could not fetch the rules page itself (HTTP 403). Read the live rules before submitting.

Legend: [x] done and evidenced, [ ] open, [owner] needs the repository owner or the user.

## Software

- [x] Working application, runs locally (`python -m streamlit run app.py`). Evidence: `docs/logs/launch_check.json`.
- [x] Automated tests pass. Evidence: `docs/logs/pytest_latest.json`.
- [x] Two synthetic demo projects, labelled `SYNTHETIC DEMO DATA`.
- [x] The four major defects of the independent review of the first release candidate (misleading status badge, NaN parameter passing silently, blank cell hiding an out-of-range value, malformed equation crashing the audit) are fixed in the second candidate, with regression tests. The review of the second candidate confirmed three of them and found a regression in the fourth. Evidence: `delivery/DEFECT_RESOLUTION_REPORT.md`, rows 10 to 13.
- [x] The two regressions that the review of the second candidate found (a parameter without a value in `project.json` read as 0; a tolerance that was not checked) are fixed in the third candidate, with 42 regression tests. Evidence: `delivery/DEFECT_RESOLUTION_REPORT.md`, rows 14 and 15.
- [ ] [owner] Independent targeted review of the third release candidate (`RELEASE_CANDIDATE_R3`) before the push. The second candidate is superseded.
- [ ] [owner] Hosted app URL, free, no login, reachable through the judging period. See `docs/DEPLOYMENT_GUIDE.md`.
- [ ] [owner] Open the hosted app in a private window and run `docs/JUDGE_TEST_INSTRUCTIONS.md` end to end.

## Repository (GitHub, public)

- [x] `LICENSE` (MIT candidate) at the root.
- [ ] [owner] Confirm the licence choice.
- [x] `.kiro/` at the root with specs, steering and a hook. `.gitignore` does not exclude it.
- [x] README with install, run, tests and limitations.
- [ ] [owner] Create the public GitHub repository and push. GitHub must show the MIT licence in the About box.
- [ ] [owner] Check that no private file is in the pushed tree. `delivery/PUBLIC_RELEASE_MANIFEST.txt` lists what is public; the local scan result is `docs/logs/release_scan.txt`, which is not committed.

## Devpost form

- [ ] [owner] Project name, tagline, category Frankenstein. Text in `docs/DEVPOST_FINAL_DRAFT.md`.
- [ ] [owner] Hosted app URL.
- [ ] [owner] GitHub URL.
- [ ] [owner] YouTube URL of the demo video (public, under 3 minutes). Script in `docs/DEMO_VIDEO_SCRIPT.md`.
- [ ] [owner] "How Kiro was used" text. Draft in `docs/KIRO_USAGE_WRITEUP.md`. Add the Kiro credit number from the dashboard if you want to state it.
- [ ] [owner] Optional blog post for the bonus prize: public, third-party platform, published during the submission period, mentions Kiroween 2026. Draft in `docs/BLOG_POST_DRAFT.md`.
- [ ] [owner] Student prize: only if every team member qualifies. Decide yourself.
- [ ] [owner] No login is needed for judges, so no credentials go into the form.

## Video

- [ ] [owner] Record the screen of the running app. Under 3:00. No third-party trademarks or copyrighted music.
- [ ] [owner] Upload to YouTube as public. Check the link while logged out.

## Honesty check before pressing Submit

- [ ] No text says "first", "only", "proves", "validates the science" or "AI-powered".
- [ ] The text says the software has no runtime AI and was built with AI assistance. It names Kiro as the development tool and Gemini and ZCode as review and fix support, and says that the reference test cases came from private research material, as in the README and the Devpost draft.
- [ ] No text claims a feature that is not implemented: combining several CSV files in one figure, reading prose or PDFs, runtime AI reasoning.
- [ ] Every number in the text matches the latest log (`docs/logs/`): 474 tests, 29 consistency rules, 48 packages, the counts and fingerprints of `audit_demo.txt`.
- [ ] The text does not claim more Kiro hook runs than the 17 documented in `docs/KIRO_USAGE_WRITEUP.md`. The hook is disabled in the repository.
