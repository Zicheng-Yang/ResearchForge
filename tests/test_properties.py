"""Property-based tests (Hypothesis) for the data consistency rules. See design.md, 'Correctness properties'."""
import copy
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from researchforge import numerics, safe_expr
from researchforge.auditor import audit
from researchforge.demo_builder import DEMO_ROOT
from researchforge.loader import LoadedTable, load_project
from researchforge.models import Status, worst_status
from researchforge.units import convert, quantity
from researchforge.verification import run_verification

FAST = settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
SLOW = settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture])

CLEAN = load_project(DEMO_ROOT / "DEMO_CLEAN")  # read only, never modified in place; tests deep-copy it


def _fresh():
    return copy.deepcopy(CLEAN)


# P1 ------------------------------------------------------------------------------------------------
@FAST
@given(a=st.floats(-1e3, 1e3), b=st.floats(-1e3, 1e3),
       xs=st.lists(st.floats(-100, 100), min_size=3, max_size=30, unique=True))
def test_p1_exact_line_is_recovered(a, b, xs):
    x = np.array(xs)
    assume(np.ptp(x) >= 1.0)
    fit = numerics.linear_fit(x, a * x + b)
    scale = max(1.0, abs(a), abs(b))
    assert abs(fit.slope - a) <= 1e-6 * scale
    assert abs(fit.intercept - b) <= 1e-6 * scale
    assert np.max(np.abs(fit.residuals)) <= 1e-6 * scale * 100


# P2 ------------------------------------------------------------------------------------------------
@FAST
@given(a=st.lists(st.floats(-1e6, 1e6), min_size=1, max_size=40), shift=st.floats(-1e3, 1e3))
def test_p2_rmse_properties(a, shift):
    arr = np.array(a)
    other = arr + shift
    assert numerics.rmse(arr, arr) == 0.0
    assert numerics.rmse(arr, other) >= 0.0
    assert numerics.rmse(arr, other) == numerics.rmse(other, arr)
    if abs(shift) > 1e-9:
        assert numerics.rmse(arr, other) > 0.0


# P3 ------------------------------------------------------------------------------------------------
@FAST
@given(value=st.floats(1e-6, 1e6), pair=st.sampled_from([("mm", "m"), ("GPa", "Pa"), ("N/mm", "N/m"), ("kN", "N"), ("MPa", "GPa"), ("inch", "mm")]))
def test_p3_unit_round_trip(value, pair):
    there = convert(value, pair[0], pair[1])
    back = convert(there, pair[1], pair[0])
    assert abs(back - value) <= 1e-9 * abs(value)


# P4 ------------------------------------------------------------------------------------------------
pos = st.floats(1e-3, 1e3)


@FAST
@given(F=pos, L=pos, E=pos, b=pos, h=pos)
def test_p4_safe_evaluator_matches_numpy(F, L, E, b, h):
    direct = F * L**3 / (3 * E * (b * h**3 / 12))
    via = safe_expr.evaluate("F*L**3/(3*E*(b*h**3/12))", {"F": F, "L": L, "E": E, "b": b, "h": h})
    assert abs(via - direct) <= 1e-12 * abs(direct)
    q = safe_expr.evaluate("F*L**3/(3*E*(b*h**3/12))", {"F": quantity(F, "N"), "L": quantity(L, "m"), "E": quantity(E, "Pa"),
                                                       "b": quantity(b, "m"), "h": quantity(h, "m")})
    assert abs(q.to("m").magnitude - direct) <= 1e-9 * abs(direct)


# P5 ------------------------------------------------------------------------------------------------
def _verify_with(loads, factors):
    proj = _fresh()
    loads = np.array(loads)
    df = pd.DataFrame({"load_N": loads, "tip_deflection_mm": loads * factors})  # model gives delta[mm] = F[N] for k = 1000 N/m
    res, _ = run_verification(proj, proj.get("claims", "CL_1"), {"DS_LOAD": LoadedTable(df, [], [], len(df))})
    return res


@FAST
@given(loads=st.lists(st.floats(1.0, 30.0), min_size=3, max_size=20),
       noise=st.lists(st.floats(-0.01, 0.01), min_size=20, max_size=20))  # <= 1 % relative noise, tolerance is 5 %
def test_p5_data_within_tolerance_passes(loads, noise):
    factors = 1.0 + np.array(noise[: len(loads)])
    res = _verify_with(loads, factors)
    assert res.status == Status.PASS, res.message


@FAST
@given(loads=st.lists(st.floats(1.0, 30.0), min_size=3, max_size=20),
       scale=st.one_of(st.floats(1.2, 50.0), st.floats(0.02, 0.8)))
def test_p5_scaled_data_fails(loads, scale):
    res = _verify_with(loads, np.full(len(loads), scale))
    assert res.status == Status.FAIL


