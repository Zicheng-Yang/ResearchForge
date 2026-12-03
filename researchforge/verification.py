"""Execute the numerical verification attached to a claim."""
from __future__ import annotations

import numpy as np
import pint

from . import numerics, safe_expr
from .loader import LoadedTable
from .models import Claim, Equation, Finding, Project, Status, VerificationResult, VerificationSpec, finite_number, positive_number
from .units import Quantity, UnitError, parse_unit, quantity

METRICS = ("nrmse", "max_rel_error", "slope_rel_error")


class _Blocked(Exception):
    """Internal: the verification cannot run. Carries a user-readable reason."""

    def __init__(self, reason: str, check_id: str = "RF-NUM-002", code: str = "VERIFICATION_BLOCKED", hint: str = ""):
        super().__init__(reason)
        self.reason, self.check_id, self.code, self.hint = reason, check_id, code, hint


def vr_id(claim_id: str) -> str:
    return f"VR_{claim_id}"


def _bind_parameters(project: Project, eq: Equation, skip: set[str]) -> dict[str, Quantity]:
    env: dict[str, Quantity] = {}
    for sym in eq.symbols:
        if sym.symbol in skip or sym.role == "variable":
            continue
        params = project.parameter_by_symbol(sym.symbol)
        if not params:
            raise _Blocked(
                f"equation {eq.id} needs parameter '{sym.symbol}' but none is defined",
                hint=f"Add a parameter with symbol '{sym.symbol}'.",
            )
        if len(params) > 1:
            raise _Blocked(
                f"symbol '{sym.symbol}' is defined by {len(params)} parameters ({', '.join(p.id for p in params)})",
                hint="Keep one parameter per symbol.",
            )
        p = params[0]
        number, reason = finite_number(p.value)
        if number is None:  # a missing, non-numeric or non-finite value never reaches a calculation
            raise _Blocked(f"parameter {p.id} has a {reason} value ({p.value!r})", check_id="RF-DAT-002",
                           code="INVALID_PARAMETER_VALUE", hint="Enter a finite number.")
        try:
            q = quantity(number, p.unit)
            expected = parse_unit(sym.unit)
        except UnitError as exc:
            raise _Blocked(f"parameter {p.id}: {exc}", hint="Fix the unit string.") from exc
        if q.dimensionality != expected.dimensionality:
            raise _Blocked(
                f"parameter {p.id} has unit '{p.unit}' but equation {eq.id} expects the dimension of '{sym.unit}' for '{sym.symbol}'",
                hint=f"Use a unit compatible with '{sym.unit}'.",
            )
        env[sym.symbol] = q
    return env


def _column(table: LoadedTable, name: str, dataset_id: str) -> np.ndarray:
    if name not in table.df.columns:
        raise _Blocked(f"column '{name}' not found in dataset {dataset_id}", check_id="RF-DAT-003", code="COLUMN_MISSING",
                       hint="Check the column name in the verification spec.")
    values = table.df[name].to_numpy(dtype=float)
    if not np.all(np.isfinite(values)):
        bad = int(np.sum(~np.isfinite(values)))
        raise _Blocked(f"column '{name}' of dataset {dataset_id} has {bad} missing or invalid value(s)",
                       hint="Correct the data file, then re-run.")
    return values


def _columns(project: Project, dataset_id: str) -> dict:
    """Column -> unit of a dataset. A dataset that has no usable column table has no declared units."""
    ds = project.dataset(dataset_id)
    return ds.columns if ds and isinstance(ds.columns, dict) else {}


def _column_unit(project: Project, dataset_id: str, col: str) -> str:
    unit = _columns(project, dataset_id).get(col)
    if unit is None:
        raise _Blocked(f"column '{col}' of dataset {dataset_id} has no declared unit", hint="Declare the column unit in the manifest.")
    return unit


def _bounds(rule: dict) -> tuple[float | None, float | None]:
    """(min, max) of a validity rule. A missing or null bound is unbounded; None marks a bound that is not a number."""
    def bound(key: str, default: float):
        value = rule.get(key)
        if value is None:
            return default
        return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
    return bound("min", -np.inf), bound("max", np.inf)


