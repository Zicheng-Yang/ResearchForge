# How Kiro was used to build ResearchForge

Project: ResearchForge, Kiroween 2026, Frankenstein category. This text is a draft for the Devpost "how Kiro was used" field. It states only what the repository and the session logs show.

## Kiro surface

Kiro IDE (the agent chat with file tools, terminal and spec/steering/hook files). Kiro CLI, Kiro Web, Kiro Crew, custom agents, MCP servers and Kiro powers were **not** used for building this project.

## Spec-driven development

Before any source code existed, three spec files were written in `.kiro/specs/researchforge/`:

- `requirements.md`: nine requirement groups in EARS form ("WHEN ... THE SYSTEM SHALL ..."), with a table of every audit check code (RF-EVD-001 and so on) and its failure status.
- `design.md`: architecture, data model, the algorithm of each verification, error handling and eleven correctness properties (P1 to P11) written as statements that a property-based test can check.
- `tasks.md`: the task list by phase.

The code followed the spec. The check codes in `requirements.md` are the codes in `researchforge/auditor.py`, and a test (`test_every_planted_defect_is_detected`) ties each planted defect of the demo to its code. When review found behaviour that the spec did not cover (an empty project returned `PASS`; a dataset without declared parameters could not be cross-checked), the spec table was extended first (RF-CLM-002, RF-PAR-004) and the code and tests followed.

## Steering

Three steering files with `inclusion: always` in `.kiro/steering/`:

- `product.md`: product principles. These fixed the wording rules that shaped the app: PASS never means "proven", unverifiable items are `NOT_VERIFIED`, results are computed and never hard-coded, demo data are synthetic only.
- `tech.md`: stack, the ban on `eval`/`exec`/`compile` for user input, the path-safety rule, and the rule to hash raw bytes.
- `structure.md`: repository layout, and the rule that `.kiro/` must never be ignored.

The ban on `eval` became a design element (`researchforge/safe_expr.py`, a whitelist AST evaluator) and a test that scans the whole package for calls to `eval`, `exec` and `compile`.

## Hooks

`.kiro/hooks/run-tests-on-edit.kiro.hook` runs `pytest -q -x` with the project virtual environment when a file in `researchforge/`, `researchforge/ui/` or `tests/` is saved (trigger `fileEdited`). The file follows the Kiro hook format.

**What happened.** Kiro IDE 1.5.49, development session of 2 December 2026. The figures were read from the IDE log of that session after development ended. Session identifiers, account names and local paths are left out.

- The hook ran **17 times**, from 19:05 to 20:30 UTC. Each run is one "Hook running" line, one "Created ACP session for hook" line and one "completed successfully" line in the IDE log.
- **Approval:** the first 9 runs asked for approval, and each was approved. The last 8 runs started without a prompt.
- **Results of the 17 pytest runs:** 9 passed (exit code 0), 5 stopped at a failing test (exit code 1; `-x` stops at the first failure), 3 found no tests (exit code 5, because `tests/` did not exist yet).

| Run | Start (UTC) | Approval asked | pytest exit code | Outcome | Duration |
|---|---|---|---|---|---|
| 1 | 19:05:22 | yes, approved | 5 | no tests ran | 12 s |
| 2 | 19:09:18 | yes, approved | 5 | no tests ran | 22 s |
| 3 | 19:11:01 | yes, approved | 5 | no tests ran | 31 s |
| 4 | 19:14:17 | yes, approved | 1 | failing test | 94 s |
| 5 | 19:16:08 | yes, approved | 1 | failing test | 73 s |
| 6 | 19:17:38 | yes, approved | 1 | failing test | 12 s |
| 7 | 19:18:23 | yes, approved | 1 | failing test | 13 s |
| 8 | 19:20:02 | yes, approved | 1 | failing test | 26 s |
| 9 | 19:22:33 | yes, approved | 0 | passed | 23 s |
| 10 | 19:27:42 | no | 0 | passed | 20 s |
| 11 | 19:28:07 | no | 0 | passed | 20 s |
| 12 | 19:33:50 | no | 0 | passed | 18 s |
| 13 | 19:34:08 | no | 0 | passed | 18 s |
| 14 | 19:34:28 | no | 0 | passed | 19 s |
| 15 | 19:35:15 | no | 0 | passed | 18 s |
| 16 | 19:36:12 | no | 0 | passed | 21 s |
| 17 | 20:29:49 | no | 0 | passed | 28 s |

