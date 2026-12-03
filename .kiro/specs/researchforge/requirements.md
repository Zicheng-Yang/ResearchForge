# Requirements: ResearchForge

ResearchForge is a Scientific Evidence & Reproducibility Auditor built for Kiroween 2026 (Frankenstein category).
It stitches together an evidence graph, a unit-aware numerical verifier, a rule-based consistency auditor and a
reproducibility report exporter into one local Streamlit application.

All requirements use EARS notation: `WHEN <trigger> THE SYSTEM SHALL <response>`.

## Glossary

- **Project**: a folder containing `project.json` and the CSV files it references.
- **Claim**: a scientific statement that the project asserts.
- **Evidence**: a record that supports a claim and points at a dataset, equation, figure, parameter or external document.
- **Finding**: one result of one automated check. It has a status, a check code, an object ID and a message.
- **Status**: one of `PASS`, `WARNING`, `FAIL`, `NOT_VERIFIED`.
- **Synthetic demo data**: data generated from scratch by `researchforge/demo_builder.py`. It contains no real research data.

## R1. Evidence graph (Module A)

1. THE SYSTEM SHALL model Claim, Evidence, Dataset, Equation, Parameter, Boundary Condition, Figure and Verification Result objects. Each object has a unique ID, a source, a status and relations to other objects.
2. WHEN a project is loaded THE SYSTEM SHALL build a directed dependency graph (NetworkX) from the object relations.
3. WHEN a relation points at an ID that does not exist THE SYSTEM SHALL add a `Missing` placeholder node with status `FAIL` so the broken chain is visible.
4. THE SYSTEM SHALL list claims that have no evidence and evidence whose source chain is broken.
5. THE SYSTEM SHALL render an interactive claim-to-evidence graph in which node colour shows status and hover text shows the object details.

## R2. Numerical verification (Module B)

1. THE SYSTEM SHALL fit a straight line by least squares and report slope, intercept, R², standard error of the slope and residuals.
2. WHEN a claim specifies an equation and a dataset THE SYSTEM SHALL evaluate the equation on the dataset inputs and report RMSE, normalised RMSE and maximum relative error against the measured values.
3. THE SYSTEM SHALL carry units through every calculation with Pint and SHALL convert the prediction to the unit of the measured column before comparing.
4. WHEN the dimensions of an equation result and a measured column differ THE SYSTEM SHALL report `FAIL` with check code `RF-UNT-002` and SHALL NOT compare the numbers.
5. THE SYSTEM SHALL record units, symbols, assumptions and validity range for every equation.
6. THE SYSTEM SHALL evaluate equation strings with a whitelist AST evaluator. THE SYSTEM SHALL NOT call `eval`, `exec` or `compile` on user input.
7. WHEN an input (parameter value, unit, data) changes THE SYSTEM SHALL recompute all verifications from the changed inputs.
8. THE SYSTEM SHALL provide a formula library with at least cantilever tip deflection, cantilever tip stiffness, rectangular second moment of area and Hooke's law, each with a worked recalculation.
9. WHEN a parameter needed by an equation is missing, not a number or not finite THE SYSTEM SHALL NOT evaluate the equation, SHALL report which parameter it is and why, and SHALL NOT report the comparison as passed. A parameter of the manifest without a value (JSON null, or no `value` key) counts as missing and SHALL NOT be read as zero; a value of zero is a value.
10. THE whitelist AST evaluator SHALL reject an expression with a message, and without raising any other exception, WHEN it has a syntax error, a function with the wrong number of arguments, an integer constant or an exponent too large for a floating-point number, a result too large for a floating-point number, a negative base with a fractional exponent, or more operations than the evaluator's limit. Expressions that the evaluator accepted before these rules, other than the rejected cases listed, SHALL give the same values.
11. A tolerance SHALL be a finite number above zero. There is no upper limit. WHEN a claim gives a tolerance that is not usable (NaN, infinity, zero, a negative number, text, a boolean, another type) THE SYSTEM SHALL report it (`INVALID_TOLERANCE`, `FAIL`) and SHALL NOT replace it by another value. WHEN a claim gives no tolerance (JSON null, or no key) THE SYSTEM SHALL use the project default. WHEN the project default is not a finite number above zero THE SYSTEM SHALL refuse to load the manifest and say so.

## R3. Scientific visualisation (Module C)

