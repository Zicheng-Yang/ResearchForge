"""Regression tests added after the first QA snapshot (see DEFECT_RESOLUTION_REPORT.md).

They check the audit against an independent oracle (plain-float arithmetic on the raw CSV, no Pint, no ResearchForge code),
that fixing one error leaves the others visible, that PASS appears only when every error is fixed, and that missing
information never produces PASS.
"""
import itertools
import math
from pathlib import Path

import pytest

from researchforge import fixes, safe_expr
from researchforge.auditor import audit
from researchforge.demo_builder import DEMO_ROOT, GUIDED_FIXES
from researchforge.loader import load_project, resolve_dataset_path
from researchforge.models import BoundaryCondition, Project, Status

from conftest import hits, non_pass

CLEAN_DIR = DEMO_ROOT / "DEMO_CLEAN"


# ---- independent oracle ------------------------------------------------------------------------------------

def read_run(name):
    """(F in N, delta in mm) read straight from the CSV text, without ResearchForge code."""
    rows = []
    header_seen = False
    for line in (CLEAN_DIR / name).read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        if not header_seen:
            header_seen = True
            continue
        f, d = line.split(",")
        rows.append((float(f), float(d)))
    return rows


def oracle_nrmse(E_GPa, L_m, b_mm=20.0, h_mm=3.0, run="load_deflection_run1.csv"):
    E, b, h = E_GPa * 1e9, b_mm * 1e-3, h_mm * 1e-3
    I = b * h**3 / 12.0
    rows = read_run(run)
    pred = [F * L_m**3 / (3.0 * E * I) * 1000.0 for F, _ in rows]
    obs = [d for _, d in rows]
    rmse = math.sqrt(sum((p - o) ** 2 for p, o in zip(pred, obs)) / len(obs))
    return rmse / (sum(abs(o) for o in obs) / len(obs))


def oracle_slope_vs_theory(E_GPa, L_m, b_mm=20.0, h_mm=3.0):
    rows = read_run("load_deflection_run1.csv")
    xs = [d / 1000.0 for _, d in rows]  # m
    ys = [F for F, _ in rows]  # N
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)  # N/m
    k = 3.0 * E_GPa * 1e9 * (b_mm * 1e-3 * (h_mm * 1e-3) ** 3 / 12.0) / L_m**3
    return slope, k


def test_oracle_agrees_with_audit_for_the_clean_inputs(clean):
    res = audit(clean)
    assert res.verification_for("CL_1").metrics["nrmse"] == pytest.approx(oracle_nrmse(200.0, 0.30), rel=1e-9)
    slope, k = oracle_slope_vs_theory(200.0, 0.30)
    m = res.verification_for("CL_2").metrics
    assert m["fitted_value_in_expected_unit"] == pytest.approx(slope, rel=1e-9)
    assert m["expected_value"] == pytest.approx(k, rel=1e-9)
    assert k == pytest.approx(1000.0, rel=1e-12)  # hand calculation: 3 * 200e9 * 4.5e-11 / 0.027


@pytest.mark.parametrize("E_GPa", [50.0, 100.0, 190.0, 200.0, 205.0, 250.0, 400.0])
def test_changing_modulus_updates_numbers_and_status_like_the_oracle(clean, E_GPa):
    proj = fixes.set_parameter(clean, "P_E", value=E_GPa)
    res = audit(proj)
    vr = res.verification_for("CL_1")
    expected = oracle_nrmse(E_GPa, 0.30)
    assert vr.metrics["nrmse"] == pytest.approx(expected, rel=1e-9)
    assert (vr.status == Status.PASS) == (expected <= 0.05)


@pytest.mark.parametrize("L_m", [0.20, 0.25, 0.29, 0.30, 0.31, 0.35])
def test_changing_length_updates_numbers_and_status_like_the_oracle(clean, L_m):
    proj = fixes.set_parameter(clean, "P_L", value=L_m)
    res = audit(proj)
    expected = oracle_nrmse(200.0, L_m)
    assert res.verification_for("CL_1").metrics["nrmse"] == pytest.approx(expected, rel=1e-9)
    # a length that disagrees with the data log is reported no matter how the numbers come out
    assert bool(hits(res, "RF-PAR-001", Status.FAIL, "P_L")) == (abs(L_m - 0.30) > 1e-9)
    slope, k = oracle_slope_vs_theory(200.0, L_m)
    assert res.verification_for("CL_2").metrics["expected_value"] == pytest.approx(k, rel=1e-9)


def test_status_of_a_claim_flips_exactly_at_the_tolerance(clean):
    """Find the modulus at which the oracle NRMSE crosses 5 % and check both sides."""
    lo, hi = 150.0, 200.0  # at 150 GPa the prediction is too large, at 200 it fits
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if oracle_nrmse(mid, 0.30) > 0.05 else (lo, mid)
    just_fail, just_pass = lo - 0.01, hi + 0.01
    assert audit(fixes.set_parameter(clean, "P_E", value=just_fail)).verification_for("CL_1").status == Status.FAIL
    assert audit(fixes.set_parameter(clean, "P_E", value=just_pass)).verification_for("CL_1").status == Status.PASS