def validity_rule_findings(eq: Equation) -> list[Finding]:
    """Validity rules that cannot be used. Reported once on the equation, not once per claim that uses it."""
    out: list[Finding] = []
    for index, rule in enumerate(eq.validity if isinstance(eq.validity, list) else []):
        if not isinstance(rule, dict):
            problem, hint = (f"Validity rule {index + 1} of equation {eq.id} is not an object.",
                             "Write each rule as an object with a symbol, a range and a unit.")
        else:
            lo, hi = _bounds(rule)
            if lo is not None and hi is not None:
                continue
            problem, hint = (f"A bound of validity rule {index + 1} of equation {eq.id} is not a number.",
                             "Give min and max as numbers, or leave them out.")
        out.append(Finding("RF-EQN-001", "VALIDITY_RULE_INVALID", Status.FAIL, eq.id, "Equation", problem, hint))
    return out


def _validity_findings(eq: Equation, claim: Claim, sources: dict) -> list[Finding]:
    """Findings for values outside the validity range of an equation.

    `sources` maps a symbol of the equation to (Pint quantity, column name, dataset id); a parameter has no column.
    Only finite values are compared, so a missing value never hides an out-of-range value next to it. Data rows are
    counted from 1, as in RF-DAT-002. A rule that cannot be used was reported on the equation already.
    """
    out: list[Finding] = []
    for rule in eq.validity if isinstance(eq.validity, list) else []:
        if not isinstance(rule, dict):
            continue
        lo, hi = _bounds(rule)
        if lo is None or hi is None:
            continue
        sym = rule.get("symbol")
        if not sym or sym not in sources:
            continue
        values, column, dataset_id = sources[sym]
        try:
            vals = np.atleast_1d(np.asarray(values.to(parse_unit(rule.get("unit") if isinstance(rule.get("unit"), str) else "")).magnitude, dtype=float))
        except (pint.DimensionalityError, UnitError):
            continue
        outside = np.flatnonzero(np.isfinite(vals) & ((vals < lo) | (vals > hi)))
        if not outside.size:
            continue
        rows = (outside + 1).tolist()
        where = f" (column '{column}' of dataset {dataset_id})" if column else ""
        message = (f"{outside.size} of {vals.size} value(s) of '{sym}'{where} lie outside the validity range "
                   f"[{lo}, {hi}] {rule.get('unit') or ''} of equation {eq.id}.")
        if column:
            message += " Data row(s) " + ", ".join(map(str, rows[:12])) + (f" and {len(rows) - 12} more" if len(rows) > 12 else "") + "."
        out.append(Finding(
            "RF-NUM-003", "OUTSIDE_VALIDITY_RANGE", Status.WARNING, claim.id, "Claim", message,
            "Restrict the data to the validity range or justify extending the model.",
            related_ids=[eq.id], details={"symbol": sym, "min": lo, "max": hi, "outside": int(outside.size), "total": int(vals.size),
                                          "column": column, "dataset": dataset_id, "rows": rows},
        ))
    return out


def _validity_when_blocked(project: Project, claim: Claim, spec: VerificationSpec, tables) -> list[Finding]:
    """The range check of the inputs when the verification itself could not run.

    A missing or non-numeric cell stops the computation, but it must not hide an out-of-range value in the same
    file. The finite values of the columns and parameters the equation uses are still compared with the range.
    """
    if spec.type != "model_vs_data" or not spec.equation_id or not spec.dataset_id:
        return []
    eq, table = project.equation(spec.equation_id), tables.get(spec.dataset_id)
    if eq is None or table is None:
        return []
    inputs = spec.input_columns if isinstance(spec.input_columns, dict) else {}
    columns = _columns(project, spec.dataset_id)
    sources = {}
    for s in eq.symbols:
        col = inputs.get(s.symbol)
        if s.role == "variable":
            if not isinstance(col, str) or col not in table.df.columns:
                continue
            try:
                sources[s.symbol] = (quantity(table.df[col].to_numpy(dtype=float), columns.get(col, "")), col, spec.dataset_id)
            except UnitError:
                continue
        else:
            params = project.parameter_by_symbol(s.symbol)
            if len(params) == 1:
                number, _ = finite_number(params[0].value)
                if number is not None:
                    try:
                        sources[s.symbol] = (quantity(number, params[0].unit), "", "")
                    except UnitError:
                        continue
    return _validity_findings(eq, claim, sources)