- **Side effect:** in this IDE version every run of the hook opened a separate session titled "New Session", and the pytest output went to that session, not to the development chat. The 17 sessions contain no assistant message, so no model request was made in them. The development chat never saw a hook result. That is why the agent wrote `scripts/run_tests.py` and ran the suite through it.

**Current state: disabled.** The hook file in this repository has `"enabled": false`. The change was made on 2 December 2026 at 20:45 UTC, after the last run, and no run happened after it. The change was made outside the IDE while its window was open, and that window had not read the new file when it next looked at an edit event (about 26 minutes later). The files edited then did not match the hook's patterns, so nothing ran, but a window that is already open has to be reloaded before the disabled setting can be relied on there. Do not enable the hook again in Kiro IDE 1.5.49 without expecting the side effect above.

The test runs recorded in `docs/logs/` were started by `scripts/run_tests.py`, not by the hook.

## Property-based testing

`tests/test_properties.py` uses Hypothesis for the data consistency rules of `design.md`: exact lines are recovered by the fit (P1), RMSE properties (P2), unit round trips (P3), the safe evaluator against NumPy (P4), data inside or outside the tolerance pass or fail (P5), any single changed byte fails the hash check (P6), overall status is the maximum severity (P7), any duplicated ID is reported (P8), any declared-parameter mismatch above 1e-6 is reported (P9), the audit is deterministic (P10), and unsafe syntax is never evaluated (P11). The properties found no defect in the implementation. Reasoning about them before the first run did catch one mistake in the test itself: the noise range in P5 was wider than the 5 % tolerance allows for strongly uneven load lists, so it was narrowed to 1 % before the run.

## Working with the agent: what happened

- The Kiro terminal returned `Exit Code -1` and mangled echo for most commands (compare Kiro issues 12544 and 12053). The commands did run. The workaround was to write a small script for every action, let the script write its result to `docs/logs/`, and read that file with the file tool. This is why `scripts/run_tests.py`, `scripts/launch_check.py`, `scripts/take_screenshots.py` and `scripts/audit_demo.py` exist.
- The first full test run had 7 failures: six came from one wrong argument (`height=None`) to Streamlit's dataframe call, found only because the tests run the real `app.py` through Streamlit's `AppTest`. One came from a symbol-order bug in the safe evaluator.
- A separate environment check was run by another AI agent (ZCode) and did not touch the application code. The defects found in review, with their fixes and regression tests, are listed in `delivery/DEFECT_RESOLUTION_REPORT.md`.

## After development: the independent reviews and the later release candidates

This part was not done in Kiro. It is stated here so that the credit is given correctly.

- The first release candidate (`RELEASE_CANDIDATE_R1`, 75 files, 261 tests) was frozen locally on 3 December 2026 (times in UTC). It was then reviewed by two AI agents: twelve reference test cases came from private research material that is not in the repository, and Gemini ran them and reviewed the candidate independently (isolated export of the tagged tree, 261 tests passed, numerical reproduction, eight status scenarios).
- The review found no blocker and four major defects: an unqualified green PASS shown next to a failing claim on one page; a declared parameter written as `NaN` passing a comparison silently; a blank cell in a data file hiding an out-of-range value in the same file; a malformed equation stopping the audit with an uncaught exception.
- A third AI agent (ZCode) fixed these four defects, made small corrections to interface texts and documents, and wrote 171 regression tests (`tests/test_r2_targeted_fixes.py`). The Kiro IDE session was not used for these edits, and the disabled hook did not run. The result was the second release candidate, `RELEASE_CANDIDATE_R2`, with 432 tests.
- Gemini then reviewed the second candidate: three of the four defects passed, and the fourth had introduced two regressions (a parameter without a value in `project.json` was read as 0; the tolerance of a verification was not checked). ZCode fixed these two and wrote 42 regression tests (`tests/test_r3_blocker_fixes.py`). The result is the third release candidate, `RELEASE_CANDIDATE_R3`, with 474 tests. Gemini's final gate review of R3 (3 December 2026) passed: both fixes were reproduced independently through the real `load_project()` path, the 42 regression tests passed, and no new blocker was found (recommendation GO).
- The changes are listed in `.kiro/specs/researchforge/tasks.md`, phases 5 and 6, and in `delivery/DEFECT_RESOLUTION_REPORT.md`, rows 10 to 15.

## Not evidenced

- Kiro credit usage: not recorded in the repository. Read the number from the Kiro dashboard before submission if you want to state it.
- Number of agent turns or the share of code written by the agent: not measured.
- Why the IDE opened a new session for every hook run: observed in the IDE log and in the session list, not investigated further. The hook was not tried in any other Kiro version.