1. WHEN the user opens a dataset or uploads a CSV file THE SYSTEM SHALL plot the raw data curve with axis titles that contain units.
2. WHERE an equation is selected THE SYSTEM SHALL overlay the theoretical prediction and plot residuals.
3. THE SYSTEM SHALL show figure provenance: dataset ID, file path, SHA-256, source note and boundary condition.
4. THE SYSTEM SHALL support zoom, pan and hover inspection.
5. THE SYSTEM SHALL offer download of the plotted data as CSV and of the figure as interactive HTML.
6. THE SYSTEM SHALL generate every figure from the loaded data at run time. THE SYSTEM SHALL NOT embed pre-drawn images of results.
7. WHEN a data file no longer matches its pinned SHA-256, or has no pinned hash, THE SYSTEM SHALL still draw it (so that the user can inspect it), with a visible banner, points in a warning colour and the hash status in the hover text. (Scope limit: a figure record names one dataset. Combining several data files in one figure is not part of this version.)

## R4. Consistency auditor (Module D)

WHEN the audit runs THE SYSTEM SHALL execute the following checks and emit one finding per check per object.

| Code | Check | Failure status |
|---|---|---|
| RF-EVD-001 | Claim has no evidence | FAIL |
| RF-EVD-002 | Evidence or claim references an unknown ID | FAIL |
| RF-EVD-003 | Evidence is an external document that cannot be machine-checked | NOT_VERIFIED |
| RF-FIL-001 | Dataset file does not exist | FAIL |
| RF-FIL-002 | Dataset path escapes the project folder | FAIL |
| RF-HSH-001 | File SHA-256 differs from the pinned hash | FAIL |
| RF-HSH-002 | No SHA-256 is pinned | WARNING |
| RF-DAT-001 | CSV cannot be read | FAIL |
| RF-DAT-002 | Missing, non-numeric or non-finite values in the data (reported with data row, column and kind of problem), or a parameter value that is missing, not a number or not finite | FAIL |
| RF-DAT-003 | A column used by a record is not in the file | FAIL |
| RF-PAR-001 | Declared parameter value differs from the parameter table, or a declared parameter is not an object or is not a finite number (the reason is stated) | FAIL (NOT_VERIFIED when the declaration has no value) |
| RF-PAR-002 | Equation symbol has no parameter | FAIL |
| RF-PAR-003 | Two parameters share one symbol | FAIL |
| RF-UNT-001 | Unit string cannot be parsed | FAIL |
| RF-UNT-002 | Unit dimension mismatch | FAIL |
| RF-BCX-001 | Dataset boundary condition type is not valid for the equation | FAIL |
| RF-BCX-002 | Boundary condition reference is unknown | FAIL |
| RF-ID-001 | Duplicate ID | FAIL |
| RF-NUM-001 | Computed error exceeds the stated tolerance | FAIL |
| RF-NUM-002 | Verification could not run because an input check failed | FAIL |
| RF-NUM-003 | Input lies outside the equation validity range (column, data set and data rows are named); also reported when the verification is blocked | WARNING |
| RF-NUM-004 | Fit intercept or residual pattern suggests a systematic offset | WARNING |
| RF-FIG-001 | Figure cannot be traced to a dataset and columns | FAIL |
| RF-CLM-001 | Claim has no executable verification | NOT_VERIFIED |
| RF-CLM-002 | Project contains no claims, so nothing was verified | NOT_VERIFIED |
| RF-EQN-001 | Equation rejected by the safe evaluator (unsafe syntax, wrong number of arguments, constant or result too large, no real result), validity rule that cannot be read, uses an undeclared symbol, or records no assumptions | FAIL (WARNING for missing assumptions) |
| RF-EVD-004 | Verification uses a dataset or equation that no evidence record of the claim cites | WARNING |
| RF-BCX-003 | Boundary condition has no type | WARNING |
| RF-PAR-004 | Dataset declares no parameters, so the parameter table was not cross-checked | WARNING |
| RF-INT-001 | A check could not run because the software met a record it does not handle (last line of defence) | FAIL |

Further criteria:

