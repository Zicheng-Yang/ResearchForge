# ResearchForge

**Scientific Evidence & Reproducibility Auditor.** Built for Kiroween 2026, Frankenstein category.

ResearchForge checks whether the claims, data files, equations, parameters, boundary conditions and figures of a small research project agree with each other, and recomputes the numbers with units. It shows what it found, traces each problem back to its source, lets you correct the inputs, recomputes, and exports a reproducibility report.

> **What a PASS means.** PASS means the automated consistency rules passed on the supplied inputs. It does not prove that a scientific theory is correct. Anything the software cannot check is reported as `NOT_VERIFIED`.

> **All demo data are synthetic.** The two demo projects (`DEMO_CLEAN`, `DEMO_CONFLICT`) were generated from scratch by `researchforge/demo_builder.py` and are labelled `SYNTHETIC DEMO DATA`. They contain no real measurements.

> **AI disclosure.** The software was developed with AI assistance in Kiro (specs, steering, hooks, agent-written code). Before the second release candidate it was reviewed by other AI agents: twelve reference test cases came from private research material that is not part of the repository, Gemini ran them and reviewed the first release candidate independently, and ZCode fixed the four major defects that this review found for the second candidate, and the two regressions that the review of the second candidate found for the third. The running application contains no AI model, calls no AI service and needs no API key.

## Try it in three minutes

1. Open the app (local command below, or the hosted link in the Devpost submission).
2. On **Overview**, press **Start guided demo: DEMO_CONFLICT**. The app loads a synthetic cantilever-beam project that has defects planted in its records and runs the audit.
3. On **Consistency Audit**, read the findings. Select one under **Trace an issue to its source** to see which claims depend on the faulty record.
4. Open **Evidence Graph** to see the claim to evidence to data chain, with failing records coloured.
5. Press **Apply next correction** a few times (or **Apply all remaining**). After each step the audit and all numerical verifications are recomputed.
6. Open **Numerical Verification** to see the data, the theory curve, the residuals and the metrics. Each verification shows three labelled statuses: the **numerical check** (do the recomputed numbers meet the tolerance), the **status of the claim** (the worst status of the numerical check and of every record the claim depends on) and the **overall audit status**. A claim can be `FAIL` while its numerical check is `PASS`; the page then says so. Change a parameter on the *Edit inputs and recompute* tab and watch the statuses change.
7. Open **Export Report** and download the Markdown, JSON or HTML report.

Deep links for reviewers: `?demo=DEMO_CONFLICT&page=Consistency%20Audit` (pages: Overview, Evidence Graph, Numerical Verification, Data Explorer, Consistency Audit, Export Report).

## Install and run

Requirements: Python 3.11 to 3.13 (tested with 3.13.1).

```bash
python -m venv .venv
# Windows:      .venv\Scripts\python.exe -m pip install -r requirements.txt
#               .venv\Scripts\python.exe -m streamlit run app.py
# Linux/macOS:  .venv/bin/python -m pip install -r requirements.txt
#               .venv/bin/python -m streamlit run app.py
```

The commands call the interpreter inside the virtual environment directly, so no activation is needed.

Windows example without activation scripts:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

The app opens at `http://localhost:8501`. No login, no API key, no network access is needed at run time.

## What it does

| Module | Capability |
|---|---|
| A. Evidence Graph | Claim, Evidence, Dataset, Equation, Parameter, Boundary Condition, Figure and Verification Result objects with IDs, sources, status and relations. Interactive graph (NetworkX + Plotly). Finds claims without evidence, broken references and failing records in a source chain. |
| B. Numerical Verification | Least-squares fit with residuals, standard errors and 95 % interval for the slope. Theory against data with RMSE, normalised RMSE and maximum relative error. Units carried by Pint. Equations run through a whitelist AST evaluator, never `eval`; a malformed expression is rejected with a message and never stops the audit. A parameter that is missing, not a number or not finite is reported and never compared; so is a tolerance that is not a positive number. Documented formula library and calculator. Any input edit recomputes everything. |
| C. Scientific Visualization | CSV upload and project datasets. Raw curve, theory or fit overlay, residual plot, units on axes, hover with data row and source file hash, zoom, download of the plotted data (CSV) and the figure (HTML). Figures are generated from the data every time. |
| D. Consistency Auditor | 29 consistency rules plus one last-line guard (30 `RF-*` check codes), each with status `PASS`, `WARNING`, `FAIL` or `NOT_VERIFIED`: missing evidence, missing file, changed SHA-256, invalid cells (named by data row, column and kind of problem), declared parameters that are missing or not finite, parameter mismatch, unit dimension mismatch, boundary-condition mismatch, duplicate IDs, equations rejected by the safe evaluator, tolerance exceeded, input outside the validity range of an equation, untraceable figures. An invalid value never passes silently, and a record in a form the audit does not handle is reported instead of stopping the audit. See `.kiro/specs/researchforge/requirements.md`, section R4. |
| E. Reproducibility Report | Markdown, JSON and HTML. Inputs and SHA-256, theory and parameters, computations with metrics, all checks, issues, unfinished verifications, input edit log, software versions, UTC time, and a fingerprint that is identical for identical inputs. |

