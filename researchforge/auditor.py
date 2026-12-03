"""Consistency auditor. Runs every RF-* check and returns an AuditResult."""
from __future__ import annotations

import contextlib
import hashlib
import json
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone

import pint

from . import safe_expr
from .loader import (CSVImportError, LoadedTable, UnsafePathError, read_csv_table, resolve_dataset_path, sha256_file)
from .models import Finding, Project, Status, VerificationResult, finite_number, worst_status
from .numerics import relative_difference
from .units import UnitError, compatible, parse_unit, quantity
from .verification import run_verification, validity_rule_findings, vr_id

PARAM_REL_TOL = 1e-6
EVIDENCE_KINDS = ("dataset", "equation", "figure", "parameter", "document")


@dataclass
class AuditResult:
    project_id: str
    findings: list[Finding]
    verifications: list[VerificationResult]
    tables: dict[str, LoadedTable | None]
    file_info: list[dict]
    started_utc: str
    duration_s: float
    input_hash: str
    overall: Status = Status.NOT_VERIFIED
    counts: dict[str, int] = field(default_factory=dict)
    fingerprint: str = ""

    def for_object(self, obj_id: str) -> list[Finding]:
        return [f for f in self.findings if f.object_id == obj_id]

    def with_status(self, *statuses: Status) -> list[Finding]:
        return [f for f in self.findings if f.status in statuses]

    def issues(self) -> list[Finding]:
        return [f for f in self.findings if f.status != Status.PASS]

    def verification_for(self, claim_id: str) -> VerificationResult | None:
        for v in self.verifications:
            if v.claim_id == claim_id:
                return v
        return None


def _round(obj):
    if isinstance(obj, float):
        return float(f"{obj:.9g}")
    if isinstance(obj, dict):
        return {k: _round(v) for k, v in sorted(obj.items())}
    if isinstance(obj, (list, tuple)):
        return [_round(v) for v in obj]
    return obj


