# Devpost draft: ResearchForge

Status: **final draft, not submitted.** The app, repository and video links are live; the blog post is optional.

**Category:** Frankenstein
**Tagline:** Check that a research project's claims, data, units and boundary conditions agree, and recompute the numbers, before it ships.

## Inspiration

A research result can be wrong without any single number being wrong. A unit is mislabelled, a parameter in the table differs from the one in the data log, a data file changes after it was reviewed, a model is applied to the wrong boundary condition, or a claim has no evidence behind it. Each error is easy to check once. Nobody checks all of them together, by hand, for every claim.

## What it does

ResearchForge loads a small project (claims, evidence, datasets, equations, parameters, boundary conditions, figures) and runs 29 consistency rules. Every result is `PASS`, `WARNING`, `FAIL` or `NOT_VERIFIED`. An invalid value (a missing cell, a parameter that is not a finite number) is reported with its location and never passes silently.

- **Evidence graph.** Claims depend on evidence, data, equations, parameters and boundary conditions. A claim takes the worst status of everything it depends on. The graph shows broken chains.
- **Numerical verification.** It evaluates the equation with units on the real data, compares prediction and measurement (RMSE, normalised RMSE, maximum relative error) and fits a line with residuals. Equations are parsed by a whitelist evaluator, never `eval`; a malformed equation is rejected with a message and does not crash the app. Every page shows the numerical check, the status of the claim and the overall audit status side by side, because a claim can fail while its numbers agree.
- **Consistency audit.** Missing evidence, missing file, changed SHA-256, invalid values, parameter mismatch, dimension mismatch, boundary-condition mismatch, duplicate IDs, tolerance exceeded, untraceable figures.
- **Fix and recompute.** Correct a parameter, a link or an evidence record in the UI. All checks run again and the statuses update.
- **Report.** Markdown, JSON and HTML reports with file hashes, the computations run, all findings, unfinished verifications, the edit log and software versions.

Two synthetic demo projects (a cantilever beam that behaves as a linear spring) ship with the app. `DEMO_CLEAN` passes every check. `DEMO_CONFLICT` has eleven planted defects. All demo data are labelled `SYNTHETIC DEMO DATA`.

PASS means the automated rules passed. The software does not prove that a theory is correct, and it says so on screen and in every report.

## The Frankenstein argument

ResearchForge stitches together parts that normally live in different tool categories:

- dimensional analysis (Pint) running **inside** an equation evaluator that parses user formulas safely,
- numerical recomputation (NumPy, SciPy),
- file integrity and provenance (SHA-256 pinning, source chains in a NetworkX graph),
- interactive plots (Plotly) whose points carry their data row and source file hash,
- property-based tests (Hypothesis) that attack the same consistency rules the app enforces.

Each piece exists in established tools such as Pint, notebook testing tools, DataLad and Code Ocean. We do not claim to have invented any of them, and we do not claim that nothing similar exists. In the tools we compared, we did not find one that links claims to evidence, checks units and boundary conditions, recomputes the numbers and visualises the result in one review pass. That combination is what this project offers.

ResearchForge does **not** read prose or extract claims with language models. Claims are structured records.

## How we built it with Kiro

See `docs/KIRO_USAGE_WRITEUP.md`. In short: specs first (requirements in EARS form, design with eleven correctness properties, tasks), three steering files, a test-on-save hook, Hypothesis tests derived from the design properties, and a test that runs the real Streamlit app. Only Kiro IDE was used to build the application. Two other AI agents then reviewed the first release candidate (twelve reference test cases from private research material, which Gemini ran, and an independent review by Gemini), and a third (ZCode) fixed the four major defects that the review found and wrote their regression tests for the second release candidate. The review of that candidate found two regressions in the fix (a parameter without a value read as zero; a tolerance that was not checked), and ZCode fixed them for the third release candidate. The finished app has no AI component: AI-assisted development, no runtime AI.

## Challenges

- Keeping the audit honest: a numerically good verification can still belong to a failing claim. We separate the status of a verification (numbers) from the status of a claim (numbers, evidence, data identity, boundary conditions). The independent review found that one page still showed an unqualified green PASS next to a failing claim; the page and the reports now show three labelled statuses.
- Making the demo real: every status is computed on page load. A test checks the committed demo files against the generator, byte for byte, because a changed line ending would change a SHA-256.
- Tooling: the IDE terminal returned unreliable exit codes, so every action was scripted to write a log that we then read.

## Accomplishments

- 474 automated tests pass on the third release candidate (`docs/logs/pytest_latest.json`): the 261 of the first candidate, none removed, plus 171 and 42 regression tests for the defects and the regressions that the two independent reviews found. They include independent recomputation of the beam deflection with plain arithmetic, all 24 orders of fixing four defects, and property-based tests.
- A guided workflow from load to export that a judge can finish in about five minutes.

## What we learned

Writing the check codes and the correctness properties first made the tests nearly mechanical. It also exposed gaps the spec had not covered (an empty project passing, a dataset that cannot be cross-checked).

## What's next

Import from common data-log formats, combining several data files in one figure, uncertainty propagation, more equation families, richer boundary-condition models, and claim extraction from text as an optional, clearly separated step.

## Built with

Python, Streamlit, Pandas, NumPy, SciPy, Pint, Plotly, NetworkX, Pytest, Hypothesis, Kiro IDE.

## Links

- Hosted app: <https://researchforge-science.streamlit.app/>
- GitHub repository: <https://github.com/Zicheng-Yang/ResearchForge>
- Demo video (YouTube): <https://youtu.be/COyqYZXBwJg>
- Blog post: [to be added]
