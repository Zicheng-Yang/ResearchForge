import ast
from pathlib import Path

import pint
import pytest

from researchforge import safe_expr
from researchforge.units import UnitError, compatible, convert, dimensionality_str, parse_unit, quantity

ROOT = Path(__file__).resolve().parent.parent


# ---- units --------------------------------------------------------------------------------

def test_length_conversion():
    assert convert(1500.0, "mm", "m") == pytest.approx(1.5)


def test_pressure_conversion():
    assert convert(200.0, "GPa", "Pa") == pytest.approx(2.0e11)
    assert convert(200.0, "MPa", "GPa") == pytest.approx(0.2)


def test_stiffness_conversion():
    assert convert(1.0, "N/mm", "N/m") == pytest.approx(1000.0)


def test_array_conversion():
    out = convert([1.0, 2.0, 3.0], "mm", "m")
    assert list(out) == pytest.approx([0.001, 0.002, 0.003])


def test_incompatible_conversion_raises():
    with pytest.raises(UnitError):
        convert(1.0, "N", "m")


def test_unparseable_unit_raises():
    with pytest.raises(UnitError):
        parse_unit("florps per blorp")


def test_dimensionless_aliases():
    for text in ("", "1", "dimensionless"):
        assert parse_unit(text).dimensionality == parse_unit("").dimensionality


def test_compatible_and_dimensionality():
    assert compatible("GPa", "Pa")
    assert compatible("N/m", "N/mm")
    assert not compatible("N*m", "N")
    assert "length" in dimensionality_str("mm")


def test_moment_is_not_force():
    assert parse_unit("N*m").dimensionality != parse_unit("N").dimensionality


# ---- safe expression evaluator ----------------------------------------------------------------

def test_free_symbols_excludes_functions_and_constants():
    assert safe_expr.free_symbols("F*L**3/(3*E*I)") == ["F", "L", "E", "I"]
    assert safe_expr.free_symbols("sqrt(a)*pi") == ["a"]


def test_evaluate_with_units():
    env = {"F": quantity(10.0, "N"), "L": quantity(0.3, "m"), "E": quantity(200.0, "GPa"), "I": quantity(4.5e-11, "m^4")}
    res = safe_expr.evaluate("F*L**3/(3*E*I)", env)
    assert res.to("m").magnitude == pytest.approx(0.01)


def test_evaluate_plain_numbers():
    assert safe_expr.evaluate("2*a + 3", {"a": 4.0}) == 11.0


def test_functions_work():
    assert safe_expr.evaluate("sqrt(a)", {"a": 9.0}) == pytest.approx(3.0)


def test_dimension_mismatch_in_sum_raises():
    with pytest.raises(pint.DimensionalityError):
        safe_expr.evaluate("a + b", {"a": quantity(1.0, "m"), "b": quantity(1.0, "s")})


@pytest.mark.parametrize("payload", [
    "__import__('os').system('echo x')",
    "a.__class__",
    "a[0]",
    "(lambda: 1)()",
    "[x for x in a]",
    "open('file.txt')",
    "a if a else 1",
    "'text'",
    "True",
    "a ** b",
    "2 ** 100",
    "eval('1')",
    "a; b",
    "",
    "   ",
    "a @ b",
    "a // b",
    "a % b",
    "not a",
    "a < b",
    "f'{a}'",
    "(a := 3)",
])
def test_unsafe_expressions_rejected(payload):
    with pytest.raises(safe_expr.UnsafeExpressionError):
        safe_expr.evaluate(payload, {"a": 2.0, "b": 3.0})


def test_overlong_expression_rejected():
    with pytest.raises(safe_expr.UnsafeExpressionError):
        safe_expr.evaluate("a+" * 300 + "a", {"a": 1.0})


def test_unknown_name_rejected():
    with pytest.raises(safe_expr.UnsafeExpressionError):
        safe_expr.evaluate("a + zzz", {"a": 1.0})


def test_core_never_calls_eval_exec_or_compile():
    """Static scan: no call to eval/exec/compile anywhere in the package or the app."""
    offenders = []
    files = list((ROOT / "researchforge").rglob("*.py")) + [ROOT / "app.py"]
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {"eval", "exec", "compile"}:
                offenders.append(f"{path.name}:{node.lineno}")
    assert offenders == []
