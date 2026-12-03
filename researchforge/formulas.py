"""Documented formula library. Each formula states symbols, units, assumptions and validity."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import safe_expr
from .models import Equation, EquationSymbol
from .units import parse_unit, quantity


@dataclass(frozen=True)
class FormulaSpec:
    key: str
    name: str
    expression: str
    output_symbol: str
    output_unit: str
    symbols: tuple[tuple[str, str, str, str], ...]  # (symbol, unit, role, meaning)
    assumptions: tuple[str, ...]
    validity_note: str
    valid_bc_types: tuple[str, ...] = ()
    validity: tuple[dict, ...] = field(default_factory=tuple)
    reference: str = ""


FORMULAS: dict[str, FormulaSpec] = {
    "cantilever_tip_deflection": FormulaSpec(
        key="cantilever_tip_deflection",
        name="Cantilever tip deflection under an end load",
        expression="F*L**3/(3*E*(b*h**3/12))",
        output_symbol="delta",
        output_unit="m",
        symbols=(
            ("F", "N", "variable", "Transverse tip load"),
            ("L", "m", "parameter", "Free length of the beam"),
            ("E", "Pa", "parameter", "Young's modulus"),
            ("b", "m", "parameter", "Cross-section width"),
            ("h", "m", "parameter", "Cross-section height (thickness in the bending direction)"),
        ),
        assumptions=(
            "Euler-Bernoulli beam theory (shear deformation neglected)",
            "Linear elastic, homogeneous, isotropic material",
            "Constant rectangular cross-section",
            "Small deflections: delta / L below 0.1",
            "Ideal fixed support at one end, load applied at the free end",
        ),
        validity_note="Small deflection, delta/L < 0.1, slenderness L/h > 10.",
        valid_bc_types=("fixed-free",),
        validity=({"symbol": "F", "min": 0.0, "max": 30.0, "unit": "N"},),
        reference="Standard Euler-Bernoulli result: delta = F L^3 / (3 E I), I = b h^3 / 12.",
    ),
    "cantilever_tip_stiffness": FormulaSpec(
        key="cantilever_tip_stiffness",
        name="Cantilever tip stiffness",
        expression="3*E*(b*h**3/12)/L**3",
        output_symbol="k",
        output_unit="N/m",
        symbols=(
            ("L", "m", "parameter", "Free length of the beam"),
            ("E", "Pa", "parameter", "Young's modulus"),
            ("b", "m", "parameter", "Cross-section width"),
            ("h", "m", "parameter", "Cross-section height"),
        ),
        assumptions=(
            "Same assumptions as the tip deflection formula",
            "Stiffness is the ratio of tip load to tip deflection",
        ),
        validity_note="Valid while the tip load-deflection relation is linear (delta/L < 0.1).",
        valid_bc_types=("fixed-free",),
        reference="k = 3 E I / L^3.",
    ),
    "second_moment_rectangle": FormulaSpec(
        key="second_moment_rectangle",
        name="Second moment of area, rectangle",
        expression="b*h**3/12",
        output_symbol="I",
        output_unit="m^4",
        symbols=(
            ("b", "m", "parameter", "Width"),
            ("h", "m", "parameter", "Height in the bending direction"),
        ),
        assumptions=("Solid rectangular section", "Bending about the centroidal axis parallel to b"),
        validity_note="Solid rectangles only.",
        reference="I = b h^3 / 12.",
    ),
    "hooke_spring": FormulaSpec(
        key="hooke_spring",
        name="Hooke's law for a linear spring",
        expression="k*x",
        output_symbol="F",
        output_unit="N",
        symbols=(
            ("k", "N/m", "parameter", "Spring constant"),
            ("x", "m", "variable", "Extension from the rest length"),
        ),
        assumptions=("Linear elastic spring", "Massless spring, quasi-static loading"),
        validity_note="Valid below the elastic limit of the spring.",
        reference="F = k x.",
    ),
}


def to_equation(key: str, eq_id: str, source: str = "", valid_bc_types: list[str] | None = None) -> Equation:
    """Create a project Equation record from a library formula."""
    spec = FORMULAS[key]
    return Equation(
        id=eq_id,
        name=spec.name,
        expression=spec.expression,
        output_symbol=spec.output_symbol,
        output_unit=spec.output_unit,
        symbols=[EquationSymbol(s, u, r, m) for s, u, r, m in spec.symbols],
        assumptions=list(spec.assumptions),
        validity=[dict(v) for v in spec.validity],
        validity_note=spec.validity_note,
        valid_bc_types=list(valid_bc_types if valid_bc_types is not None else spec.valid_bc_types),
        source=source or f"researchforge.formulas:{key}",
    )


def evaluate_formula(key: str, inputs: dict[str, tuple[float, str]]):
    """Evaluate a library formula. `inputs` maps symbol -> (value, unit). Returns a Pint quantity in the output unit."""
    spec = FORMULAS[key]
    return evaluate_expression(spec.expression, inputs, spec.output_unit)


def evaluate_expression(expression: str, inputs: dict[str, tuple[float, str]], output_unit: str | None = None):
    """Evaluate a user expression safely with unit-carrying inputs."""
    needed = safe_expr.free_symbols(expression)
    missing = [n for n in needed if n not in inputs]
    if missing:
        raise safe_expr.UnsafeExpressionError(f"missing input values for: {', '.join(missing)}")
    env = {name: quantity(val, unit) for name, (val, unit) in inputs.items() if name in needed}
    result = safe_expr.evaluate(expression, env)
    if output_unit:
        result = result.to(parse_unit(output_unit))
    return result
