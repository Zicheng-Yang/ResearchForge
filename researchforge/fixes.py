"""Pure correction functions. Each returns a new Project and appends to its change log."""
from __future__ import annotations

from .loader import resolve_dataset_path, sha256_file
from .models import Evidence, Project, finite_number


class FixError(ValueError):
    """The requested correction cannot be applied."""


def _find(project: Project, collection: str, obj_id: str):
    obj = project.get(collection, obj_id)
    if obj is None:
        raise FixError(f"{collection[:-1]} '{obj_id}' not found")
    return obj


def _value_text(p) -> str:
    """A parameter value for the change log: a number as before, anything else as it was written."""
    value, _ = finite_number(p.value)
    return f"{value:g}" if value is not None else repr(p.value)


def set_parameter(project: Project, param_id: str, value: float | None = None, unit: str | None = None) -> Project:
    new = project.copy()
    p = _find(new, "parameters", param_id)
    before = f"{_value_text(p)} {p.unit}"
    if value is not None:
        p.value = float(value)
    if unit is not None:
        p.unit = unit
    after = f"{_value_text(p)} {p.unit}"
    if before != after:
        new.change_log.append(f"Parameter {param_id}: {before} -> {after}")
    return new


def set_dataset_bc(project: Project, dataset_id: str, bc_id: str) -> Project:
    new = project.copy()
    ds = _find(new, "datasets", dataset_id)
    if bc_id and new.bc(bc_id) is None:
        raise FixError(f"boundary condition '{bc_id}' not found")
    if ds.bc_id != bc_id:
        new.change_log.append(f"Dataset {dataset_id}: boundary condition {ds.bc_id or '(none)'} -> {bc_id or '(none)'}")
        ds.bc_id = bc_id
    return new


def add_evidence(project: Project, claim_id: str, evidence_id: str, kind: str = "dataset", ref_id: str = "",
                 description: str = "", source: str = "added in ResearchForge UI") -> Project:
    """Attach evidence to a claim. Creates the evidence record if its ID does not exist yet."""
    new = project.copy()
    claim = _find(new, "claims", claim_id)
    if new.get("evidence", evidence_id) is None:
        new.evidence.append(Evidence(id=evidence_id, kind=kind, ref_id=ref_id, description=description, source=source))
        new.change_log.append(f"Evidence {evidence_id} created ({kind} -> {ref_id})")
    if evidence_id not in claim.evidence_ids:
        claim.evidence_ids.append(evidence_id)
        new.change_log.append(f"Claim {claim_id}: evidence {evidence_id} attached")
    return new


def repin_hash(project: Project, dataset_id: str) -> Project:
    """Accept the file's current content as the reviewed version. The caller must have reviewed the change."""
    new = project.copy()
    ds = _find(new, "datasets", dataset_id)
    try:
        path = resolve_dataset_path(new, ds)
    except Exception as exc:
        raise FixError(str(exc)) from exc
    if not path.is_file():
        raise FixError(f"file of dataset {dataset_id} does not exist")
    actual = sha256_file(path)
    if ds.sha256 != actual:
        new.change_log.append(f"Dataset {dataset_id}: pinned SHA-256 {ds.sha256[:12] or '(none)'}... -> {actual[:12]}... (re-pinned after review)")
        ds.sha256 = actual
    return new


def set_figure_source(project: Project, figure_id: str, dataset_id: str, x_column: str, y_column: str) -> Project:
    new = project.copy()
    fig = _find(new, "figures", figure_id)
    if new.dataset(dataset_id) is None:
        raise FixError(f"dataset '{dataset_id}' not found")
    fig.dataset_id, fig.x_column, fig.y_column = dataset_id, x_column, y_column
    new.change_log.append(f"Figure {figure_id}: linked to dataset {dataset_id} ({x_column} vs {y_column})")
    return new


def set_declared_parameter(project: Project, dataset_id: str, symbol: str, value: float, unit: str) -> Project:
    """Correct the value a dataset declares for a symbol (metadata correction)."""
    new = project.copy()
    ds = _find(new, "datasets", dataset_id)
    for decl in ds.declared_parameters:
        if decl.get("symbol") == symbol:
            decl["value"], decl["unit"] = float(value), unit
            break
    else:
        ds.declared_parameters.append({"symbol": symbol, "value": float(value), "unit": unit})
    new.change_log.append(f"Dataset {dataset_id}: declared {symbol} = {value:g} {unit}")
    return new


def rename_id(project: Project, collection: str, old_id: str, new_id: str, occurrence: int = 1) -> Project:
    """Rename the n-th record (1-based) with `old_id`. References that name `old_id` are NOT rewritten for later occurrences."""
    new = project.copy()
    if any(o.id == new_id for o in getattr(new, collection)):
        raise FixError(f"ID '{new_id}' is already used")
    matches = [o for o in getattr(new, collection) if o.id == old_id]
    if len(matches) < occurrence:
        raise FixError(f"occurrence {occurrence} of '{old_id}' not found")
    matches[occurrence - 1].id = new_id
    new.change_log.append(f"{collection}: duplicate '{old_id}' (occurrence {occurrence}) renamed to '{new_id}'")
    return new
