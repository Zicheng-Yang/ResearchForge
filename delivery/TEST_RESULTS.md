# Test results

Status: **R3. The full suite was run by ZCode on the final source of release candidate R3, before it was frozen (3 December 2026, 17:43 UTC). Gemini's final gate review of R3 (3 December 2026) reproduced both fixes independently through the real `load_project()` path, ran the 42 regression tests (42 passed), found no new blocker and recommended publication (GO).**

How the three candidates got here:

- R1: 261 tests. The full suite passed in the independent review (Gemini, isolated export of the tagged tree). The review listed four major defects.
- R2: 432 tests. ZCode's full runs and the frozen-tree run passed; Gemini's targeted run passed (284 tests). The review of R2 passed M1, M3, M4 and Quick Test 9, and failed M2 for two regressions introduced by the R2 fix: a parameter without a value in `project.json` was read as 0, and the tolerance of a verification was not checked.
- R3: 474 tests. The two regressions are fixed; 42 regression tests were added.

## 1. Latest full run

Source: `docs/logs/pytest_latest.json`, written by `scripts/run_tests.py`. The complete pytest output, `docs/logs/pytest_latest.txt`, is a local file of the development machine and is not committed.

| Item | Value |
|---|---|
| Command | `python scripts/run_tests.py`, which runs `python -m pytest -q --tb=short -p no:cacheprovider` from the project root |
| Shell | Command tool of ZCode on Windows (`cmd.exe`). The script sets the working directory to the project root itself. |
| Python | 3.13.1 (CPython) on Windows 10, build 19045 |
| Exit code | 0 |
| Passed | 474 |
| Failed / errors / skipped / xfailed / xpassed / warnings | 0 / 0 / 0 / 0 / 0 / 0 |
| Duration | 22.05 s as reported by pytest; 24.88 s for the whole `run_tests.py` call as measured by that script |
| Finished (UTC) | 2026-12-03T17:43:03Z |
| Run by | ZCode (engineering support). The Kiro hook is disabled and was not used. |

Source state at the run: the files under `researchforge/`, `tests/` and `demo_data/` were not changed after this run. They are the files of the R3 commit. No test was deleted, skipped, given a looser tolerance or changed for this run. The 432 tests of R2 are the same files, unchanged; `git diff RELEASE_CANDIDATE_R2 RELEASE_CANDIDATE_R3 -- tests/` shows only the new file.

### Where the 474 come from

| File | Tests | Change since R2 |
|---|---|---|
| `tests/test_app_smoke.py` | 10 | none |
| `tests/test_audit_demos.py` | 51 | none |
| `tests/test_loader.py` | 31 | none |
| `tests/test_numerics_formulas.py` | 32 | none |
| `tests/test_properties.py` | 15 | none |
| `tests/test_r2_targeted_fixes.py` | 171 | none |
| `tests/test_r3_blocker_fixes.py` | 42 | new in R3 |
| `tests/test_regression_review.py` | 60 | none |
| `tests/test_units_safe_expr.py` | 39 | none |
| `tests/test_workflow.py` | 23 | none |
| Total | 474 | 432 + 42 |

### The 42 new tests

Every case writes a manifest to disk and loads it with `load_project()`, the path a real `project.json` takes.

| Group | Tests | What they hold fixed |
|---|---|---|
| A, a parameter without a value | 10 | `"value": null` or no `value` key is loaded as "missing", not as 0. The parameter is reported (`INVALID_PARAMETER_VALUE`), never compared, and every claim that needs it fails with a blocked verification. A parameter that no equation uses still fails the audit. A real zero stays a value (`PARAMETER_OK`, compared with the data log). A unit-only correction does not give the parameter a value. A missing value survives save and reload. The app shows such a project without an exception. |
| B, the tolerance of a verification | 31 | Infinity (also written as `1e999`), NaN, a negative number, zero, `true` and `false`, text, a list or an object is reported as `INVALID_TOLERANCE` and never replaced by another value. A claim without a tolerance (null or no key) uses the project default. A project default that is not a positive finite number is refused when the manifest is loaded. A large tolerance is legal (the interface has no upper limit). |
| The two demo projects | 1 | `DEMO_CLEAN` keeps fingerprint `c52cb6c905f7531a`; `DEMO_CONFLICT` keeps its counts. All tolerances are 0.05, as before. |

Checked against the previous candidate: on the R2 source, 31 of the 42 tests fail and 11 pass. The 11 are the cases whose result must not change: a legitimate zero, a tolerance of text or of another type that R2 already reported, a large tolerance, a project default written as numeric text, the demos, and the helper function itself. For that check only, the new helper `positive_number` had to be added to the copy of the R2 source, because the test file imports it.

The test file was written in one pass. Its first run had 2 failing tests, both with a wrong expectation in the test: a blocked linear fit keeps the metrics of the fit itself (the slope), and only its comparison with the theory is blocked. The expectation was corrected in the test; the code was not changed for it.

