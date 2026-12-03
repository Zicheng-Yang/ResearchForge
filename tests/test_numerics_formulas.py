import numpy as np
import pint
import pytest
from scipy import stats

from researchforge import numerics
from researchforge.formulas import FORMULAS, evaluate_expression, evaluate_formula, to_equation
from researchforge.safe_expr import UnsafeExpressionError
from researchforge.units import compatible, quantity


# ---- linear fit ---------------------------------------------------------------------------------

def test_exact_line_is_recovered():
    x = np.arange(10.0)
    fit = numerics.linear_fit(x, 2.0 * x + 1.0)
    assert fit.slope == pytest.approx(2.0)
    assert fit.intercept == pytest.approx(1.0)
    assert fit.r2 == pytest.approx(1.0)
    assert np.allclose(fit.residuals, 0.0, atol=1e-12)


def test_fit_matches_scipy_linregress():
    rng = np.random.default_rng(7)
    x = np.linspace(0, 10, 25)
    y = 3.1 * x - 0.4 + rng.normal(0, 0.3, x.size)
    fit = numerics.linear_fit(x, y)
    ref = stats.linregress(x, y)
    assert fit.slope == pytest.approx(ref.slope, rel=1e-10)
    assert fit.intercept == pytest.approx(ref.intercept, rel=1e-10)
    assert fit.r2 == pytest.approx(ref.rvalue**2, rel=1e-10)
    assert fit.slope_stderr == pytest.approx(ref.stderr, rel=1e-10)
    assert fit.intercept_stderr == pytest.approx(ref.intercept_stderr, rel=1e-10)
    lo, hi = fit.slope_ci95
    assert lo < fit.slope < hi


def test_residuals_sum_to_zero_and_orthogonal_to_x():
    rng = np.random.default_rng(1)
    x = rng.uniform(0, 5, 30)
    y = 1.5 * x + rng.normal(0, 0.2, 30)
    fit = numerics.linear_fit(x, y)
    assert abs(fit.residuals.sum()) < 1e-9
    assert abs(np.dot(fit.residuals, x)) < 1e-9


@pytest.mark.parametrize("x,y", [
    ([1.0, 2.0], [1.0, 2.0]),
    ([1.0, 1.0, 1.0], [1.0, 2.0, 3.0]),
    ([1.0, 2.0, np.nan], [1.0, 2.0, 3.0]),
    ([1.0, 2.0, 3.0], [1.0, 2.0]),
    ([], []),
    ([[1.0, 2.0, 3.0]], [[1.0, 2.0, 3.0]]),
    ([1.0, 2.0, np.inf], [1.0, 2.0, 3.0]),
])
def test_fit_rejects_bad_input(x, y):
    with pytest.raises(numerics.NumericsError):
        numerics.linear_fit(x, y)


# ---- error metrics -------------------------------------------------------------------------------

def test_rmse_known_value():
    assert numerics.rmse([1, 2, 3], [1, 2, 4]) == pytest.approx(np.sqrt(1 / 3))


def test_nrmse_known_value():
    assert numerics.nrmse([1, 2, 3], [1, 2, 4]) == pytest.approx(np.sqrt(1 / 3) / (7 / 3))


def test_max_relative_error_ignores_points_near_zero():
    obs = [0.0, 10.0, 20.0]
    pred = [0.5, 10.5, 20.0]  # the first point would give an infinite relative error
    assert numerics.max_relative_error(pred, obs) == pytest.approx(0.05)


def test_relative_difference():
    assert numerics.relative_difference(101.0, 100.0) == pytest.approx(0.01)
    assert numerics.relative_difference(0.5, 0.0) == 0.5


def test_nrmse_undefined_for_zero_observations():
    with pytest.raises(numerics.NumericsError):
        numerics.nrmse([1, 2], [0, 0])


def test_residual_summary_keys():
    s = numerics.residual_summary([1.0, -1.0, 1.0, -1.0, 0.5])
    assert set(s) == {"mean", "std", "max_abs", "lag1_autocorrelation"}
    assert s["max_abs"] == 1.0
    assert s["lag1_autocorrelation"] < 0


# ---- formulas ------------------------------------------------------------------------------------

BEAM = {"F": (10.0, "N"), "L": (0.30, "m"), "E": (200.0, "GPa"), "b": (20.0, "mm"), "h": (3.0, "mm")}


def test_cantilever_deflection_worked_example():
    # I = 20e-3 * (3e-3)^3 / 12 = 4.5e-11 m^4 ; delta = 10 * 0.3^3 / (3 * 200e9 * 4.5e-11) = 0.01 m
    res = evaluate_formula("cantilever_tip_deflection", BEAM)
    assert res.to("m").magnitude == pytest.approx(0.01, rel=1e-12)
    assert res.to("mm").magnitude == pytest.approx(10.0, rel=1e-12)


def test_cantilever_stiffness_worked_example():
    res = evaluate_formula("cantilever_tip_stiffness", {k: v for k, v in BEAM.items() if k != "F"})
    assert res.to("N/m").magnitude == pytest.approx(1000.0, rel=1e-12)


def test_second_moment_of_area():
    res = evaluate_formula("second_moment_rectangle", {"b": (20.0, "mm"), "h": (3.0, "mm")})
    assert res.to("m^4").magnitude == pytest.approx(4.5e-11, rel=1e-12)


def test_hooke_law():
    assert evaluate_formula("hooke_spring", {"k": (1000.0, "N/m"), "x": (5.0, "mm")}).to("N").magnitude == pytest.approx(5.0)


def test_unit_choice_does_not_change_result():
    a = evaluate_formula("cantilever_tip_deflection", BEAM)
    alt = dict(BEAM, L=(300.0, "mm"), E=(2.0e5, "MPa"), b=(0.02, "m"), h=(0.003, "m"))
    b = evaluate_formula("cantilever_tip_deflection", alt)
    assert a.to("m").magnitude == pytest.approx(b.to("m").magnitude, rel=1e-12)


def test_wrong_unit_for_modulus_is_rejected():
    bad = dict(BEAM, E=(200.0, "N/m"))
    with pytest.raises(pint.DimensionalityError):
        evaluate_formula("cantilever_tip_deflection", bad)


def test_missing_input_is_reported():
    with pytest.raises(UnsafeExpressionError):
        evaluate_formula("cantilever_tip_deflection", {"F": (1.0, "N")})


def test_custom_expression_with_units():
    res = evaluate_expression("m*g*h", {"m": (2.0, "kg"), "g": (9.81, "m/s^2"), "h": (10.0, "m")}, "J")
    assert res.magnitude == pytest.approx(196.2)


@pytest.mark.parametrize("key", list(FORMULAS))
def test_library_formulas_are_dimensionally_consistent(key):
    spec = FORMULAS[key]
    env = {s: quantity(1.0, u) for s, u, _, _ in spec.symbols}
    from researchforge import safe_expr
    out = safe_expr.evaluate(spec.expression, env)
    assert out.dimensionality == quantity(1.0, spec.output_unit).dimensionality


@pytest.mark.parametrize("key", list(FORMULAS))
def test_library_formulas_document_everything(key):
    spec = FORMULAS[key]
    assert spec.assumptions and spec.validity_note and spec.reference
    assert all(compatible(u, u) for _, u, _, _ in spec.symbols)
    eq = to_equation(key, "EQ_X")
    assert eq.assumptions and eq.symbols and eq.output_unit