def _tolerance(given, default) -> float:
    """The tolerance of a verification: a finite number above zero.

    `given` is the tolerance of the claim, `default` the project default. Only a claim without a tolerance (JSON
    null or no key) uses the default. A tolerance that is given but not usable (NaN, infinity, zero, a negative
    number, text, a boolean, another type) is reported, never replaced by the default. The same holds for the
    project default itself when a claim needs it.
    """
    hint = "Set the tolerance to a positive number, or leave it out to use the project default."
    if given is not None and not (isinstance(given, (int, float)) and not isinstance(given, bool)):
        raise _Blocked(f"the tolerance {given!r} is not a number", code="INVALID_TOLERANCE", hint=hint)
    number, reason = positive_number(given if given is not None else default)
    if number is None:
        problem = {"non-finite": "is not a finite number", "not positive": "is not a positive number",
                   "non-numeric": "is not a number", "missing": "is missing"}[reason]
        if given is None:
            raise _Blocked(f"the project default tolerance {default!r} {problem}", code="INVALID_TOLERANCE",
                           hint="Set default_tolerance in the manifest to a positive number, or give this verification its own tolerance.")
        raise _Blocked(f"the tolerance {given!r} {problem}", code="INVALID_TOLERANCE", hint=hint)
    return float(number)


def run_verification(project: Project, claim: Claim, tables: dict[str, LoadedTable | None]) -> tuple[VerificationResult, list[Finding]]:
    spec = claim.verification
    assert spec is not None
    vid = vr_id(claim.id)
    base = VerificationResult(vid, claim.id, spec.type, Status.NOT_VERIFIED, metric=spec.metric,
                              equation_id=spec.equation_id or spec.expected_equation_id, dataset_id=spec.dataset_id)
    try:
        tol = _tolerance(spec.tolerance, project.default_tolerance)
        base.tolerance = tol
        if spec.metric not in METRICS:
            raise _Blocked(f"unknown metric '{spec.metric}'", hint=f"Use one of {', '.join(METRICS)}.")
        if spec.type == "model_vs_data":
            return _model_vs_data(project, claim, spec, tables, base, tol)
        if spec.type == "linear_fit":
            return _linear_fit(project, claim, spec, tables, base, tol)
        raise _Blocked(f"unknown verification type '{spec.type}'", hint="Use model_vs_data or linear_fit.")
    except _Blocked as blk:
        base.status = Status.FAIL
        base.message = f"Verification blocked: {blk.reason}"
        finding = Finding(blk.check_id, blk.code, Status.FAIL, claim.id, "Claim", base.message, blk.hint,
                          related_ids=[i for i in (spec.equation_id, spec.expected_equation_id, spec.dataset_id) if i])
        # the range check of the inputs does not depend on the computation and is still reported
        return base, [finding, *_validity_when_blocked(project, claim, spec, tables)]


def _table(tables, spec: VerificationSpec) -> LoadedTable:
    if not spec.dataset_id:
        raise _Blocked("verification names no dataset", hint="Set dataset_id.")
    if spec.dataset_id not in tables:
        raise _Blocked(f"dataset {spec.dataset_id} does not exist", check_id="RF-EVD-002", code="BROKEN_REFERENCE",
                       hint="Reference an existing dataset.")
    tbl = tables[spec.dataset_id]
    if tbl is None:
        raise _Blocked(f"dataset {spec.dataset_id} could not be read (see dataset findings)", hint="Fix the dataset file first.")
    return tbl