# ---- one fix leaves the others visible, PASS only after all are fixed --------------------------------------------

NEVER_CLEARED = [("RF-DAT-002", "DS_BADVAL"), ("RF-FIL-001", "DS_GONE"), ("RF-EVD-003", "EV_DOC"), ("RF-CLM-001", "CL_5")]


def open_issue(res, check, obj):
    return any(f.status != Status.PASS for f in hits(res, check, obj=obj))


def test_each_guided_fix_clears_only_its_own_defect(conflict):
    proj = conflict
    steps = list(GUIDED_FIXES)
    # step index in GUIDED_FIXES (0-based): 0 P_E unit, 1 P_L, 2 P_FMAX, 3 DS_LOAD BC, 4 rename, 5 cite, 6 evidence CL_4, 7 re-pin, 8 figure
    clears = {1: [("RF-PAR-001", "P_L")], 2: [("RF-UNT-002", "P_FMAX")], 3: [("RF-BCX-001", "DS_LOAD")],
              4: [("RF-ID-001", "EV_DS1")], 5: [("RF-EVD-004", "CL_3")], 6: [("RF-EVD-001", "CL_4")],
              7: [("RF-HSH-001", "DS_STALE")], 8: [("RF-FIG-001", "FIG_2")]}
    all_targets = [t for v in clears.values() for t in v]
    cleared = []
    for i, (_, fn) in enumerate(steps):
        proj = fn(proj)
        res = audit(proj)
        cleared += clears.get(i, [])
        for check, obj in all_targets:
            expected_open = (check, obj) not in cleared
            assert open_issue(res, check, obj) == expected_open, f"step {i}: {check} {obj} open={not expected_open}"
        for check, obj in NEVER_CLEARED:
            assert open_issue(res, check, obj), f"step {i}: {check} {obj} must stay open"


def inject_all(project):
    project.boundary_conditions.append(BoundaryCondition("BC_X", "pinned", "simply-supported"))
    return project


DEFECTS = {
    "E_unit": (lambda p: setattr(p.get("parameters", "P_E"), "unit", "MPa"), lambda p: setattr(p.get("parameters", "P_E"), "unit", "GPa")),
    "L_value": (lambda p: setattr(p.get("parameters", "P_L"), "value", 0.25), lambda p: setattr(p.get("parameters", "P_L"), "value", 0.30)),
    "bc": (lambda p: setattr(p.dataset("DS_LOAD"), "bc_id", "BC_X"), lambda p: setattr(p.dataset("DS_LOAD"), "bc_id", "BC_FIXED")),
    "evidence": (lambda p: setattr(p.get("claims", "CL_1"), "evidence_ids", []),
                 lambda p: setattr(p.get("claims", "CL_1"), "evidence_ids", ["EV_DS1", "EV_EQ_DEFL", "EV_FIG1"])),
}


def indicators(res, remaining):
    """Assert that exactly the remaining defects are visible."""
    assert bool(hits(res, "RF-PAR-001", Status.FAIL, "P_L")) == ("L_value" in remaining)
    assert bool(hits(res, "RF-BCX-001", Status.FAIL, "DS_LOAD")) == ("bc" in remaining)
    assert bool(hits(res, "RF-EVD-001", Status.FAIL, "CL_1")) == ("evidence" in remaining)
    assert bool(hits(res, "RF-NUM-001", Status.FAIL, "CL_1")) == bool({"E_unit", "L_value"} & remaining)


@pytest.mark.parametrize("order", list(itertools.permutations(DEFECTS)))
def test_defects_disappear_one_by_one_and_pass_returns_only_at_the_end(clean_copy, order):
    proj = inject_all(clean_copy)
    reference = audit(proj)  # BC_X is defined but unused, nothing else changed
    assert non_pass(reference) == []
    for name in DEFECTS:
        DEFECTS[name][0](proj)
    remaining = set(DEFECTS)
    res = audit(proj)
    indicators(res, remaining)
    assert res.overall == Status.FAIL
    for name in order:
        DEFECTS[name][1](proj)
        remaining.discard(name)
        res = audit(proj)
        indicators(res, remaining)
        if remaining:
            assert res.overall == Status.FAIL, f"still failing: {remaining}"
        else:
            assert res.overall == Status.PASS and non_pass(res) == []
            assert res.fingerprint == reference.fingerprint


# ---- missing information is never PASS ----------------------------------------------------------------------------

