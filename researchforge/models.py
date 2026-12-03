"""Structured evidence objects and the Project container."""
from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import math
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class Status(str, Enum):
    PASS = "PASS"
    WARNING = "WARNING"
    FAIL = "FAIL"
    NOT_VERIFIED = "NOT_VERIFIED"

    @property
    def severity(self) -> int:
        return _SEVERITY[self]


_SEVERITY = {
    Status.PASS: 0,
    Status.WARNING: 1,
    Status.NOT_VERIFIED: 2,
    Status.FAIL: 3,
}


def worst_status(statuses) -> Status:
    """Worst status by severity FAIL > NOT_VERIFIED > WARNING > PASS. Empty gives NOT_VERIFIED."""
    statuses = list(statuses)
    if not statuses:
        return Status.NOT_VERIFIED
    return max(statuses, key=lambda s: s.severity)


def finite_number(value) -> tuple[float | None, str]:
    """Read a value of the manifest as a finite number.

    Returns (number, "") for a finite number (a number written as text is accepted). Otherwise it returns
    (None, reason) with reason "missing" (no value), "non-numeric" (text or a type that is not a number) or
    "non-finite" (NaN, infinity). Such a value is never treated as equal to another value.
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, "missing"
    if isinstance(value, bool):  # True would otherwise become 1.0
        return None, "non-numeric"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None, "non-numeric"
    if not math.isfinite(number):
        return None, "non-finite"
    return number, ""


def positive_number(value) -> tuple[float | None, str]:
    """Read a tolerance: a finite number above zero.

    Returns (number, ""), or (None, reason) with the reasons of finite_number and "not positive" for zero and
    negative numbers. There is no upper limit.
    """
    number, reason = finite_number(value)
    if number is not None and number <= 0:
        return None, "not positive"
    return number, reason


@dataclass
class Parameter:
    id: str
    name: str = ""
    symbol: str = ""
    value: float | None = None  # None: no value was given. It is reported as missing; it never becomes 0.
    unit: str = ""
    expected_unit: str = ""  # reference unit that fixes the expected dimension, optional
    source: str = ""


@dataclass
class BoundaryCondition:
    id: str
    name: str = ""
    bc_type: str = ""
    description: str = ""
    source: str = ""


@dataclass
class Dataset:
    id: str
    name: str = ""
    path: str = ""
    sha256: str = ""
    columns: dict[str, str] = field(default_factory=dict)  # column -> unit
    bc_id: str = ""
    declared_parameters: list[dict[str, Any]] = field(default_factory=list)
    source: str = ""


@dataclass
class EquationSymbol:
    symbol: str
    unit: str = ""
    role: str = "parameter"  # "parameter" or "variable"
    meaning: str = ""


@dataclass
class Equation:
    id: str
    name: str = ""
    expression: str = ""
    output_symbol: str = ""
    output_unit: str = ""
    symbols: list[EquationSymbol] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    validity: list[dict[str, Any]] = field(default_factory=list)
    validity_note: str = ""
    valid_bc_types: list[str] = field(default_factory=list)
    source: str = ""


@dataclass
class Figure:
    id: str
    title: str = ""
    dataset_id: str = ""
    x_column: str = ""
    y_column: str = ""
    equation_id: str = ""
    kind: str = "model_vs_data"
    source: str = ""


@dataclass
class Evidence:
    id: str
    kind: str = "dataset"  # dataset | equation | figure | parameter | document
    ref_id: str = ""
    description: str = ""
    source: str = ""


@dataclass
class VerificationSpec:
    type: str = "model_vs_data"  # model_vs_data | linear_fit
    equation_id: str = ""
    dataset_id: str = ""
    input_columns: dict[str, str] = field(default_factory=dict)  # equation symbol -> column
    output_column: str = ""
    x_column: str = ""
    y_column: str = ""
    expected_equation_id: str = ""
    metric: str = "nrmse"  # nrmse | max_rel_error | slope_rel_error
    tolerance: float | None = None  # None: the claim gives no tolerance, so the project default applies


@dataclass
class Claim:
    id: str
    text: str = ""
    evidence_ids: list[str] = field(default_factory=list)
    verification: VerificationSpec | None = None
    source: str = ""


_COLLECTIONS = {
    "parameters": Parameter,
    "boundary_conditions": BoundaryCondition,
    "datasets": Dataset,
    "equations": Equation,
    "figures": Figure,
    "evidence": Evidence,
    "claims": Claim,
}


def _known(cls, data: dict) -> dict:
    """The fields of a record that the dataclass knows. A JSON null counts as 'not given' and takes the default."""
    names = {f.name for f in dataclasses.fields(cls)}
    return {k: v for k, v in data.items() if k in names and v is not None}


def _build_equation(d: dict) -> Equation:
    d = dict(d)
    d["symbols"] = [EquationSymbol(**_known(EquationSymbol, s)) for s in d.get("symbols", [])]
    return Equation(**_known(Equation, d))


def _build_claim(d: dict) -> Claim:
    d = dict(d)
    # Evidence IDs are used as text everywhere (messages, graph nodes, reports): null is dropped, anything else is text.
    ids = d.get("evidence_ids")
    if isinstance(ids, list):
        d["evidence_ids"] = [str(e) for e in ids if e is not None]
    v = d.get("verification")
    d["verification"] = VerificationSpec(**_known(VerificationSpec, v)) if v else None
    return Claim(**_known(Claim, d))


@dataclass
class Project:
    project_id: str
    title: str = ""
    description: str = ""
    synthetic: bool = True
    base_dir: Path | None = None
    parameters: list[Parameter] = field(default_factory=list)
    boundary_conditions: list[BoundaryCondition] = field(default_factory=list)
    datasets: list[Dataset] = field(default_factory=list)
    equations: list[Equation] = field(default_factory=list)
    figures: list[Figure] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    claims: list[Claim] = field(default_factory=list)
    default_tolerance: float = 0.05
    change_log: list[str] = field(default_factory=list)

    # ---- construction -------------------------------------------------
    @classmethod
    def from_dict(cls, data: dict, base_dir: Path | None = None) -> "Project":
        if not isinstance(data, dict):
            raise ValueError("Project manifest must be a JSON object")
        default, _ = positive_number(data.get("default_tolerance", 0.05))
        if default is None:  # null, text, a boolean, infinity, NaN, zero or negative: never loaded as a usable tolerance
            raise ValueError(f"default_tolerance must be a positive number, not {data.get('default_tolerance')!r}")
        proj = cls(
            project_id=str(data.get("project_id", "UNNAMED")),
            title=str(data.get("title", "")),
            description=str(data.get("description", "")),
            synthetic=bool(data.get("synthetic", False)),
            base_dir=Path(base_dir) if base_dir else None,
            default_tolerance=default,
            change_log=list(data.get("change_log", [])),
        )
        for key, klass in _COLLECTIONS.items():
            items = data.get(key, [])
            if not isinstance(items, list):
                raise ValueError(f"'{key}' must be a list")
            built = []
            for item in items:
                if not isinstance(item, dict):
                    raise ValueError(f"Entries of '{key}' must be objects")
                if item.get("id") is None:
                    raise ValueError(f"Every entry of '{key}' must have an id")
                if key == "equations":
                    built.append(_build_equation(item))
                elif key == "claims":
                    built.append(_build_claim(item))
                else:
                    built.append(klass(**_known(klass, item)))
            setattr(proj, key, built)
        return proj

    def to_dict(self) -> dict:
        out: dict[str, Any] = {
            "project_id": self.project_id,
            "title": self.title,
            "description": self.description,
            "synthetic": self.synthetic,
            "default_tolerance": self.default_tolerance,
        }
        for key in _COLLECTIONS:
            out[key] = [dataclasses.asdict(o) for o in getattr(self, key)]
        out["change_log"] = list(self.change_log)
        return out

    def copy(self) -> "Project":
        return copy.deepcopy(self)

    def canonical_hash(self) -> str:
        """SHA-256 of the manifest content (without the change log) in canonical JSON."""
        d = self.to_dict()
        d.pop("change_log", None)
        blob = json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    # ---- lookup -------------------------------------------------------
    def all_objects(self) -> list[tuple[str, str, Any]]:
        """(kind, id, object) for every record, duplicates included."""
        rows = []
        for key, kind in (
            ("claims", "Claim"),
            ("evidence", "Evidence"),
            ("datasets", "Dataset"),
            ("equations", "Equation"),
            ("parameters", "Parameter"),
            ("boundary_conditions", "Boundary Condition"),
            ("figures", "Figure"),
        ):
            for obj in getattr(self, key):
                rows.append((kind, obj.id, obj))
        return rows

    def get(self, collection: str, obj_id: str):
        for obj in getattr(self, collection):
            if obj.id == obj_id:
                return obj
        return None

    def dataset(self, obj_id: str) -> Dataset | None:
        return self.get("datasets", obj_id)

    def equation(self, obj_id: str) -> Equation | None:
        return self.get("equations", obj_id)

    def bc(self, obj_id: str) -> BoundaryCondition | None:
        return self.get("boundary_conditions", obj_id)

    def parameter_by_symbol(self, symbol: str) -> list[Parameter]:
        return [p for p in self.parameters if p.symbol == symbol]


@dataclass
class Finding:
    check_id: str  # e.g. RF-HSH-001
    code: str  # short machine name
    status: Status
    object_id: str
    object_kind: str
    message: str
    remediation: str = ""
    related_ids: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d["status"] = self.status.value
        return d


@dataclass
class VerificationResult:
    id: str
    claim_id: str
    type: str
    status: Status
    message: str = ""
    metrics: dict[str, Any] = field(default_factory=dict)
    tolerance: float | None = None
    metric: str = ""
    equation_id: str = ""
    dataset_id: str = ""
    series: dict[str, Any] = field(default_factory=dict)  # arrays for plotting, not exported in full

    def to_dict(self, include_series: bool = False) -> dict:
        d = {
            "id": self.id,
            "claim_id": self.claim_id,
            "type": self.type,
            "status": self.status.value,
            "message": self.message,
            "metrics": self.metrics,
            "tolerance": self.tolerance,
            "metric": self.metric,
            "equation_id": self.equation_id,
            "dataset_id": self.dataset_id,
        }
        if include_series:
            d["series"] = self.series
        return d