### Targeted run on the final source

Run by ZCode after the full run, on the same source: both regression files plus the five original files that cover the same code (`test_workflow.py`, `test_audit_demos.py`, `test_loader.py`, `test_regression_review.py`, `test_properties.py`): **393 passed, 0 failed, 0 warnings, exit code 0, 24.72 s**, finished 2026-12-03T17:46:06Z.

### Versions in this run

| Package | Version | Package | Version |
|---|---|---|---|
| streamlit | 1.68.0 | plotly | 7.2.0 |
| pandas | 3.1.2 | networkx | 3.7 |
| numpy | 2.5.5 | pytest | 9.2.0 |
| scipy | 1.18.1 | hypothesis | 6.170.27 |
| pint | 0.26.2 | | |

These are the versions of the R1 and R2 runs. `requirements.txt` was not changed for R2 or R3.

48 packages are installed from `requirements.txt`: `pip freeze` lists 48. `pip list` shows 49 because it includes pip itself. `pip check` in the same environment at 15:45 UTC on 3 December 2026: "No broken requirements found."

## 2. The two tests that failed in an earlier run

Names, what was changed and the re-run output are in `delivery/DEFECT_RESOLUTION_REPORT.md`, section "The two tests that failed in the independent environment check". Both are among the 261 and are unchanged in R2 and R3.

- Full suite, 2 December 2026, 21:27:55 to 21:28:31 UTC (R1 source): 261 passed, 0 failed, exit code 0.
- Targeted run, 2 December 2026, 21:29 UTC, same source: 7 passed in 1.34 s.
- Independent reviews of R1 and R2 (Gemini): both tests pass. The two-level status rule is accepted.

## 3. Clean environment (task 3.10a)

Done on 2 December 2026 on the development machine, in a second virtual environment, for R1. The existing `.venv` and the system Python were not touched.

| Step | Result |
|---|---|
| New virtual environment, Python 3.13.1 (`py -3.13 -m venv`), pip 24.3.1 | Created, 10 s. Only pip was installed before the next step. |
| `python -m pip install -r requirements.txt` | Exit code 0, 111 s, 48 packages installed. The nine direct dependencies resolved to the versions in section 1. |
| `python -m pip check` | Exit code 0, "No broken requirements found." |
| Same install resolved again from the package index, local cache not used, nothing installed (dry run) | Exit code 0 for this machine (Windows, CPython 3.13) and for the cloud's platform (Linux x86-64, CPython 3.13, binary wheels only). |
| App started in this environment from the working tree, before the commit | Passed. `/_stcore/health` answered HTTP 200 with `ok` after 7 s, `/` answered HTTP 200. The guided clean demo loaded `DEMO_CLEAN` (35 checks `PASS`, nothing else), the verification plot and the three export buttons rendered without an exception. The server was then stopped: exit code 0, port closed. |
| Full suite on the frozen tree in this environment | Run by the independent review (Gemini), in an isolated export of the tagged tree, with the development environment: 261 passed, exit code 0. Not repeated in the second environment. |
| R2 and R3 | **Not repeated.** `requirements.txt` is unchanged and the nine direct dependencies resolved to the same versions in the R2 and R3 runs (section 1), so the install result of R1 still applies to the same package set. The R2 and R3 sources were tested in the development environment only. |

## 4. What the dependency pins mean for Streamlit Community Cloud

`requirements.txt` sets lower bounds only, so the build system decides which versions are installed.

- With a current Linux (glibc 2.28 or newer) the resolution gives the versions in section 1.
- The Linux wheels of pandas 3.1.2, NumPy 2.5.5 and SciPy 1.18.1 need glibc 2.28 or newer (PyPI, 2 December 2026). On a build system with an older glibc, pip installs pandas 2.3.2, NumPy 2.2.6, SciPy 1.16.3, Pillow 12.2.0 and pyarrow 20.0.0 instead.
- That second set was tested in a third virtual environment on this machine, with the **R1 source**: `pip check` clean, full suite **261 passed, 0 failed, exit code 0, 30.39 s**. It was not re-run for the R2 or R3 source.
- All runs were made on Windows. No Linux run exists.

No change to `requirements.txt` was needed for this.

## 5. What this does not show

- No claim is made that R3 has passed acceptance. The independent targeted review of R3 has not started.
- The R3 suite ran on Windows with Python 3.13.1, in the development environment. Python 3.12, Linux, the cloud platform and the second dependency set were not used for a run of the R3 source.
- The nine-step guided correction and the two demo projects are covered by tests; other projects, in particular real measurement data, were not used.
- Two features that the first review asked about are not implemented and are listed as limitations, not as tests: combining several data files in one figure, and blocking the use of data whose hash does not match (they are marked and announced instead).
- One test changed its expected value during development, before R1 (`test_recompute_after_each_correction_changes_results`). This is documented in `delivery/DEFECT_RESOLUTION_REPORT.md`.