MISSING = {
    "claim evidence removed": lambda p: setattr(p.get("claims", "CL_1"), "evidence_ids", []),
    "claim verification removed": lambda p: setattr(p.get("claims", "CL_3"), "verification", None),
    "dataset hash not pinned": lambda p: setattr(p.dataset("DS_LOAD"), "sha256", ""),
    "dataset boundary condition not given": lambda p: setattr(p.dataset("DS_LOAD"), "bc_id", ""),
    "equation assumptions removed": lambda p: setattr(p.equation("EQ_DEFL"), "assumptions", []),
    "dataset declares no parameters": lambda p: setattr(p.dataset("DS_LOAD"), "declared_parameters", []),
    "figure source removed": lambda p: setattr(p.get("figures", "FIG_1"), "dataset_id", ""),
    "fit has no theoretical reference": lambda p: setattr(p.get("claims", "CL_2").verification, "expected_equation_id", ""),
    "parameter removed": lambda p: setattr(p, "parameters", [q for q in p.parameters if q.id != "P_B"]),
    "evidence record removed": lambda p: setattr(p, "evidence", [e for e in p.evidence if e.id != "EV_DS1"]),
    "all claims removed": lambda p: setattr(p, "claims", []),
    "boundary condition type blank": lambda p: setattr(p.bc("BC_FIXED"), "bc_type", ""),
}


@pytest.mark.parametrize("what", list(MISSING))
def test_missing_information_is_never_reported_as_pass(clean_copy, what):
    assert audit(clean_copy).overall == Status.PASS
    MISSING[what](clean_copy)
    res = audit(clean_copy)
    assert res.overall != Status.PASS, f"{what!r} was silently accepted"
    assert non_pass(res), what


def test_missing_data_file_is_never_pass(clean_copy):
    resolve_dataset_path(clean_copy, clean_copy.dataset("DS_REPEAT")).unlink()
    assert audit(clean_copy).overall == Status.FAIL


def test_empty_project_is_not_a_pass():
    res = audit(Project("EMPTY"))
    assert res.overall == Status.NOT_VERIFIED
    assert hits(res, "RF-CLM-002", Status.NOT_VERIFIED)


def test_claim_status_never_exceeds_its_worst_dependency(conflict):
    from researchforge.graph import build_graph
    res = audit(conflict)
    g = build_graph(conflict, res)
    import networkx as nx
    for cl in conflict.claims:
        deps = [g.nodes[n]["own_status"].severity for n in nx.descendants(g, cl.id)]
        assert g.nodes[cl.id]["status"].severity >= max(deps + [0])


# ---- the two defects found by the first QA snapshot ---------------------------------------------------------------------

def test_free_symbols_returns_names_in_order_of_first_appearance():
    """Contract (documented in safe_expr.free_symbols): source order of first appearance, each name once."""
    assert safe_expr.free_symbols("F*L**3/(3*E*I)") == ["F", "L", "E", "I"]
    assert safe_expr.free_symbols("b + a + b*c + a") == ["b", "a", "c"]
    assert safe_expr.free_symbols("sqrt(x) + y*pi") == ["x", "y"]


def test_markdown_preview_shortens_hashes_but_download_keeps_them(clean):
    from researchforge.report import build_report, to_markdown
    rep = build_report(clean, audit(clean))
    full_hash = rep["inputs"]["files"][0]["actual_sha256"]
    assert full_hash in to_markdown(rep)
    assert full_hash not in to_markdown(rep, preview=True)
    assert full_hash[:16] + "..." in to_markdown(rep, preview=True)


def test_every_finding_code_has_a_readable_category(conflict):
    from researchforge.labels import CATEGORY_BY_CODE, category
    res = audit(conflict)
    for f in res.findings:
        if f.status != Status.PASS:
            assert f.code in CATEGORY_BY_CODE, f"no category for {f.code}"
            assert category(f.code)
    assert category("SOME_NEW_CODE") == "Some new code"


def test_plot_hover_carries_row_and_source():
    from researchforge import plots
    series = {"x": [3.0, 1.0, 2.0], "y_obs": [3.0, 1.0, 2.0], "y_pred": [3.0, 1.0, 2.0], "residual": [0, 0, 0],
              "x_label": "x", "y_label": "y", "x_unit": "N", "y_unit": "mm"}
    fig = plots.data_vs_model(series, "t", "Theory", "run1.csv, hash MATCH")
    assert "run1.csv" in fig.data[0].hovertemplate and "data row" in fig.data[0].hovertemplate
    assert list(fig.data[0].customdata) == [2, 3, 1]  # original row numbers after sorting by x


def test_verification_status_and_claim_status_are_different_levels(clean_copy):
    """VR status reports the numbers only. The claim also depends on boundary conditions, evidence and data identity."""
    clean_copy.boundary_conditions.append(BoundaryCondition("BC_X", "pinned", "simply-supported"))
    clean_copy.dataset("DS_LOAD").bc_id = "BC_X"
    from researchforge.graph import build_graph
    res = audit(clean_copy)
    vr = res.verification_for("CL_1")
    assert vr.status == Status.PASS and vr.metrics["nrmse"] == pytest.approx(oracle_nrmse(200.0, 0.30), rel=1e-9)
    assert build_graph(clean_copy, res).nodes["CL_1"]["status"] == Status.FAIL
