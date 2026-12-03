# Design: ResearchForge

## 1. Architecture

```
app.py (Streamlit entry)
  └─ researchforge/ui/        pages + shared widgets
        └─ researchforge/plots.py   Plotly figure builders
researchforge/
  models.py        dataclasses, Status enum, Project container
  units.py         Pint wrapper: parse, compatibility, conversion
  safe_expr.py     whitelist AST evaluator on Pint quantities (no eval)
  formulas.py      documented formula library
  numerics.py      linear fit, RMSE, NRMSE, relative error, residual summary
  loader.py        manifest loading, CSV import, SHA-256, path safety
  verification.py  executes a Claim's VerificationSpec
  auditor.py       all RF-* checks, returns AuditResult
  graph.py         NetworkX evidence graph, broken chains, status roll-up
  fixes.py         pure functions that correct a Project (used by UI and tests)
  report.py        Markdown / JSON / HTML report builder
  demo_builder.py  generates synthetic demo projects from scratch
demo_data/DEMO_CLEAN, demo_data/DEMO_CONFLICT
```

Data flow: `load_project` → `audit(project)` → `AuditResult` → `build_graph` / `build_report` / UI.
`audit` is a pure function of the project and the files on disk. The UI calls it on every rerun, so any edit leads to a full recompute.

## 2. Data model (manifest `project.json`)

| Object | Key fields |
|---|---|
| Parameter | id, name, symbol, value, unit, expected_unit, source |
| BoundaryCondition | id, name, bc_type (e.g. `fixed-free`), description, source |
| Dataset | id, name, path, sha256, columns {name: unit}, bc_id, declared_parameters [{symbol, value, unit}], source |
| Equation | id, name, expression, output_unit, symbols [{symbol, unit, role, meaning}], assumptions, validity [{symbol, min, max, unit}], valid_bc_types, source |
| Figure | id, title, dataset_id, x_column, y_column, equation_id, kind, source |
| Evidence | id, kind (dataset / equation / figure / parameter / document), ref_id, description, source |
| Claim | id, text, evidence_ids, verification {type, equation_id, dataset_id, input_columns, output_column, x_column, y_column, expected_equation_id, metric, tolerance}, source |
| VerificationResult | computed, not stored: id `VR_<claim>`, status, metrics, series |

Edges mean "depends on": Claim → Evidence, Claim → VerificationResult, Evidence → referenced object, VerificationResult → Equation and Dataset, Equation → Parameter (by symbol), Equation → BoundaryCondition (not stored; checked through `valid_bc_types`), Dataset → BoundaryCondition, Figure → Dataset and Equation.

Object status = worst status of findings attached to that object. Claim status = worst status over the claim's dependency closure. This is how a failing hash on a dataset makes the claims that rely on it fail.

## 3. Safe expression evaluation

`safe_expr.evaluate(expr, variables)` parses with `ast.parse(mode="eval")` and walks the tree. Allowed nodes: `Expression`, `BinOp` (`+ - * / **`), `UnaryOp` (`+ -`), numeric `Constant`, `Name`, `Call` of a whitelisted function (`sqrt abs sin cos exp log`) with positional arguments. Exponents must be constant numbers with magnitude of at most 12. Expression length is limited to 500 characters and the tree to 200 nodes. Everything else raises `UnsafeExpressionError`. Variables are Pint quantities, so dimensional errors surface as `pint.DimensionalityError`.

Interface contract: `safe_expr.free_symbols(expr)` returns names in order of first appearance in the source text, each once.
Added with release candidate R2: every whitelisted function takes exactly one argument. An integer constant, an exponent or a result too large for a floating-point number, and a negative base with a fractional exponent raise `UnsafeExpressionError` with a message, like every other rejected expression. Nothing else changed in what the evaluator accepts.
`VerificationResult.status` reflects the numerical comparison only. The claim status is computed in `graph.py` over the dependency closure, so a numerically good claim still fails when its dataset was acquired under a conflicting boundary condition.

## 4. Verification algorithms