def _model_vs_data(project, claim, spec, tables, base, tol):
    eq = project.equation(spec.equation_id)
    if eq is None:
        raise _Blocked(f"equation {spec.equation_id!r} does not exist", check_id="RF-EVD-002", code="BROKEN_REFERENCE",
                       hint="Reference an existing equation.")
    table = _table(tables, spec)
    inputs = spec.input_columns if isinstance(spec.input_columns, dict) else {}
    var_symbols = [s.symbol for s in eq.symbols if s.role == "variable"]
    env = _bind_parameters(project, eq, skip=set(var_symbols))
    arrays: dict[str, Quantity] = {}
    for s in var_symbols:
        col = inputs.get(s)
        if not col:
            raise _Blocked(f"no dataset column mapped to variable '{s}'", hint="Add the symbol to input_columns.")
        unit = _column_unit(project, spec.dataset_id, col)
        sym_unit = next(x.unit for x in eq.symbols if x.symbol == s)
        try:
            q = quantity(_column(table, col, spec.dataset_id), unit)
            expected = parse_unit(sym_unit)
        except UnitError as exc:
            raise _Blocked(str(exc), hint="Fix the unit string.") from exc
        if q.dimensionality != expected.dimensionality:
            raise _Blocked(
                f"column '{col}' has unit '{unit}' but equation {eq.id} expects the dimension of '{sym_unit}' for '{s}'",
                check_id="RF-UNT-002", code="UNIT_DIMENSION_MISMATCH", hint=f"Use a unit compatible with '{sym_unit}'.")
        arrays[s] = q
        env[s] = q
    out_col = spec.output_column
    obs_unit = _column_unit(project, spec.dataset_id, out_col)
    obs = _column(table, out_col, spec.dataset_id)
    try:
        result = safe_expr.evaluate(eq.expression, env)
    except safe_expr.UnsafeExpressionError as exc:
        raise _Blocked(f"equation {eq.id} rejected by the safe evaluator: {exc}") from exc
    except pint.DimensionalityError as exc:
        raise _Blocked(f"equation {eq.id} mixes incompatible units: {exc}", check_id="RF-UNT-002", code="UNIT_DIMENSION_MISMATCH",
                       hint="Check parameter units.") from exc
    except (ValueError, TypeError, ArithmeticError) as exc:  # a malformed equation never stops the audit
        raise _Blocked(f"equation {eq.id} could not be evaluated: {exc}") from exc
    if not isinstance(result, Quantity):
        result = Quantity(result, parse_unit(""))
    try:
        declared = parse_unit(eq.output_unit)
    except UnitError as exc:
        raise _Blocked(str(exc), check_id="RF-UNT-001", code="UNIT_UNPARSEABLE") from exc
    if result.dimensionality != declared.dimensionality:
        raise _Blocked(
            f"equation {eq.id} evaluates to dimension {result.dimensionality} but declares '{eq.output_unit}'",
            check_id="RF-UNT-002", code="UNIT_DIMENSION_MISMATCH", hint="Fix the equation or the declared output unit.")
    try:
        pred = np.atleast_1d(result.to(parse_unit(obs_unit)).magnitude).astype(float)
    except pint.DimensionalityError as exc:
        raise _Blocked(
            f"prediction of {eq.id} ({eq.output_unit}) is not comparable with column '{out_col}' ({obs_unit})",
            check_id="RF-UNT-002", code="UNIT_DIMENSION_MISMATCH", hint="Use compatible units for the measured column.") from exc
    if pred.size != obs.size:
        raise _Blocked("prediction and measurement have different lengths")
    try:
        metrics = {
            "n_points": int(obs.size),
            "rmse": numerics.rmse(pred, obs),
            "rmse_unit": obs_unit,
            "nrmse": numerics.nrmse(pred, obs),
            "max_rel_error": numerics.max_relative_error(pred, obs),
            "residual_summary": numerics.residual_summary(obs - pred),
        }
    except numerics.NumericsError as exc:
        raise _Blocked(f"error metrics undefined: {exc}") from exc
    value = metrics[spec.metric if spec.metric in ("nrmse", "max_rel_error") else "nrmse"]
    findings: list[Finding] = []
    ok = value <= tol
    base.metrics = metrics
    base.metric = spec.metric if spec.metric in ("nrmse", "max_rel_error") else "nrmse"
    base.status = Status.PASS if ok else Status.FAIL
    base.message = (f"{base.metric} = {value:.4g} {'<=' if ok else '>'} tolerance {tol:g} "
                    f"({obs.size} points, equation {eq.id}, dataset {spec.dataset_id}).")
    xcol = spec.input_columns.get(var_symbols[0]) if var_symbols else ""
    base.series = {
        "x": (arrays[var_symbols[0]].magnitude.tolist() if var_symbols else list(range(obs.size))),
        "x_label": xcol, "x_unit": ds_unit(project, spec.dataset_id, xcol),
        "y_obs": obs.tolist(), "y_pred": pred.tolist(), "y_label": out_col, "y_unit": obs_unit,
        "residual": (obs - pred).tolist(),
    }
    if ok:
        findings.append(Finding("RF-NUM-001", "TOLERANCE_OK", Status.PASS, claim.id, "Claim", base.message,
                                related_ids=[eq.id, spec.dataset_id], details={"value": value, "tolerance": tol}))
    else:
        hint = "Check parameter values and units, boundary conditions and data before widening the tolerance."
        details = {"value": value, "tolerance": tol}
        mask = np.abs(obs) > 1e-3 * float(np.max(np.abs(obs)))
        if mask.sum() >= 3:
            ratio = pred[mask] / obs[mask]
            med = float(np.median(ratio))
            spread = float(np.std(ratio) / abs(med)) if med != 0 else float("inf")
            details["median_pred_over_obs"] = med
            if spread < 0.1 and med > 0:
                hint = (f"The prediction is a near-constant factor of {med:.4g} times the data. A constant factor suggests a wrong "
                        "parameter value or a unit prefix error (a factor near 1000 often means mm/m or GPa/MPa).")
                base.message += f" Prediction/data ratio is about {med:.4g} at every point."
        findings.append(Finding("RF-NUM-001", "TOLERANCE_EXCEEDED", Status.FAIL, claim.id, "Claim", base.message, hint,
                                related_ids=[eq.id, spec.dataset_id], details=details))
    sources = {s: (env[s], "", "") for s in env if s not in arrays}  # parameters: no column
    sources.update({s: (arrays[s], inputs[s], spec.dataset_id) for s in arrays})
    warnings = _validity_findings(eq, claim, sources)
    findings.extend(warnings)
    if ok and warnings:
        base.status = Status.WARNING
    return base, findings