def compute_fingerprint(findings: list[Finding], verifications: list[VerificationResult], input_hash: str) -> str:
    payload = {
        "input_hash": input_hash,
        "findings": [[f.check_id, f.code, f.status.value, f.object_id, f.message] for f in findings],
        "verifications": [_round(v.to_dict()) for v in verifications],
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class _Collector:
    def __init__(self):
        self.items: list[Finding] = []

    def add(self, check_id, code, status, object_id, kind, message, remediation="", related=None, details=None):
        self.items.append(Finding(check_id, code, status, object_id, kind, message, remediation,
                                  related_ids=list(related or []), details=dict(details or {})))


# --------------------------------------------------------------------------- checks

def _check_ids(project: Project, c: _Collector) -> None:
    rows = project.all_objects()
    counts = Counter(obj_id for _, obj_id, _ in rows)
    dups = {i: n for i, n in counts.items() if n > 1}
    for obj_id, n in sorted(dups.items()):
        kinds = sorted({k for k, i, _ in rows if i == obj_id})
        c.add("RF-ID-001", "DUPLICATE_ID", Status.FAIL, obj_id, kinds[0],
              f"ID '{obj_id}' is used {n} times ({', '.join(kinds)}). Relations to it are ambiguous.",
              "Give every record a unique ID.", details={"count": n, "kinds": kinds})
    for kind, obj_id, _ in rows:
        if not str(obj_id).strip():
            c.add("RF-ID-001", "EMPTY_ID", Status.FAIL, "(empty)", kind, f"A {kind} record has an empty ID.", "Assign an ID.")
    if not dups:
        c.add("RF-ID-001", "IDS_UNIQUE", Status.PASS, project.project_id, "Project", f"All {len(rows)} record IDs are unique.")


def _check_parameters(project: Project, c: _Collector) -> None:
    symbol_counts = Counter(p.symbol for p in project.parameters if p.symbol)
    for p in project.parameters:
        ok = True
        try:
            unit = parse_unit(p.unit)
        except UnitError as exc:
            c.add("RF-UNT-001", "UNIT_UNPARSEABLE", Status.FAIL, p.id, "Parameter",
                  f"Parameter {p.id} ({p.symbol}): {exc}", "Use a unit that Pint can parse, for example 'GPa' or 'm'.")
            ok = False
            unit = None
        if unit is not None and p.expected_unit:
            try:
                if not compatible(p.unit, p.expected_unit):
                    c.add("RF-UNT-002", "UNIT_DIMENSION_MISMATCH", Status.FAIL, p.id, "Parameter",
                          f"Parameter {p.id} ({p.name or p.symbol}) has unit '{p.unit}' with dimension {unit.dimensionality}, "
                          f"but the expected quantity is '{p.expected_unit}' with dimension {parse_unit(p.expected_unit).dimensionality}.",
                          f"Record the value in a unit compatible with '{p.expected_unit}'.",
                          details={"unit": p.unit, "expected_unit": p.expected_unit})
                    ok = False
            except UnitError as exc:
                c.add("RF-UNT-001", "UNIT_UNPARSEABLE", Status.FAIL, p.id, "Parameter", f"Parameter {p.id}: {exc}", "Fix expected_unit.")
                ok = False
        value, reason = finite_number(p.value)
        if value is None:  # missing, non-numeric or non-finite: reported, and never compared as if it were a number
            c.add("RF-DAT-002", "INVALID_PARAMETER_VALUE", Status.FAIL, p.id, "Parameter",
                  f"Parameter {p.id} has a {reason} value ({p.value!r}).", "Enter a finite number.")
            ok = False
        if p.symbol and symbol_counts[p.symbol] > 1:
            others = [q.id for q in project.parameters if q.symbol == p.symbol and q is not p]
            c.add("RF-PAR-003", "AMBIGUOUS_SYMBOL", Status.FAIL, p.id, "Parameter",
                  f"Symbol '{p.symbol}' is also used by {', '.join(others)}.", "Keep one parameter per symbol.", related=others)
            ok = False
        if ok:
            c.add("RF-UNT-002", "PARAMETER_OK", Status.PASS, p.id, "Parameter",
                  f"Parameter {p.id}: {p.symbol} = {value:g} {p.unit}, unit parses"
                  + (f" and matches dimension of '{p.expected_unit}'." if p.expected_unit else "."))


def _check_boundary_conditions(project: Project, c: _Collector) -> None:
    for bc in project.boundary_conditions:
        bc_type = bc.bc_type if isinstance(bc.bc_type, str) else str(bc.bc_type or "")
        if not bc_type.strip():
            c.add("RF-BCX-003", "BC_TYPE_MISSING", Status.WARNING, bc.id, "Boundary Condition",
                  f"Boundary condition {bc.id} has no type, so it cannot be compared with equation assumptions.",
                  "Set bc_type, for example 'fixed-free'.")
        else:
            c.add("RF-BCX-003", "BC_DEFINED", Status.PASS, bc.id, "Boundary Condition",
                  f"Boundary condition {bc.id} is of type '{bc_type}'.")


def _check_equations(project: Project, c: _Collector) -> None:
    for eq in project.equations:
        problems = 0
        try:
            used = safe_expr.free_symbols(eq.expression)
        except safe_expr.UnsafeExpressionError as exc:
            c.add("RF-EQN-001", "EXPRESSION_REJECTED", Status.FAIL, eq.id, "Equation",
                  f"Equation {eq.id} was rejected by the safe evaluator: {exc}",
                  "Use arithmetic, constants, symbols and sqrt/abs/sin/cos/exp/log only.")
            continue
        declared = {s.symbol for s in eq.symbols}
        undeclared = [u for u in used if u not in declared]
        if undeclared:
            problems += 1
            c.add("RF-EQN-001", "UNDECLARED_SYMBOL", Status.FAIL, eq.id, "Equation",
                  f"Equation {eq.id} uses undeclared symbol(s): {', '.join(undeclared)}.", "Declare each symbol with a unit and meaning.")
        env = {}
        bad_unit = False
        for s in eq.symbols:
            try:
                env[s.symbol] = quantity(1.0, s.unit)
            except UnitError as exc:
                bad_unit = True
                problems += 1
                c.add("RF-UNT-001", "UNIT_UNPARSEABLE", Status.FAIL, eq.id, "Equation", f"Equation {eq.id} symbol {s.symbol}: {exc}", "Fix the unit.")
        try:
            out_unit = parse_unit(eq.output_unit)
        except UnitError as exc:
            c.add("RF-UNT-001", "UNIT_UNPARSEABLE", Status.FAIL, eq.id, "Equation", f"Equation {eq.id} output unit: {exc}", "Fix the unit.")
            continue
        if not bad_unit and not undeclared:
            try:
                res = safe_expr.evaluate(eq.expression, env)
                dim = getattr(res, "dimensionality", parse_unit("").dimensionality)
                if dim != out_unit.dimensionality:
                    problems += 1
                    c.add("RF-UNT-002", "UNIT_DIMENSION_MISMATCH", Status.FAIL, eq.id, "Equation",
                          f"Equation {eq.id} has dimension {dim} for its declared symbol units, but declares output '{eq.output_unit}' ({out_unit.dimensionality}).",
                          "Fix the equation or the declared units.")
            except pint.DimensionalityError as exc:
                problems += 1
                c.add("RF-UNT-002", "UNIT_DIMENSION_MISMATCH", Status.FAIL, eq.id, "Equation",
                      f"Equation {eq.id} adds or subtracts incompatible quantities: {exc}", "Fix the equation.")
            except (ValueError, TypeError, ArithmeticError) as exc:  # a malformed equation never stops the audit
                problems += 1
                c.add("RF-EQN-001", "EXPRESSION_REJECTED", Status.FAIL, eq.id, "Equation", f"Equation {eq.id}: {exc}", "Fix the expression.")
        # parameter bindings
        for s in eq.symbols:
            if s.role == "variable":
                continue
            params = project.parameter_by_symbol(s.symbol)
            if not params:
                problems += 1
                c.add("RF-PAR-002", "PARAMETER_MISSING", Status.FAIL, eq.id, "Equation",
                      f"Equation {eq.id} needs a parameter for symbol '{s.symbol}' ({s.meaning or 'no description'}), but none is defined.",
                      f"Add a parameter with symbol '{s.symbol}' and unit compatible with '{s.unit}'.")
                continue
            for p in params:
                try:
                    if not compatible(p.unit, s.unit):
                        problems += 1
                        c.add("RF-UNT-002", "UNIT_DIMENSION_MISMATCH", Status.FAIL, p.id, "Parameter",
                              f"Parameter {p.id} ({s.symbol}) has unit '{p.unit}' ({parse_unit(p.unit).dimensionality}), "
                              f"but equation {eq.id} expects '{s.unit}' ({parse_unit(s.unit).dimensionality}).",
                              f"Use a unit compatible with '{s.unit}'.", related=[eq.id])
                except UnitError:
                    pass  # already reported by the parameter check
        for f in validity_rule_findings(eq):
            problems += 1
            c.items.append(f)
        if not eq.assumptions:
            c.add("RF-EQN-001", "ASSUMPTIONS_MISSING", Status.WARNING, eq.id, "Equation",
                  f"Equation {eq.id} records no assumptions or validity range.", "Document assumptions and applicability.")
        elif problems == 0:
            c.add("RF-EQN-001", "EQUATION_OK", Status.PASS, eq.id, "Equation",
                  f"Equation {eq.id}: expression passes the safe evaluator, {len(eq.symbols)} symbols declared, "
                  f"units are dimensionally consistent with output '{eq.output_unit}', {len(eq.assumptions)} assumption(s) recorded.")


def _check_datasets(project: Project, c: _Collector, tables: dict[str, LoadedTable | None], info: list[dict]) -> None:
    """Read and identify every data file. Fills `tables` and `info` in place, so a record that cannot be handled
    leaves the datasets before it checked and the datasets after it reported as unreadable."""
    for ds in project.datasets:
        if ds.id in tables:
            continue  # duplicate record, reported by RF-ID-001
        pinned = str(ds.sha256) if ds.sha256 is not None else ""
        row = {"dataset_id": ds.id, "path": ds.path, "exists": False, "size_bytes": None, "declared_sha256": pinned or None,
               "actual_sha256": None, "hash_status": "NOT_CHECKED"}
        tables[ds.id] = None
        info.append(row)
        try:
            path = resolve_dataset_path(project, ds)
        except UnsafePathError as exc:
            c.add("RF-FIL-002", "PATH_OUTSIDE_PROJECT", Status.FAIL, ds.id, "Dataset", f"Dataset {ds.id}: {exc}.",
                  "Use a relative path inside the project folder.")
            row["hash_status"] = "BLOCKED"
            continue
        if not path.is_file():
            c.add("RF-FIL-001", "DATA_FILE_MISSING", Status.FAIL, ds.id, "Dataset",
                  f"Data file '{ds.path}' of dataset {ds.id} does not exist.", "Restore the file or correct the path.")
            row["hash_status"] = "FILE_MISSING"
            continue
        row["exists"] = True
        row["size_bytes"] = path.stat().st_size
        actual = sha256_file(path)
        row["actual_sha256"] = actual
        if not pinned:
            row["hash_status"] = "NOT_PINNED"
            c.add("RF-HSH-002", "HASH_NOT_PINNED", Status.WARNING, ds.id, "Dataset",
                  f"Dataset {ds.id} has no pinned SHA-256, so later changes to the file would go unnoticed. Actual: {actual}.",
                  "Pin the SHA-256 once the file is reviewed.", details={"actual": actual})
        elif pinned.lower() != actual:
            row["hash_status"] = "MISMATCH"
            c.add("RF-HSH-001", "HASH_MISMATCH", Status.FAIL, ds.id, "Dataset",
                  f"File '{ds.path}' changed after it was pinned. Pinned SHA-256 {pinned[:16]}..., actual {actual[:16]}....",
                  "Review the change. If it is intended, re-pin the hash; otherwise restore the original file.",
                  details={"pinned": pinned, "actual": actual})
        else:
            row["hash_status"] = "MATCH"
            c.add("RF-HSH-001", "HASH_MATCH", Status.PASS, ds.id, "Dataset", f"File '{ds.path}' matches its pinned SHA-256 ({actual[:16]}...).")
        # read data
        try:
            table = read_csv_table(path)
        except CSVImportError as exc:
            c.add("RF-DAT-001", "CSV_UNREADABLE", Status.FAIL, ds.id, "Dataset", f"CSV of dataset {ds.id} cannot be imported: {exc}.",
                  "Provide a UTF-8 CSV with a header row and numeric columns.")
            continue
        tables[ds.id] = table
        if table.has_invalid:
            reasons = Counter(i.get("reason", "invalid") for i in table.invalid_cells)
            examples = "; ".join(f"row {i['row']}, column '{i['column']}' = {i['raw']!r} ({i.get('reason', 'invalid')})"
                                 for i in table.invalid_cells[:4])
            c.add("RF-DAT-002", "INVALID_VALUES", Status.FAIL, ds.id, "Dataset",
                  f"Dataset {ds.id} has {len(table.invalid_cells)} invalid cell(s) "
                  f"({', '.join(f'{kind} {n}' for kind, n in sorted(reasons.items()))}): {examples}.",
                  "Correct or remove the invalid rows in the source file.",
                  details={"cells": table.invalid_cells[:20], "counts": dict(reasons)})
        declared_columns = ds.columns if isinstance(ds.columns, dict) else {}
        declared_cols = list(declared_columns.keys())
        missing_cols = [col for col in declared_cols if col not in table.df.columns]
        if missing_cols:
            c.add("RF-DAT-003", "COLUMN_MISSING", Status.FAIL, ds.id, "Dataset",
                  f"Dataset {ds.id} declares column(s) {', '.join(map(str, missing_cols))} that are not in the file.", "Fix the column declaration.")
        for col, unit in declared_columns.items():
            try:
                parse_unit(unit)
            except UnitError as exc:
                c.add("RF-UNT-001", "UNIT_UNPARSEABLE", Status.FAIL, ds.id, "Dataset", f"Dataset {ds.id} column '{col}': {exc}", "Fix the unit.")
        if not table.has_invalid and not missing_cols:
            c.add("RF-DAT-002", "DATA_OK", Status.PASS, ds.id, "Dataset",
                  f"Dataset {ds.id}: {table.n_rows} rows, {len(table.df.columns)} numeric columns, all values finite.")


def _check_dataset_parameters_and_bc(project: Project, c: _Collector) -> None:
    for ds in project.datasets:
        if not ds.declared_parameters:
            c.add("RF-PAR-004", "DECLARED_PARAMETERS_NONE", Status.WARNING, ds.id, "Dataset",
                  f"Dataset {ds.id} declares no parameters (for example geometry or material values from its data log), "
                  "so the parameter table could not be cross-checked against it.",
                  "Record the parameter values that apply to this dataset in its data log declaration.")
        for decl in ds.declared_parameters if isinstance(ds.declared_parameters, list) else []:
            if not isinstance(decl, dict):
                c.add("RF-PAR-001", "DECLARED_PARAMETER_INVALID", Status.FAIL, ds.id, "Dataset",
                      f"Dataset {ds.id} has a declared parameter that is not an object ({decl!r}).",
                      "Write each declared parameter as an object with a symbol, a value and a unit.")
                continue
            sym = decl.get("symbol", "")
            params = project.parameter_by_symbol(sym)
            if not params:
                c.add("RF-PAR-001", "DECLARED_PARAMETER_UNMATCHED", Status.WARNING, ds.id, "Dataset",
                      f"Dataset {ds.id} declares '{sym}' but the parameter table has no such symbol.", "Add the parameter or remove the declaration.")
                continue
            p = params[0]
            unit_text = decl.get("unit", "")
            unit_text = unit_text if isinstance(unit_text, str) else str(unit_text)
            declared, reason = finite_number(decl.get("value"))
            if declared is None:
                # An invalid declared value is a defect of the record (FAIL); a missing one means the comparison
                # was not possible (NOT_VERIFIED). Neither is ever reported as consistent.
                missing = reason == "missing"
                what = (f"{sym} with no value (unit '{unit_text}')" if missing
                        else f"{sym} = {decl.get('value')!r} {unit_text}, which is not a finite number ({reason})")
                c.add("RF-PAR-001", "DECLARED_PARAMETER_MISSING" if missing else "DECLARED_PARAMETER_INVALID",
                      Status.NOT_VERIFIED if missing else Status.FAIL, p.id, "Parameter",
                      f"Dataset {ds.id} declares {what}, so it cannot be compared with parameter {p.id} "
                      f"({sym} = {('no value' if p.value is None else f'{p.value!r} {p.unit}')}).",
                      "Enter a finite number with a unit in the declaration, or remove the declaration.",
                      related=[ds.id], details={"reason": reason, "declared": decl.get("value")})
                continue
            try:
                declared_in_p_unit = float(quantity(declared, unit_text).to(parse_unit(p.unit)).magnitude)
            except (UnitError, pint.DimensionalityError, TypeError, ValueError) as exc:
                c.add("RF-UNT-002", "UNIT_DIMENSION_MISMATCH", Status.FAIL, p.id, "Parameter",
                      f"Dataset {ds.id} declares {sym} in '{unit_text}', which is not comparable with parameter {p.id} in '{p.unit}' ({exc}).",
                      "Use compatible units.", related=[ds.id])
                continue
            table_value, table_reason = finite_number(p.value)
            if table_value is None:  # already reported on the parameter by RF-DAT-002; the cross-check is not possible either
                shown = "no value given" if table_reason == "missing" else f"{p.value!r} {p.unit}"
                c.add("RF-PAR-001", "INVALID_PARAMETER_VALUE", Status.FAIL, p.id, "Parameter",
                      f"Parameter {p.id} has a {table_reason} value ({shown}), so it cannot be compared with "
                      f"{sym} = {declared:g} {unit_text} declared by dataset {ds.id}.",
                      "Enter a finite number for the parameter.", related=[ds.id])
                continue
            diff = relative_difference(table_value, declared_in_p_unit)
            if diff > PARAM_REL_TOL:
                c.add("RF-PAR-001", "PARAMETER_MISMATCH", Status.FAIL, p.id, "Parameter",
                      f"Parameter {p.id} says {sym} = {table_value:g} {p.unit}, but dataset {ds.id} records {sym} = {declared:g} {unit_text} "
                      f"(= {declared_in_p_unit:g} {p.unit}). Relative difference {diff:.3g}.",
                      "Decide which record is correct (use the measurement log or an independent check), then correct the other.",
                      related=[ds.id], details={"table_value": p.value, "declared_value": declared_in_p_unit, "relative_difference": diff})
            else:
                c.add("RF-PAR-001", "PARAMETER_CONSISTENT", Status.PASS, p.id, "Parameter",
                      f"Parameter {p.id} agrees with the value declared by dataset {ds.id} ({sym} = {table_value:g} {p.unit}).", related=[ds.id])
        if not ds.bc_id:
            c.add("RF-BCX-002", "BC_NOT_SPECIFIED", Status.WARNING, ds.id, "Dataset",
                  f"Dataset {ds.id} names no boundary condition.", "Link the dataset to the boundary condition of the experiment.")
        elif project.bc(ds.bc_id) is None:
            c.add("RF-BCX-002", "BC_REFERENCE_UNKNOWN", Status.FAIL, ds.id, "Dataset",
                  f"Dataset {ds.id} refers to unknown boundary condition '{ds.bc_id}'.", "Reference an existing boundary condition.")


def _check_bc_consistency(project: Project, c: _Collector) -> None:
    seen: set[tuple[str, str]] = set()
    pairs: list[tuple[str, str, str]] = []  # (dataset, equation, via)
    for cl in project.claims:
        v = cl.verification
        if v and v.dataset_id:
            for eq_id in (v.equation_id, v.expected_equation_id):
                if eq_id:
                    pairs.append((v.dataset_id, eq_id, cl.id))
    for fig in project.figures:
        if fig.dataset_id and fig.equation_id:
            pairs.append((fig.dataset_id, fig.equation_id, fig.id))
    for ds_id, eq_id, via in pairs:
        if (ds_id, eq_id) in seen:
            continue
        seen.add((ds_id, eq_id))
        ds, eq = project.dataset(ds_id), project.equation(eq_id)
        if ds is None or eq is None or not eq.valid_bc_types:
            continue
        bc = project.bc(ds.bc_id) if ds.bc_id else None
        if bc is None:
            continue
        if bc.bc_type not in eq.valid_bc_types:
            c.add("RF-BCX-001", "BC_MISMATCH", Status.FAIL, ds.id, "Dataset",
                  f"Dataset {ds.id} was acquired under boundary condition {bc.id} ('{bc.bc_type}'), but equation {eq.id} is only valid for "
                  f"{', '.join(repr(t) for t in eq.valid_bc_types)}.",
                  "Link the dataset to the boundary condition that was actually used, or use an equation derived for this boundary condition.",
                  related=[eq.id, bc.id, via], details={"dataset_bc": bc.bc_type, "valid": eq.valid_bc_types})
        else:
            c.add("RF-BCX-001", "BC_CONSISTENT", Status.PASS, ds.id, "Dataset",
                  f"Boundary condition '{bc.bc_type}' of dataset {ds.id} is valid for equation {eq.id}.", related=[eq.id, bc.id])


def _resolve_evidence(project: Project, ev) -> bool:
    mapping = {"dataset": "datasets", "equation": "equations", "figure": "figures", "parameter": "parameters"}
    coll = mapping.get(ev.kind)
    return bool(coll and ev.ref_id and project.get(coll, ev.ref_id) is not None)


def _check_evidence(project: Project, c: _Collector) -> None:
    for ev in project.evidence:
        if ev.kind not in EVIDENCE_KINDS:
            c.add("RF-EVD-002", "EVIDENCE_KIND_UNKNOWN", Status.FAIL, ev.id, "Evidence", f"Evidence {ev.id} has unknown kind '{ev.kind}'.",
                  f"Use one of {', '.join(EVIDENCE_KINDS)}.")
        elif ev.kind == "document":
            c.add("RF-EVD-003", "EXTERNAL_DOCUMENT", Status.NOT_VERIFIED, ev.id, "Evidence",
                  f"Evidence {ev.id} is an external document ('{ev.description}'). ResearchForge cannot check its content.",
                  "Attach the underlying dataset or equation, or have the document reviewed manually.")
        elif not _resolve_evidence(project, ev):
            c.add("RF-EVD-002", "BROKEN_REFERENCE", Status.FAIL, ev.id, "Evidence",
                  f"Evidence {ev.id} points at {ev.kind} '{ev.ref_id}', which does not exist.", "Fix the reference or add the missing record.",
                  related=[ev.ref_id] if ev.ref_id else [])
        else:
            c.add("RF-EVD-002", "EVIDENCE_RESOLVED", Status.PASS, ev.id, "Evidence", f"Evidence {ev.id} resolves to {ev.kind} {ev.ref_id}.", related=[ev.ref_id])


def _check_claims(project: Project, c: _Collector, tables, vrs: list[VerificationResult]) -> None:
    ev_by_id = {}
    for ev in project.evidence:
        ev_by_id.setdefault(ev.id, ev)
    for cl in project.claims:
        evidence_ids = cl.evidence_ids if isinstance(cl.evidence_ids, list) else []  # no list of IDs means no evidence cited
        if not evidence_ids:
            c.add("RF-EVD-001", "MISSING_EVIDENCE", Status.FAIL, cl.id, "Claim",
                  f"Claim {cl.id} has no supporting evidence: \"{cl.text}\"", "Attach at least one evidence record that points at original data or a derivation.")
        else:
            unknown = [e for e in evidence_ids if e not in ev_by_id]
            if unknown:
                names = [str(e) for e in unknown]
                c.add("RF-EVD-002", "BROKEN_REFERENCE", Status.FAIL, cl.id, "Claim",
                      f"Claim {cl.id} cites unknown evidence: {', '.join(names)}.", "Fix the references.", related=names)
            else:
                c.add("RF-EVD-001", "EVIDENCE_PRESENT", Status.PASS, cl.id, "Claim",
                      f"Claim {cl.id} cites {len(evidence_ids)} evidence record(s).", related=list(evidence_ids))
        v = cl.verification
        if v is None:
            c.add("RF-CLM-001", "CLAIM_NOT_VERIFIED", Status.NOT_VERIFIED, cl.id, "Claim",
                  f"Claim {cl.id} has no executable verification, so its content was not checked.",
                  "Attach a verification (model_vs_data or linear_fit) or review the claim manually.")
            continue
        # traceability: objects used by the verification should be cited as evidence
        cited = {(ev_by_id[e].kind, ev_by_id[e].ref_id) for e in evidence_ids if e in ev_by_id}
        uncited = []
        if v.dataset_id and ("dataset", v.dataset_id) not in cited:
            uncited.append(f"dataset {v.dataset_id}")
        for eq_id in (v.equation_id, v.expected_equation_id):
            if eq_id and ("equation", eq_id) not in cited:
                uncited.append(f"equation {eq_id}")
        if uncited:
            c.add("RF-EVD-004", "VERIFICATION_INPUT_NOT_CITED", Status.WARNING, cl.id, "Claim",
                  f"Claim {cl.id} is verified with {', '.join(uncited)}, but no evidence record cites it.",
                  "Add evidence records for every input used by the verification.")
        result, findings = run_verification(project, cl, tables)
        vrs.append(result)
        c.items.extend(findings)


def _check_figures(project: Project, c: _Collector, tables) -> None:
    for fig in project.figures:
        if not fig.dataset_id:
            c.add("RF-FIG-001", "FIGURE_UNTRACEABLE", Status.FAIL, fig.id, "Figure",
                  f"Figure {fig.id} ('{fig.title}') names no source dataset (source note: '{fig.source or 'none'}'). It cannot be regenerated from raw data.",
                  "Link the figure to the dataset and columns it plots.")
            continue
        ds = project.dataset(fig.dataset_id)
        if ds is None:
            c.add("RF-FIG-001", "FIGURE_UNTRACEABLE", Status.FAIL, fig.id, "Figure",
                  f"Figure {fig.id} refers to unknown dataset '{fig.dataset_id}'.", "Reference an existing dataset.", related=[fig.dataset_id])
            continue
        table = tables.get(ds.id)
        cols = set(table.df.columns) if table is not None else set(ds.columns)
        missing = [col for col in (fig.x_column, fig.y_column) if not col or col not in cols]
        if missing:
            c.add("RF-FIG-001", "FIGURE_COLUMN_MISSING", Status.FAIL, fig.id, "Figure",
                  f"Figure {fig.id} plots column(s) {', '.join(map(repr, missing))} that dataset {ds.id} does not provide.",
                  "Fix the column names.", related=[ds.id])
            continue
        if fig.equation_id and project.equation(fig.equation_id) is None:
            c.add("RF-EVD-002", "BROKEN_REFERENCE", Status.FAIL, fig.id, "Figure",
                  f"Figure {fig.id} overlays unknown equation '{fig.equation_id}'.", "Reference an existing equation.", related=[fig.equation_id])
            continue
        c.add("RF-FIG-001", "FIGURE_TRACEABLE", Status.PASS, fig.id, "Figure",
              f"Figure {fig.id} traces to {ds.id} ('{ds.path}'), columns '{fig.x_column}' and '{fig.y_column}'.", related=[ds.id])


# --------------------------------------------------------------------------- entry point

@contextlib.contextmanager
def _step(c: _Collector, project_id: str, name: str):
    """One group of checks. An unexpected error inside it is reported as FAIL and the other groups still run,
    so a record in a form the audit does not handle never stops the audit and never looks like PASS."""
    try:
        yield
    except Exception as exc:  # noqa: BLE001 - fail closed on anything the checks did not anticipate
        c.add("RF-INT-001", "INTERNAL_ERROR", Status.FAIL, project_id, "Project",
              f"The {name} could not run: {type(exc).__name__}: {exc}",
              "A record has a form ResearchForge does not handle. Correct it, or report this message with the project manifest. "
              "Treat the rest of this audit as incomplete.",
              details={"step": name, "exception": type(exc).__name__})


def audit(project: Project) -> AuditResult:
    t0 = time.perf_counter()
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    c = _Collector()
    tables: dict[str, LoadedTable | None] = {}
    info: list[dict] = []
    vrs: list[VerificationResult] = []
    with _step(c, project.project_id, "ID check"):
        _check_ids(project, c)
    with _step(c, project.project_id, "parameter checks"):
        _check_parameters(project, c)
    with _step(c, project.project_id, "boundary condition checks"):
        _check_boundary_conditions(project, c)
    with _step(c, project.project_id, "equation checks"):
        _check_equations(project, c)
    with _step(c, project.project_id, "data file checks"):
        _check_datasets(project, c, tables, info)
    for ds in project.datasets if isinstance(project.datasets, list) else []:
        tables.setdefault(ds.id, None)  # a data file the checks could not reach is unreadable, not missing
    with _step(c, project.project_id, "parameter cross-checks against the data logs"):
        _check_dataset_parameters_and_bc(project, c)
    with _step(c, project.project_id, "boundary condition consistency checks"):
        _check_bc_consistency(project, c)
    with _step(c, project.project_id, "evidence checks"):
        _check_evidence(project, c)
    with _step(c, project.project_id, "claim checks and numerical verifications"):
        _check_claims(project, c, tables, vrs)
    if not project.claims:
        c.add("RF-CLM-002", "NO_CLAIMS", Status.NOT_VERIFIED, project.project_id, "Project",
              "The project contains no claims, so nothing was verified. An empty project is not a passing project.",
              "Add the claims that the evidence is meant to support.")
    with _step(c, project.project_id, "figure checks"):
        _check_figures(project, c, tables)
    findings = c.items
    overall = worst_status(f.status for f in findings) if findings else Status.NOT_VERIFIED
    counts = {s.value: sum(1 for f in findings if f.status == s) for s in Status}
    input_hash = project.canonical_hash()
    res = AuditResult(project.project_id, findings, vrs, tables, info, started, time.perf_counter() - t0, input_hash, overall, counts)
    # file hashes are part of the audited input
    fp_input = input_hash + "".join(f"{r['dataset_id']}:{r['actual_sha256']}" for r in info)
    res.fingerprint = compute_fingerprint(findings, vrs, hashlib.sha256(fp_input.encode()).hexdigest())
    return res