1. THE SYSTEM SHALL assign one overall status: `FAIL` if any finding fails, else `NOT_VERIFIED` if any is not verified, else `WARNING` if any warns, else `PASS`.
1a. THE SYSTEM SHALL NOT report `PASS` when information needed for a check is missing. Missing evidence, verification, pinned hash, boundary condition, assumptions, declared parameters, figure source or claims each produce a non-`PASS` finding.
1b. THE SYSTEM SHALL report a claim as `PASS` only when its own checks and every record in its dependency closure pass. The status of a verification result (numbers only) and the status of the claim (numbers, evidence, data identity, boundary conditions) are different levels.
1c. WHEN a record is in a form that a check does not handle THE SYSTEM SHALL report it with a specific finding where one is defined and otherwise with `RF-INT-001`, and SHALL still run the other checks. THE audit SHALL NOT stop with an uncaught exception and SHALL NOT report `PASS` for a check that did not run.
1d. WHEN invalid cells stop a verification THE SYSTEM SHALL still report the other problems of the same data set that it can check, for example finite values outside the validity range of the equation. Invalid cells SHALL NOT take part in a calculation.
1e. A claim whose numerical check is `PASS` and whose status is not `PASS` SHALL be shown with both statuses in the interface and in every report (see R7).
2. THE SYSTEM SHALL state in the UI and in every report that `PASS` means the automated rules passed. It does not prove a scientific theory.
3. THE SYSTEM SHALL give each non-`PASS` finding a remediation hint.

## R5. Reproducibility report (Module E)

1. THE SYSTEM SHALL export the audit as Markdown and as JSON. THE SYSTEM MAY export HTML.
2. THE REPORT SHALL contain: input sources, file identities with pinned and actual SHA-256, parameters and equations used, computations executed with metrics, all findings, issues, unfinished verifications, input edit log, software versions, UTC run time and a deterministic fingerprint of the audit content.
3. WHEN the same inputs are audited twice THE SYSTEM SHALL produce the same fingerprint.

## R6. Demonstration scenario

1. THE SYSTEM SHALL ship two synthetic projects of a cantilever beam that behaves as a linear spring: `DEMO_CLEAN` and `DEMO_CONFLICT`.
2. THE SYSTEM SHALL label both as `SYNTHETIC DEMO DATA` in the UI and in the manifests.
3. `DEMO_CLEAN` SHALL pass every check.
4. `DEMO_CONFLICT` SHALL contain independently verifiable defects: a mislabelled unit, a dimension error, a parameter mismatch, a boundary condition conflict, missing evidence, an untraceable figure, a stale hash, invalid data cells, a missing file, a duplicate ID and an unverifiable claim.
5. WHEN the user applies the documented corrections to `DEMO_CONFLICT` THE SYSTEM SHALL recompute and show the corrected claims as `PASS`. Defects that need new files remain `FAIL`.
6. THE SYSTEM SHALL compute every demo result at run time. No check result is hard-coded.

## R7. User interface

1. THE SYSTEM SHALL provide six pages: Overview, Evidence Graph, Numerical Verification, Data Explorer, Consistency Audit, Export Report.
2. THE Overview page SHALL start the guided workflow with one click: load, find, trace, edit, recompute, export.
3. THE SYSTEM SHALL write status as text (not colour alone).
4. THE SYSTEM SHALL work without login, API keys or network access. (The interactive HTML file of a figure, a download, loads the Plotly library from a CDN.)
5. WHERE a numerical verification is shown THE SYSTEM SHALL show three labelled statuses together: the numerical check, the status of the claim, and the overall audit status. THE SYSTEM SHALL NOT show an unqualified `PASS` next to a claim whose status is not `PASS`, and SHALL add a note when the numerical check passes while the claim does not.
6. The Claims tables on Overview and on Consistency Audit SHALL show every status in full, including `NOT_VERIFIED`, next to the status of the numerical check.
7. Formulas substituted into the calculator SHALL be shown as code, so that Markdown does not remove multiplication signs.

## R8. Non-functional

1. THE SYSTEM SHALL read and write only inside the project folder and the user's browser downloads.
2. THE SYSTEM SHALL reject dataset paths that are absolute or that escape the project folder.
3. THE SYSTEM SHALL limit uploaded CSV size to 5 MB.
4. THE SYSTEM SHALL run on Python 3.11 to 3.13 with the packages in `requirements.txt`.
5. THE SYSTEM SHALL NOT call any runtime AI service. AI was used during development only.

## R9. Verification of the software itself

1. THE TEST SUITE SHALL cover formulas, normal and abnormal data, unit conversion, parameter and boundary condition inconsistency, recomputation after correction, hash change, CSV import failure, report export and repeatability.
2. THE TEST SUITE SHALL use Hypothesis for the data consistency rules (see `design.md`, section Correctness properties).
3. THE TEST SUITE SHALL include a Streamlit `AppTest` smoke test of the real `app.py`.