def ds_unit(project: Project, dataset_id: str, col: str) -> str:
    ds = project.dataset(dataset_id)
    return (ds.columns.get(col, "") if ds else "") or ""


def _linear_fit(project, claim, spec, tables, base, tol):
    table = _table(tables, spec)
    xcol, ycol = spec.x_column, spec.y_column
    xu, yu = _column_unit(project, spec.dataset_id, xcol), _column_unit(project, spec.dataset_id, ycol)
    x, y = _column(table, xcol, spec.dataset_id), _column(table, ycol, spec.dataset_id)
    try:
        fit = numerics.linear_fit(x, y)
    except numerics.NumericsError as exc:
        raise _Blocked(f"fit not possible: {exc}") from exc
    try:
        slope_unit = parse_unit(yu) / parse_unit(xu)
    except UnitError as exc:
        raise _Blocked(str(exc), check_id="RF-UNT-001", code="UNIT_UNPARSEABLE") from exc
    slope_q = Quantity(fit.slope, slope_unit)
    metrics = {
        "n_points": fit.n, "slope": fit.slope, "slope_unit": str(slope_unit), "intercept": fit.intercept,
        "intercept_unit": yu, "r2": fit.r2, "slope_stderr": fit.slope_stderr, "rmse": fit.rmse,
        "slope_ci95_low": fit.slope_ci95[0], "slope_ci95_high": fit.slope_ci95[1],
        "residual_summary": numerics.residual_summary(fit.residuals),
    }
    base.metrics = metrics
    base.metric = "slope_rel_error"
    base.series = {"x": x.tolist(), "x_label": xcol, "x_unit": xu, "y_obs": y.tolist(), "y_pred": fit.fitted.tolist(),
                   "y_label": ycol, "y_unit": yu, "residual": fit.residuals.tolist()}
    findings: list[Finding] = []
    if not spec.expected_equation_id:
        base.status = Status.NOT_VERIFIED
        base.message = "Fit computed, but no theoretical reference (expected_equation_id) was given to compare against."
        findings.append(Finding("RF-CLM-001", "CLAIM_NOT_VERIFIED", Status.NOT_VERIFIED, claim.id, "Claim", base.message,
                                "Name an equation that predicts the slope."))
        return base, findings
    eq = project.equation(spec.expected_equation_id)
    if eq is None:
        raise _Blocked(f"equation {spec.expected_equation_id!r} does not exist", check_id="RF-EVD-002", code="BROKEN_REFERENCE")
    env = _bind_parameters(project, eq, skip=set())
    try:
        expected = safe_expr.evaluate(eq.expression, env)
    except safe_expr.UnsafeExpressionError as exc:
        raise _Blocked(f"equation {eq.id} rejected by the safe evaluator: {exc}") from exc
    except pint.DimensionalityError as exc:
        raise _Blocked(f"equation {eq.id} mixes incompatible units: {exc}", check_id="RF-UNT-002", code="UNIT_DIMENSION_MISMATCH") from exc
    except (ValueError, TypeError, ArithmeticError) as exc:  # a malformed equation never stops the audit
        raise _Blocked(f"equation {eq.id} could not be evaluated: {exc}") from exc
    if not isinstance(expected, Quantity) or expected.dimensionality != slope_q.dimensionality:
        raise _Blocked(
            f"fitted slope has unit '{slope_unit}' but equation {eq.id} gives {getattr(expected, 'dimensionality', 'a number')}",
            check_id="RF-UNT-002", code="UNIT_DIMENSION_MISMATCH", hint="Check the column units or the equation.")
    exp_val = float(expected.to(parse_unit(eq.output_unit)).magnitude)
    fit_val = float(slope_q.to(parse_unit(eq.output_unit)).magnitude)
    rel = numerics.relative_difference(fit_val, exp_val)
    metrics.update({"expected_value": exp_val, "expected_unit": eq.output_unit, "fitted_value_in_expected_unit": fit_val,
                    "slope_rel_error": rel})
    ok = rel <= tol
    base.status = Status.PASS if ok else Status.FAIL
    base.message = (f"fitted slope {fit_val:.6g} {eq.output_unit} vs theory {exp_val:.6g} {eq.output_unit}: "
                    f"relative error {rel:.4g} {'<=' if ok else '>'} tolerance {tol:g}.")
    if ok:
        findings.append(Finding("RF-NUM-001", "TOLERANCE_OK", Status.PASS, claim.id, "Claim", base.message,
                                related_ids=[eq.id, spec.dataset_id], details={"value": rel, "tolerance": tol}))
    else:
        findings.append(Finding("RF-NUM-001", "TOLERANCE_EXCEEDED", Status.FAIL, claim.id, "Claim", base.message,
                                "Check parameter values and units, boundary conditions and data before widening the tolerance.",
                                related_ids=[eq.id, spec.dataset_id], details={"value": rel, "tolerance": tol}))
    peak = float(np.max(np.abs(y)))
    if peak > 0 and abs(fit.intercept) / peak > 0.02:
        findings.append(Finding("RF-NUM-004", "SYSTEMATIC_OFFSET", Status.WARNING, claim.id, "Claim",
                                f"Fit intercept {fit.intercept:.4g} {yu} is {abs(fit.intercept) / peak:.1%} of the largest {ycol} value.",
                                "A physical model through the origin should have a near-zero intercept. Check for an offset or zeroing error.",
                                related_ids=[spec.dataset_id], details={"intercept": fit.intercept}))
        if ok:
            base.status = Status.WARNING
    return base, findings