# P6 ------------------------------------------------------------------------------------------------
@SLOW
@given(pos_frac=st.floats(0.0, 0.999), delta=st.integers(1, 255))
def test_p6_any_byte_change_fails_the_hash_check(pos_frac, delta):
    tmp = Path(tempfile.mkdtemp())
    try:
        dest = tmp / "p"
        shutil.copytree(DEMO_ROOT / "DEMO_CLEAN", dest)
        proj = load_project(dest)
        path = dest / proj.dataset("DS_LOAD").path
        data = bytearray(path.read_bytes())
        i = int(pos_frac * len(data))
        data[i] = (data[i] + delta) % 256
        path.write_bytes(bytes(data))
        res = audit(proj)
        assert any(f.check_id == "RF-HSH-001" and f.status == Status.FAIL and f.object_id == "DS_LOAD" for f in res.findings)
        assert res.overall == Status.FAIL
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_p6_unchanged_file_passes_hash_check():
    res = audit(_fresh())
    assert any(f.check_id == "RF-HSH-001" and f.status == Status.PASS for f in res.findings)


# P7 ------------------------------------------------------------------------------------------------
@FAST
@given(statuses=st.lists(st.sampled_from(list(Status)), min_size=1, max_size=30))
def test_p7_overall_status_is_max_severity(statuses):
    overall = worst_status(statuses)
    assert overall.severity == max(s.severity for s in statuses)
    assert (overall == Status.PASS) == all(s == Status.PASS for s in statuses)
    if Status.FAIL in statuses:
        assert overall == Status.FAIL


def test_p7_audit_overall_matches_findings():
    for name in ("DEMO_CLEAN", "DEMO_CONFLICT"):
        res = audit(load_project(DEMO_ROOT / name))
        assert res.overall == worst_status(f.status for f in res.findings)


# P8 ------------------------------------------------------------------------------------------------
@FAST
@given(data=st.data())
def test_p8_duplicate_id_always_reported(data):
    proj = _fresh()
    kind, obj_id, obj = data.draw(st.sampled_from(proj.all_objects()))
    collection = {"Claim": "claims", "Evidence": "evidence", "Dataset": "datasets", "Equation": "equations", "Parameter": "parameters",
                  "Boundary Condition": "boundary_conditions", "Figure": "figures"}[kind]
    getattr(proj, collection).append(copy.deepcopy(obj))
    res = audit(proj)
    assert any(f.check_id == "RF-ID-001" and f.status == Status.FAIL and f.object_id == obj_id for f in res.findings)
    assert res.overall == Status.FAIL


# P9 ------------------------------------------------------------------------------------------------
@FAST
@given(factor=st.one_of(st.floats(1.00001, 20.0), st.floats(0.05, 0.99999)))
def test_p9_declared_parameter_mismatch_always_reported(factor):
    proj = _fresh()
    proj.dataset("DS_LOAD").declared_parameters[0]["value"] = 300.0 * factor
    res = audit(proj)
    assert any(f.check_id == "RF-PAR-001" and f.status == Status.FAIL and f.object_id == "P_L" for f in res.findings)


@FAST
@given(rel=st.floats(-1e-8, 1e-8))
def test_p9_tiny_difference_is_not_a_mismatch(rel):
    proj = _fresh()
    proj.dataset("DS_LOAD").declared_parameters[0]["value"] = 300.0 * (1.0 + rel)
    res = audit(proj)
    assert not any(f.check_id == "RF-PAR-001" and f.status == Status.FAIL for f in res.findings)


# P10 -----------------------------------------------------------------------------------------------
@FAST
@given(e=st.floats(1.0, 500.0), l=st.floats(0.1, 0.6))
def test_p10_audit_is_deterministic(e, l):
    proj = _fresh()
    proj.get("parameters", "P_E").value = e
    proj.get("parameters", "P_L").value = l
    a, b = audit(proj), audit(copy.deepcopy(proj))
    assert a.fingerprint == b.fingerprint
    assert a.overall == b.overall


# P11 -----------------------------------------------------------------------------------------------
_TEMPLATES = ["{n}.__class__", "{n}[0]", "(lambda: {n})()", "[{n} for _ in {n}]", "__import__('{n}')", "open('{n}')",
              "{n}.real", "{n} if {n} else 1", "'{n}'", "{n}({n})", "{n}**{n}", "{n}; {n}", "{n} < 1", "{n} and {n}", "-{n}.x"]


@FAST
@given(name=st.from_regex(r"[a-z]{1,8}", fullmatch=True), template=st.sampled_from(_TEMPLATES))
def test_p11_unsafe_syntax_is_never_evaluated(name, template):
    assume(name not in {"sqrt", "abs", "sin", "cos", "exp", "log", "pi"})
    expr = template.format(n=name)
    try:
        safe_expr.evaluate(expr, {name: 2.0})
    except safe_expr.UnsafeExpressionError:
        return
    raise AssertionError(f"expression was evaluated: {expr!r}")