## Demo projects

| Project | Purpose |
|---|---|
| `DEMO_CLEAN` | A synthetic cantilever beam that behaves as a linear spring (E = 200 GPa, L = 0.30 m, b = 20 mm, h = 3 mm, stiffness 1000 N/m). Two loading runs, three claims. Every check passes. |
| `DEMO_CONFLICT` | The same scenario with planted defects: mislabelled unit, wrong dimension, parameter that disagrees with the data log, boundary-condition conflict, missing evidence, untraceable figure, file edited after its hash was pinned, invalid cells, missing file, duplicate ID, unverifiable claim. |

The files are in `demo_data/`. Regenerate them with `python scripts/generate_demo_data.py`. A test checks that the committed files are byte-identical to the generator output.

## Using your own project

A project is a folder with `project.json` and CSV files (see `demo_data/DEMO_CLEAN/project.json` for the schema, or `.kiro/specs/researchforge/design.md`, section 2). Dataset paths in the manifest are relative to the project folder: plain file names, or relative paths that stay inside it. To open your project in the browser, use *Load your own project* on Overview and upload `project.json` plus the CSV files. The upload is copied into a private temporary folder for the session, and its CSV files are stored flat, so dataset paths in an uploaded manifest must be plain file names.

## Tests

```bash
.venv\Scripts\python.exe -m pytest -q        # Windows
.venv/bin/python -m pytest -q                # Linux/macOS
```

The suite covers formulas, units, safe-evaluator rejection, CSV import failures, every planted defect individually, correction and recompute, hash change, reports, repeatability, property-based tests (Hypothesis) and Streamlit `AppTest` runs of the real `app.py`. `python scripts/run_tests.py` runs it and writes the command, exit code and counts to `docs/logs/`. Results of the release candidate are recorded in `delivery/TEST_RESULTS.md`.

## Limitations

- The software checks consistency, not truth. A consistent project can still be scientifically wrong.
- Claims are structured records. The software does not read prose, papers or PDFs, and it does not extract claims from text.
- One independent variable per verification. The formula library has four elementary beam and spring formulas. Other equations can be added in `project.json`.
- No uncertainty propagation beyond the scatter of the data.
- A CSV uploaded on Data Explorer is analysed in memory and is not added to the project. An uploaded project lives in a temporary folder for the session only; it is not saved.
- External documents cited as evidence can only be marked `NOT_VERIFIED`.
- The status of a numerical check and the status of a claim are different things. A claim takes the worst status of everything it depends on, so it can be `FAIL` while its numerical check is `PASS`. Pages and reports that show one of the two always show the other next to it.
- Data Explorer draws one dataset per figure. Combining several CSV files in one figure is not implemented.
- A dataset whose file no longer matches its pinned SHA-256 is still drawn, so that you can look at it: an orange banner, orange points and a hover note mark it. The software does not stop you from using those points.
- The formula library entry for the cantilever beam limits the load to 30 N. That is the range of the demo beam, not a physical limit. Set the validity range of your own equation in `project.json`.
- The interactive HTML file of a figure (download on Data Explorer) loads the Plotly library from a CDN, so that file needs network access to show the chart. The app itself and the HTML report do not.

## Repository layout

```
app.py                  Streamlit entry
researchforge/          core library, ui/ holds the pages
demo_data/              synthetic demo projects
tests/                  pytest + Hypothesis + AppTest
scripts/                demo generator, test runner, launch check, screenshots
docs/                   deployment, submission material, logs, screenshots
.kiro/                  specs, steering, hooks used to build this project with Kiro
```

## Kiro

The `.kiro/` directory holds the requirements, design and task list written first, the steering files that guided the agent, and a hook that runs the test suite after code edits (shipped disabled). `docs/KIRO_USAGE_WRITEUP.md` describes how Kiro was used and what is not evidenced.

## Deployment (Streamlit Community Cloud)

See `docs/DEPLOYMENT_GUIDE.md`. The app needs only `requirements.txt` and `app.py` as the entry point.

## License

MIT. See `LICENSE`. (Candidate licence, to be confirmed by the repository owner before publication.)