- `model_vs_data`: bind equation symbols (role `parameter`) to project parameters by symbol, and role `variable` symbols to dataset columns. Evaluate, convert the result to the unit of the measured column, then compute RMSE (in the column unit), NRMSE = RMSE / mean|observed|, and max relative error over points with |observed| above 0.1% of max|observed|. The chosen metric is compared with `tolerance`.
- `linear_fit`: ordinary least squares of y on x. Slope is converted to the output unit of `expected_equation_id` and compared with the theoretical value as a relative error. Intercept above 2% of max|y| gives `RF-NUM-004` WARNING.

## 5. Correctness properties (Hypothesis)

P1. For any exact linear data y = a·x + b (non-degenerate x), `linear_fit` recovers a and b within 1e-6 relative error and the residuals are about zero.
P2. For any non-negative arrays, RMSE is at least 0, equals 0 only for identical arrays, and is symmetric.
P3. Unit round trip: converting a value from unit A to B and back returns the original within 1e-9 relative error.
P4. The safe evaluator agrees with the cantilever formula implemented directly in NumPy for any positive inputs.
P5. For any dataset generated from the model with relative noise below the tolerance, `model_vs_data` is `PASS`. If the data are scaled by a factor outside the tolerance, it is `FAIL`.
P6. Pinned hash equals the SHA-256 of the bytes; changing any single byte changes the audit status to `FAIL` with `RF-HSH-001`.
P7. Overall status is the maximum severity of the finding statuses. It is `PASS` only when every finding is `PASS`.
P8. Duplicating any ID in a project always yields an `RF-ID-001` finding.
P9. A declared parameter that differs from the parameter table by more than the relative tolerance always yields `RF-PAR-001`.
P10. The audit is deterministic: auditing the same project twice gives the same fingerprint.
P11. No expression containing attribute access, subscripts, lambdas, comprehensions or unknown names is evaluated.

## 6. Error handling

- Load errors (bad JSON, missing manifest) raise `ProjectLoadError` and show a message in the UI. They do not crash the app.
- CSV problems raise `CSVImportError` with a reason. The audit turns them into findings.
- Added with release candidate R3: a parameter of the manifest without a value stays "missing" (`Parameter.value` is `None`); it is never read as 0. A tolerance is a finite number above zero (`models.positive_number`); one that is given but not usable blocks the verification with `INVALID_TOLERANCE`, a claim without a tolerance uses the project default, and the project default is checked when the manifest is loaded.
- Verification exceptions become `RF-NUM-002` or `RF-UNT-002` findings. They never become silent passes.
- Added with release candidate R2: a parameter value that is missing, not a number or not finite (`models.finite_number`) is reported by name and reason, and never enters a comparison. Invalid cells of a data file are listed with data row, column and kind of problem, and never enter a calculation. Any other unexpected error inside one group of checks becomes an `RF-INT-001` `FAIL` finding (`auditor._step`) and the other groups still run.

## 7. UI design

Sidebar: product name, project selector, project status line, page radio. The Overview page holds the guided workflow. Colour palette: ink `#1B2733`, accent `#0B5C8E`, PASS `#2E7D32`, WARNING `#B26A00`, FAIL `#C62828`, NOT_VERIFIED `#546E7A`. Every status is also written as text.

Statuses on screen (added with release candidate R2): where a verification is shown, three labelled statuses stand together, the numerical check, the status of the claim and the overall audit status. The same pair (claim status, numerical check) is a column pair of the Claims tables and of every computation in the reports. When the numerical check passes and the claim does not, a note says that other checks on the claim are open.

## 8. Known design limits

- Rules check consistency, not truth. A consistent project can still be scientifically wrong.
- One independent variable per fit. No uncertainty propagation beyond the data scatter.
- The formula library covers four elementary formulas. Users can add equations through `project.json`. The validity range in the library entry for the cantilever beam (load up to 30 N) belongs to the demo beam.
- A figure record names one data set. Several data files cannot be combined in one figure.
- Data whose pinned hash does not match are marked (banner, warning colour, hover note) but not blocked.
