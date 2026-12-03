"""Regression tests for release candidate R2: the four MAJOR defects of the independent QA of RELEASE_CANDIDATE_R1
(QA_GEMINI_R3) and the input hardening that came with them.

M1  The status of the numerical check, of the claim and of the whole audit are three different things. They are shown
    and exported next to each other, each one labelled; a numerical PASS is never shown as the status of a claim.
M2  A declared or tabulated parameter that is NaN, infinite, missing or not a number is never reported as consistent.
M3  A missing value no longer hides an out-of-range value in the same file. Invalid cells and range findings name the
    data row, the column and the kind of problem. Invalid values never enter a calculation; normal data are unchanged.
M4  A malformed equation is rejected by the safe evaluator and reported as FAIL. It never raises an uncaught exception.
Also: an unexpected error inside one group of checks is reported as FAIL while the other groups still run, and a JSON
null in the manifest counts as "not given".
"""
import ast
import json
import shutil
import warnings
from pathlib import Path

import numpy as np
import pint
import pytest
from hypothesis import HealthCheck, given, settings, strategies as st
from streamlit.testing.v1 import AppTest

from researchforge import fixes, plots, safe_expr
from researchforge.auditor import audit
from researchforge.demo_builder import DEMO_ROOT
from researchforge.graph import build_graph
from researchforge.loader import ProjectLoadError, load_project, read_csv_table, resolve_dataset_path, save_project
from researchforge.models import Status, finite_number
from researchforge.report import build_report, to_html, to_json, to_markdown
from researchforge.ui.pages import claim_status_rows
from researchforge.ui.state import Context
from researchforge.units import quantity

from conftest import hits, non_pass

ROOT = Path(__file__).resolve().parent.parent
APP = str(ROOT / "app.py")
CLEAN_DIR = DEMO_ROOT / "DEMO_CLEAN"
CLEAN_FINGERPRINT = "c52cb6c905f7531a"  # DEMO_CLEAN as audited in RELEASE_CANDIDATE_R1: findings and metrics must not change
FAST = settings(max_examples=80, deadline=None, suppress_health_check=[HealthCheck.too_slow])


def rewrite_row(project, row: int, load=None, deflection=None):
    """Change one data row (counted from 1) of the load-deflection file of DS_LOAD in a writable project copy."""
    path = resolve_dataset_path(project, project.dataset("DS_LOAD"))
    lines = path.read_text(encoding="utf-8").splitlines()
    first = next(i for i, line in enumerate(lines) if line.startswith("load_N")) + 1
    old_load, old_deflection = lines[first + row - 1].split(",")
    lines[first + row - 1] = f"{old_load if load is None else load},{old_deflection if deflection is None else deflection}"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    project.dataset("DS_LOAD").sha256 = ""  # the file was edited on purpose: the hash question is not what these tests are about


def scenario_b(conflict):
    """QA scenario B: the two corrections that make the numbers agree; the boundary-condition conflict stays open."""
    return fixes.set_parameter(fixes.set_parameter(conflict, "P_E", unit="GPa"), "P_L", value=0.30)


def press(at: AppTest, label_start: str) -> AppTest:
    matches = [b for b in at.button if b.label.startswith(label_start)]
    assert matches, f"button starting with {label_start!r} not found"
    return matches[0].click().run()


def open_page(at: AppTest, page: str) -> AppTest:
    at.session_state["page"] = page
    return at.run()


def badge_line(at: AppTest) -> str:
    lines = [m.value for m in at.markdown if m.value.startswith("Numerical check")]
    assert len(lines) == 1, f"expected one line with the three labelled statuses, got {lines}"
    return lines[0]


def consistent(res, param_id):
    return hits(res, "RF-PAR-001", Status.PASS, param_id, "PARAMETER_CONSISTENT")


def consistent_with(res, param_id, dataset_id):
    """The parameter is reported as consistent with what `dataset_id` declares."""
    return [f for f in consistent(res, param_id) if dataset_id in f.related_ids]


# ---- M1: three labelled statuses in the app and in the report ----------------------------------------------

def test_m1_numerical_pass_is_not_shown_as_the_status_of_a_failing_claim():
    at = press(AppTest.from_file(APP, default_timeout=90).run(), "Start guided demo")
    for _ in range(2):  # the two corrections a judge makes by hand in the QA: unit of P_E, value of P_L
        at = press(at, "Apply next correction")
    at = open_page(at, "Numerical Verification")
    assert not at.exception
    line = badge_line(at)
    assert "Numerical check <span class='rf-badge rf-PASS'>PASS</span>" in line
    assert "Status of claim CL_1 <span class='rf-badge rf-FAIL'>FAIL</span>" in line
    assert "Overall audit status <span class='rf-badge rf-FAIL'>FAIL</span>" in line
    statement = [m.value for m in at.markdown if m.value.startswith("**Claim CL_1**")]
    assert len(statement) == 1 and "badge" not in statement[0]  # the claim itself carries no badge any more
    assert not [m for m in at.markdown if m.value.startswith("<span class='rf-badge")]  # no badge without a label
    notes = [e.value for e in at.error if "claim CL_1 is FAIL" in e.value]
    assert len(notes) == 1 and "numerical check is PASS" in notes[0] and "Consistency Audit" in notes[0]
    options = [s for s in at.selectbox if s.label == "Verification"][0].options
    assert any(o.startswith("VR_CL_1") and "numerical check PASS" in o and "claim FAIL" in o for o in options)


def test_m1_consistent_project_shows_pass_for_all_three_and_no_warning():
    at = open_page(press(AppTest.from_file(APP, default_timeout=90).run(), "Load DEMO_CLEAN"), "Numerical Verification")
    assert not at.exception
    line = badge_line(at)
    assert line.count("rf-PASS'>PASS") == 3 and "FAIL" not in line and "WARNING" not in line
    assert not [x.value for group in (at.error, at.warning) for x in group if "numerical check is" in x.value]


def external_document_only(p):
    ev = p.get("evidence", "EV_DS1")
    ev.kind, ev.ref_id = "document", ""
    p.get("claims", "CL_1").evidence_ids = ["EV_DS1"]


@pytest.mark.parametrize("damage,expected", [
    (lambda p: setattr(p.get("claims", "CL_1"), "evidence_ids", []), Status.FAIL),  # C1: evidence removed
    (external_document_only, Status.NOT_VERIFIED),  # C2: only an external document is cited
    (lambda p: setattr(p.dataset("DS_LOAD"), "sha256", ""), Status.WARNING),  # C3: data file not pinned
])
def test_m1_a_numerical_pass_with_a_weaker_claim_is_said_in_words(damage, expected):
    at = press(AppTest.from_file(APP, default_timeout=90).run(), "Load DEMO_CLEAN")
    damage(at.session_state["project"])
    at = open_page(at, "Numerical Verification")
    assert not at.exception
    line = badge_line(at)
    assert "Numerical check <span class='rf-badge rf-PASS'>PASS</span>" in line
    assert f"Status of claim CL_1 <span class='rf-badge rf-{expected.value}'>{expected.value}</span>" in line
    shown = [x.value for group in (at.error, at.warning) for x in group]
    notes = [text for text in shown if f"but claim CL_1 is {expected.value}" in text and "numerical check is PASS" in text]
    assert len(notes) == 1


def test_m1_claims_table_has_separate_columns_for_claim_and_numerical_check(clean, conflict):
    def table(project):
        res = audit(project)
        return claim_status_rows(Context(project, res, build_graph(project, res))).set_index("Claim")

    rows = table(clean)
    assert list(rows.columns) == ["Claim status", "Evidence", "Verification", "Numerical check", "Statement"]
    assert rows.loc["CL_1", "Claim status"] == "PASS" and rows.loc["CL_1", "Numerical check"] == "PASS"
    rows = table(scenario_b(conflict))
    assert rows.loc["CL_1", "Claim status"] == "FAIL" and rows.loc["CL_1", "Numerical check"] == "PASS"
    assert rows.loc["CL_1", "Verification"] == "model_vs_data"


def test_m1_report_names_both_statuses_and_explains_the_difference(conflict):
    proj = scenario_b(conflict)
    rep = build_report(proj, audit(proj))
    md = to_markdown(rep)
    heading = next(line for line in md.splitlines() if line.startswith("### VR_CL_1"))
    assert heading == "### VR_CL_1 (model_vs_data), claim CL_1: numerical check PASS, claim status FAIL"
    assert "The numerical check passed, but the claim is FAIL" in md
    assert "numerical check only" in md and "| Claim | Claim status | Evidence | Text |" in md
    computation = next(c for c in json.loads(to_json(rep))["computations"] if c["id"] == "VR_CL_1")
    assert computation["status"] == "PASS" and computation["claim_status"] == "FAIL"
    html = to_html(rep)
    assert "numerical check PASS, claim status FAIL" in html and "<script" not in html.lower()


def test_m1_report_of_a_consistent_project_has_no_warning_line(clean):
    md = to_markdown(build_report(clean, audit(clean)))
    assert "### VR_CL_1 (model_vs_data), claim CL_1: numerical check PASS, claim status PASS" in md
    assert "but the claim is" not in md


def test_m1_graph_hover_calls_the_verification_status_a_numerical_check(conflict):
    fig = plots.status_graph(build_graph(conflict, audit(conflict)))
    texts = [t.hovertext for t in fig.data if t.hovertext is not None]  # one tuple of strings per status trace
    hover = " ".join(text for trace in texts for text in trace)
    assert "<b>VR_CL_1</b> (Verification Result)<br>Numerical check:" in hover
    assert "<b>CL_1</b> (Claim)<br>Status:" in hover


# ---- M2: a parameter that is not a finite number is never "consistent" --------------------------------------

@pytest.mark.parametrize("value", [float("nan"), "NaN", "nan", float("inf"), "-inf", "Infinity"])
def test_m2_declared_value_that_is_not_finite_fails_instead_of_passing(clean_copy, value):
    clean_copy.dataset("DS_LOAD").declared_parameters[0]["value"] = value
    res = audit(clean_copy)
    found = hits(res, "RF-PAR-001", Status.FAIL, "P_L", "DECLARED_PARAMETER_INVALID")
    assert len(found) == 1 and "not a finite number (non-finite)" in found[0].message and "DS_LOAD" in found[0].message
    assert res.overall == Status.FAIL and not consistent_with(res, "P_L", "DS_LOAD")  # in R1 this was overall PASS
    assert consistent_with(res, "P_L", "DS_REPEAT")  # the other data log is still checked and still agrees


@pytest.mark.parametrize("value", ["abc", "n/a", [300.0], {"value": 300}, True])
def test_m2_declared_value_that_is_not_a_number_fails(clean_copy, value):
    clean_copy.dataset("DS_LOAD").declared_parameters[0]["value"] = value
    res = audit(clean_copy)
    found = hits(res, "RF-PAR-001", Status.FAIL, "P_L", "DECLARED_PARAMETER_INVALID")
    assert len(found) == 1 and "not a finite number (non-numeric)" in found[0].message
    assert res.overall == Status.FAIL and not consistent_with(res, "P_L", "DS_LOAD")


@pytest.mark.parametrize("declaration", [{"symbol": "L", "unit": "mm"}, {"symbol": "L", "value": None, "unit": "mm"},
                                          {"symbol": "L", "value": "", "unit": "mm"}, {"symbol": "L", "value": "   ", "unit": "mm"}])
def test_m2_declared_value_that_is_missing_is_not_verified(clean_copy, declaration):
    clean_copy.dataset("DS_LOAD").declared_parameters[0] = declaration
    res = audit(clean_copy)
    found = hits(res, "RF-PAR-001", Status.NOT_VERIFIED, "P_L", "DECLARED_PARAMETER_MISSING")
    assert len(found) == 1 and "no value" in found[0].message
    assert res.overall == Status.NOT_VERIFIED and not consistent_with(res, "P_L", "DS_LOAD")


def test_m2_nan_written_in_a_loaded_manifest_is_detected(tmp_path):
    """Python writes NaN into JSON as a bare word and json.loads accepts it, so it arrives as a float NaN."""
    shutil.copytree(CLEAN_DIR, tmp_path, dirs_exist_ok=True)
    text = (tmp_path / "project.json").read_text(encoding="utf-8").replace('"value": 300.0', '"value": NaN', 1)
    assert "NaN" in text
    (tmp_path / "project.json").write_text(text, encoding="utf-8")
    res = audit(load_project(tmp_path))
    assert hits(res, "RF-PAR-001", Status.FAIL, "P_L", "DECLARED_PARAMETER_INVALID") and res.overall == Status.FAIL


@pytest.mark.parametrize("value,unit", [(300, "mm"), (300.0, "mm"), ("300", "mm"), (0.3, "m")])
def test_m2_finite_declared_values_are_compared_as_before(clean_copy, value, unit):
    clean_copy.dataset("DS_LOAD").declared_parameters[0].update(value=value, unit=unit)
    res = audit(clean_copy)
    assert res.overall == Status.PASS and len(consistent(res, "P_L")) == 2


def test_m2_a_numeric_string_that_disagrees_is_a_mismatch_and_not_a_crash(clean_copy):
    clean_copy.dataset("DS_LOAD").declared_parameters[0]["value"] = "350"
    found = hits(audit(clean_copy), "RF-PAR-001", Status.FAIL, "P_L", "PARAMETER_MISMATCH")
    assert found and "350 mm (= 0.35 m)" in found[0].message and "Relative difference 0.143" in found[0].message


@pytest.mark.parametrize("value,reason", [(float("nan"), "non-finite"), (float("-inf"), "non-finite"), ("abc", "non-numeric"),
                                           (None, "missing"), ([], "non-numeric"), (True, "non-numeric")])
def test_m2_parameter_in_the_table_that_is_not_a_finite_number_never_passes_the_cross_check(clean_copy, value, reason):
    clean_copy.get("parameters", "P_L").value = value
    res = audit(clean_copy)
    own = hits(res, "RF-DAT-002", Status.FAIL, "P_L", "INVALID_PARAMETER_VALUE")
    assert own and f"has a {reason} value" in own[0].message
    cross = hits(res, "RF-PAR-001", Status.FAIL, "P_L", "INVALID_PARAMETER_VALUE")
    assert len(cross) == 2 and all(f"has a {reason} value" in f.message for f in cross)  # one per dataset that declares L
    assert not consistent_with(res, "P_L", "DS_LOAD") and res.overall == Status.FAIL
    assert not hits(res, "RF-UNT-002", Status.PASS, "P_L", "PARAMETER_OK")
    assert all(v.status == Status.FAIL for v in res.verifications)  # no claim benefits from the invalid value
    assert res.verification_for("CL_1").metrics == {}  # and it never enters the theory-versus-data calculation


def test_m2_verification_with_a_value_that_is_not_a_number_is_blocked_with_a_clear_message(clean_copy):
    clean_copy.get("parameters", "P_L").value = "abc"
    vr = audit(clean_copy).verification_for("CL_1")
    assert vr.status == Status.FAIL and vr.metrics == {}
    assert vr.message == "Verification blocked: parameter P_L has a non-numeric value ('abc')"


def test_m2_a_corrected_parameter_is_logged_as_before(clean):
    proj = fixes.set_parameter(clean, "P_L", value=0.31)
    assert proj.change_log == ["Parameter P_L: 0.3 m -> 0.31 m"]


def test_m2_finite_number_reads_manifest_values():
    assert finite_number(300) == (300.0, "") and finite_number("300") == (300.0, "") and finite_number(-0.5) == (-0.5, "")
    assert finite_number(None) == (None, "missing") and finite_number("") == (None, "missing") and finite_number(" ") == (None, "missing")
    assert finite_number("abc")[1] == "non-numeric" and finite_number([1])[1] == "non-numeric" and finite_number(True)[1] == "non-numeric"
    assert finite_number(float("nan"))[1] == "non-finite" and finite_number("inf")[1] == "non-finite" and finite_number("1e400")[1] == "non-finite"


def test_m2_the_parameter_editor_opens_for_a_value_that_is_not_a_number():
    at = press(AppTest.from_file(APP, default_timeout=90).run(), "Load DEMO_CLEAN")
    at.session_state["project"].get("parameters", "P_L").value = "abc"
    at = open_page(at, "Numerical Verification")
    assert not at.exception  # the Edit inputs tab renders; the value is an empty cell to be filled in


# ---- M3: a missing value does not hide an out-of-range value -------------------------------------------------

def test_m3_invalid_cells_say_what_is_wrong_with_them():
    table = read_csv_table(b"x,y\n1,2\n3,n/a\n5,\n7,nan\n9,inf\n11,-Infinity\n13,1e400\n")
    assert [(c["row"], c["column"], c["reason"]) for c in table.invalid_cells] == [
        (2, "y", "non-numeric"), (3, "y", "missing"), (4, "y", "non-finite"), (5, "y", "non-finite"), (6, "y", "non-finite"), (7, "y", "non-finite")]


def test_m3_blank_cell_and_impossible_load_in_one_file_are_both_reported(clean_copy):
    rewrite_row(clean_copy, 6, deflection="")  # Quick Test 9, row 6: no deflection recorded
    rewrite_row(clean_copy, 9, load="-100000")  # Quick Test 9, row 9: a load of -100 000 N
    res = audit(clean_copy)
    cells = hits(res, "RF-DAT-002", Status.FAIL, "DS_LOAD", "INVALID_VALUES")
    assert len(cells) == 1
    assert "1 invalid cell(s) (missing 1): row 6, column 'tip_deflection_mm' = '' (missing)." == cells[0].message.replace("Dataset DS_LOAD has ", "")
    outside = hits(res, "RF-NUM-003", Status.WARNING, "CL_1", "OUTSIDE_VALIDITY_RANGE")
    assert len(outside) == 1
    assert outside[0].message == ("1 of 11 value(s) of 'F' (column 'load_N' of dataset DS_LOAD) lie outside the validity range "
                                  "[0.0, 30.0] N of equation EQ_DEFL. Data row(s) 9.")
    assert outside[0].details == {"symbol": "F", "min": 0.0, "max": 30.0, "outside": 1, "total": 11, "column": "load_N", "dataset": "DS_LOAD", "rows": [9]}
    vr = res.verification_for("CL_1")
    assert vr.status == Status.FAIL and vr.metrics == {} and hits(res, "RF-NUM-002", Status.FAIL, "CL_1")  # nothing was computed
    assert build_graph(clean_copy, res).nodes["CL_1"]["status"] == Status.FAIL and res.overall == Status.FAIL


def test_m3_out_of_range_values_in_the_same_column_as_the_missing_value(clean_copy):
    rewrite_row(clean_copy, 3, deflection="")
    rewrite_row(clean_copy, 9, load="-100000")
    rewrite_row(clean_copy, 10, load="400")
    outside = hits(audit(clean_copy), "RF-NUM-003", Status.WARNING, "CL_1", "OUTSIDE_VALIDITY_RANGE")
    assert outside[0].details["rows"] == [9, 10] and "Data row(s) 9, 10." in outside[0].message


def test_m3_bad_cell_in_the_input_column_does_not_hide_an_out_of_range_value_next_to_it(clean_copy):
    rewrite_row(clean_copy, 3, load="not a load")
    rewrite_row(clean_copy, 9, load="-100000")
    res = audit(clean_copy)
    assert hits(res, "RF-DAT-002", Status.FAIL, "DS_LOAD")
    outside = hits(res, "RF-NUM-003", Status.WARNING, "CL_1", "OUTSIDE_VALIDITY_RANGE")
    assert outside and outside[0].details["rows"] == [9]  # the finite values are still compared with the range


def test_m3_range_finding_names_rows_and_column_when_the_verification_runs(clean_copy):
    rewrite_row(clean_copy, 9, load="-100000")
    rewrite_row(clean_copy, 11, load="45")
    outside = hits(audit(clean_copy), "RF-NUM-003", Status.WARNING, "CL_1", "OUTSIDE_VALIDITY_RANGE")[0]
    assert "2 of 11 value(s) of 'F' (column 'load_N' of dataset DS_LOAD)" in outside.message
    assert "Data row(s) 9, 11." in outside.message and outside.details["rows"] == [9, 11] and outside.details["outside"] == 2


def test_m3_every_out_of_range_row_is_listed(clean_copy):
    for row in range(4, 12):
        rewrite_row(clean_copy, row, load="99")
    outside = hits(audit(clean_copy), "RF-NUM-003", Status.WARNING, "CL_1", "OUTSIDE_VALIDITY_RANGE")[0]
    assert outside.details["rows"] == list(range(4, 12)) and "Data row(s) 4, 5, 6, 7, 8, 9, 10, 11." in outside.message


def test_m3_conflict_demo_keeps_its_counts_and_now_names_rows_columns_and_reasons(conflict):
    res = audit(conflict)
    assert res.counts == {"PASS": 37, "WARNING": 3, "FAIL": 19, "NOT_VERIFIED": 2} and res.overall == Status.FAIL
    outside = hits(res, "RF-NUM-003", Status.WARNING, "CL_3", "OUTSIDE_VALIDITY_RANGE")[0]  # run 3 goes up to 40 N
    assert outside.details["rows"] == [9, 10, 11] and outside.details["column"] == "load_N" and outside.details["dataset"] == "DS_STALE"
    cells = hits(res, "RF-DAT-002", Status.FAIL, "DS_BADVAL", "INVALID_VALUES")[0]
    assert "'n/a' (non-numeric)" in cells.message and "= '' (missing)" in cells.message and "'nan' (non-finite)" in cells.message
    assert cells.details["counts"] == {"missing": 1, "non-finite": 1, "non-numeric": 1}


def test_m3_range_of_a_parameter_is_still_reported_when_the_data_block_the_verification(clean_copy):
    clean_copy.equation("EQ_DEFL").validity.append({"symbol": "L", "min": 0.2, "max": 0.25, "unit": "m"})
    rewrite_row(clean_copy, 6, deflection="")
    outside = hits(audit(clean_copy), "RF-NUM-003", Status.WARNING, "CL_1", "OUTSIDE_VALIDITY_RANGE")
    assert len(outside) == 1 and outside[0].details["symbol"] == "L" and outside[0].details["rows"] == [1]
    assert outside[0].message == "1 of 1 value(s) of 'L' lie outside the validity range [0.2, 0.25] m of equation EQ_DEFL."


def test_m3_a_malformed_validity_rule_is_reported_not_crashed(clean_copy):
    clean_copy.equation("EQ_DEFL").validity = ["F", {"symbol": "F", "min": "abc", "max": 30, "unit": "N"},
                                               {"symbol": "F", "min": None, "max": None, "unit": "N"}]
    res = audit(clean_copy)
    assert len(hits(res, "RF-EQN-001", Status.FAIL, "EQ_DEFL", "VALIDITY_RULE_INVALID")) == 2 and res.overall == Status.FAIL
    assert not hits(res, "RF-INT-001")


def test_m3_normal_data_give_the_same_audit_as_release_candidate_r1(clean):
    res = audit(clean)
    assert res.fingerprint.startswith(CLEAN_FINGERPRINT) and non_pass(res) == []
    assert res.verification_for("CL_1").metrics["nrmse"] == pytest.approx(0.008775467821150166, rel=1e-12)


# ---- M4: a malformed equation never stops the audit --------------------------------------------------------

BIG = "1" + "0" * 308  # 10**308 as an integer literal: it still fits a float
REJECTED_WHEN_PARSED = [  # wrong before anything is computed: the validator alone refuses them
    "sin()", "sqrt(F, L)", "abs()", "log(1, 2, 3)", "exp(, 1)", "9" * 400, "1" + "0" * 400, "F\x00", "__import__('os')",
    "F + ", "", "   ", "F" * 501, "F+(" * 93 + "1" + ")" * 93]
REJECTED_WHEN_EVALUATED = [  # well-formed, but the numbers go wrong: the exponent, the size or the kind of result
    "((F**12)**12)**12", "F**2**2**2**2**2**2**6", "F*(-8)**0.5", "L*(-8)**0.5/(-4)**0.5",
    "F**(" + BIG + "/1e-308)", "F**(" + BIG + "*4/2)", "F**(1e300*1e300-1e300*1e300)"]


@pytest.mark.parametrize("expression", REJECTED_WHEN_PARSED + REJECTED_WHEN_EVALUATED, ids=lambda e: repr(e[:24]))
def test_m4_safe_evaluator_rejects_malformed_expressions_with_its_own_error(expression):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        for env in ({"F": 10.0, "L": 0.3}, {"F": quantity(10.0, "N"), "L": quantity(0.3, "m")}):
            with pytest.raises(safe_expr.UnsafeExpressionError):
                safe_expr.evaluate(expression, env)


@pytest.mark.parametrize("expression", REJECTED_WHEN_PARSED, ids=lambda e: repr(e[:24]))
def test_m4_malformed_syntax_is_already_refused_before_anything_is_evaluated(expression):
    with pytest.raises(safe_expr.UnsafeExpressionError):
        safe_expr.free_symbols(expression)


@pytest.mark.parametrize("expression", [5, None, ["F"], b"F"])
def test_m4_expression_that_is_not_text_is_rejected(expression):
    with pytest.raises(safe_expr.UnsafeExpressionError):
        safe_expr.evaluate(expression, {"F": 1.0})


def rejected(expression):
    with pytest.raises(safe_expr.UnsafeExpressionError) as info:
        safe_expr.evaluate(expression, {"F": 10.0})
    return str(info.value)


def test_m4_rejection_messages_name_the_problem():
    assert "sin() takes exactly one argument, 0 given" == rejected("sin()")
    assert "sqrt() takes exactly one argument, 2 given" == rejected("sqrt(1, 2)")
    assert "integer constant too large" in rejected("9" * 400)
    assert "result too large" in rejected("((10**12)**12)**12")
    assert "no real result" in rejected("(-8)**0.5")
    assert "exponent too large" == rejected("F**(" + BIG + "*4/2)")
    assert "exponent too large" == rejected("F**(" + BIG + "/1e-308)")
    assert "exponent too large" == rejected("F**(1e300*1e300-1e300*1e300)")
    assert "syntax error" in rejected("F\x00")
    assert "must be text" in rejected(None)


@pytest.mark.parametrize("expression", ["sin()", "sqrt(F, L)", "9" * 400 + "*F", "F*(-8)**0.5", "F\x00", 5, None])
def test_m4_malformed_equation_in_a_loaded_project_is_a_failed_equation(clean_copy, expression):
    clean_copy.equation("EQ_DEFL").expression = expression
    save_project(clean_copy, clean_copy.base_dir)  # the manifest on disk is what an upload contains
    res = audit(load_project(clean_copy.base_dir))
    assert hits(res, "RF-EQN-001", Status.FAIL, "EQ_DEFL") and res.overall == Status.FAIL
    for claim_id in ("CL_1", "CL_3"):  # the claims that use the equation are blocked, the others are computed
        vr = res.verification_for(claim_id)
        assert vr.status == Status.FAIL and vr.metrics == {} and hits(res, "RF-NUM-002", Status.FAIL, claim_id)
    assert res.verification_for("CL_2").status == Status.PASS and not hits(res, "RF-INT-001")


def test_m4_equation_whose_numbers_overflow_is_a_blocked_verification_not_a_crash(clean_copy):
    clean_copy.equation("EQ_DEFL").expression = "((F**12)**12)**12"
    res = audit(clean_copy)  # in R1 safe_expr raised OverflowError out of audit() for plain numbers
    assert hits(res, "RF-UNT-002", Status.FAIL, "EQ_DEFL") and res.overall == Status.FAIL  # the dimension is absurd as well
    assert res.verification_for("CL_1").status == Status.FAIL and not hits(res, "RF-INT-001")


BEAM = {"F": 10.0, "L": 0.3, "E": 2e11, "b": 0.02, "h": 0.003}
FUNCTIONS = {"a": 9.0, "b": 4.0, "c": 0.5, "d": 0.2, "e": 0.1, "f": 2.0}


@pytest.mark.parametrize("expression,env,expected", [
    ("F*L**3/(3*E*(b*h**3/12))", BEAM, 10.0 * 0.3**3 / (3 * 2e11 * (0.02 * 0.003**3 / 12))),
    ("sqrt(a)*abs(b)+sin(c)+cos(d)+exp(e)+log(f)+pi", FUNCTIONS, 3.0 * 4.0 + np.sin(0.5) + np.cos(0.2) + np.exp(0.1) + np.log(2.0) + np.pi),
    ("2**-3", {}, 0.125), ("2**0.5", {}, 2**0.5), ("(-8)**3", {}, -512.0), ("(-8.0)**2", {}, 64.0),
    ("2**12", {}, 4096.0), ("2**-12", {}, 2**-12), ("1e300", {}, 1e300), ("3.14159265358979", {}, 3.14159265358979),
    ("+F-(-L)", BEAM, 10.3), ("F/L*2", BEAM, 10.0 / 0.3 * 2), ("F**3/F/F/F", BEAM, 1.0), ("sqrt(F*L)*2", BEAM, 2 * np.sqrt(3.0)),
])
def test_m4_normal_expressions_evaluate_exactly(expression, env, expected):
    assert safe_expr.evaluate(expression, env) == pytest.approx(expected, rel=1e-12)


def test_m4_normal_expressions_with_units_evaluate_exactly():
    env = {"F": quantity(10.0, "N"), "L": quantity(0.3, "m"), "E": quantity(200.0, "GPa"), "b": quantity(20.0, "mm"), "h": quantity(3.0, "mm")}
    assert safe_expr.evaluate("F*L**3/(3*E*(b*h**3/12))", env).to("mm").magnitude == pytest.approx(10.0, rel=1e-12)
    assert safe_expr.evaluate("sqrt(b*h**3/12)", env).to("m**2").magnitude == pytest.approx(np.sqrt(4.5e-11), rel=1e-12)
    assert safe_expr.evaluate("3*E*(b*h**3/12)/L**3", env).to("N/m").magnitude == pytest.approx(1000.0, rel=1e-12)


def test_m4_resource_limits_hold():
    for expression, message in [("a+" * 300 + "a", "too long"), ("1+" * 110 + "1", "too complex"), ("a**13", "exponent too large"),
                                ("a**-13", "exponent too large"), ("a**b", "exponent must be a constant"), ("a**13.0", "exponent too large")]:
        assert message in rejected(expression), expression


@FAST
@given(tokens=st.lists(st.sampled_from(["(", ")", "+", "-", "*", "/", "**", "sqrt", "sin", "cos", "exp", "log", "abs", "pi", "a", "b", ",",
                                       "1", "2", "0", "9" * 250, "1e300", "0.5", "-8", " ", "[", "]", ".", "e", "__import__", "\x00"]),
                      min_size=0, max_size=14))
def test_m4_random_text_never_raises_anything_but_the_whitelist_error(tokens):
    expression = "".join(tokens)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        for env in ({"a": 10.0, "b": 0.3}, {"a": quantity(10.0, "N"), "b": quantity(0.3, "m")}):
            try:
                safe_expr.evaluate(expression, env)
            except (safe_expr.UnsafeExpressionError, ZeroDivisionError, pint.DimensionalityError):
                pass


def test_m4_division_by_zero_and_unit_errors_are_still_reported_as_a_blocked_verification(clean_copy):
    clean_copy.equation("EQ_DEFL").expression = "F*L**3/(3*E*(b*h**3/12))/((L-L)/L)"  # a dimensionless zero: no finite prediction
    res = audit(clean_copy)
    assert hits(res, "RF-NUM-002", Status.FAIL, "CL_1") and res.verification_for("CL_1").metrics == {}
    assert "non-finite" in res.verification_for("CL_1").message
    clean_copy.equation("EQ_DEFL").expression = "F+L"
    assert hits(audit(clean_copy), "RF-UNT-002", Status.FAIL, "EQ_DEFL")


def test_m4_the_package_still_never_calls_eval_exec_or_compile():
    offenders = []
    for path in list((ROOT / "researchforge").rglob("*.py")) + [ROOT / "app.py"]:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {"eval", "exec", "compile"}:
                offenders.append(f"{path.name}:{node.lineno}")
    assert offenders == []


# ---- an unexpected error inside the audit is reported as FAIL, the rest of the audit still runs ------------------

def test_unexpected_error_in_one_group_of_checks_is_a_fail_and_the_others_still_run(clean, monkeypatch):
    from researchforge import auditor

    def broken(project, collector):
        raise RuntimeError("simulated defect")

    monkeypatch.setattr(auditor, "_check_evidence", broken)
    res = auditor.audit(clean)
    found = hits(res, "RF-INT-001", Status.FAIL, "DEMO_CLEAN", "INTERNAL_ERROR")
    assert len(found) == 1 and found[0].message == "The evidence checks could not run: RuntimeError: simulated defect"
    assert res.overall == Status.FAIL and res.counts["FAIL"] == 1
    assert hits(res, "RF-HSH-001", Status.PASS) and hits(res, "RF-EQN-001", Status.PASS)  # the groups before and after it ran
    assert len(res.verifications) == 3 and res.verification_for("CL_1").metrics["nrmse"] < 0.05


def test_a_record_in_a_form_no_check_can_use_is_reported_and_does_not_stop_the_audit(clean_copy):
    clean_copy.get("parameters", "P_L").symbol = ["L"]  # not text
    res = audit(clean_copy)
    assert hits(res, "RF-INT-001", Status.FAIL) and res.overall == Status.FAIL
    assert hits(res, "RF-HSH-001", Status.PASS) and len(res.verifications) == 3
    assert json.loads(to_json(build_report(clean_copy, res)))["summary"]["overall_status"] == "FAIL"


def test_data_file_checks_that_stop_early_leave_the_other_files_unreadable_not_missing(conflict, monkeypatch):
    from researchforge import auditor
    real = auditor.read_csv_table

    def failing(path):
        if path.name == "load_deflection_run1.csv":
            raise RuntimeError("simulated defect")
        return real(path)

    monkeypatch.setattr(auditor, "read_csv_table", failing)
    res = auditor.audit(conflict)
    assert hits(res, "RF-INT-001", Status.FAIL) and res.overall == Status.FAIL
    vr = res.verification_for("CL_1")
    assert vr.status == Status.FAIL and "could not be read" in vr.message  # and not "does not exist"


# ---- a null in the manifest means "not given" ---------------------------------------------------------------

def clean_manifest():
    return json.loads((CLEAN_DIR / "project.json").read_text(encoding="utf-8"))


def load_manifest(tmp_path, data):
    (tmp_path / "project.json").write_text(json.dumps(data), encoding="utf-8")
    for name in ("load_deflection_run1.csv", "load_deflection_run2.csv"):
        shutil.copyfile(CLEAN_DIR / name, tmp_path / name)
    return load_project(tmp_path)


NULLS = {  # field -> (where it is in the manifest, key, overall status once it is null)
    "bc_type": (lambda d: d["boundary_conditions"][0], "bc_type", Status.FAIL),  # and an untyped condition suits no equation
    "sha256": (lambda d: d["datasets"][0], "sha256", Status.WARNING),
    "parameter unit": (lambda d: d["parameters"][1], "unit", Status.FAIL),
    "parameter symbol": (lambda d: d["parameters"][1], "symbol", Status.FAIL),
    "parameter name": (lambda d: d["parameters"][1], "name", Status.PASS),
    "parameter source": (lambda d: d["parameters"][1], "source", Status.PASS),
    "dataset columns": (lambda d: d["datasets"][0], "columns", Status.FAIL),
    "dataset declared parameters": (lambda d: d["datasets"][0], "declared_parameters", Status.WARNING),
    "equation validity": (lambda d: d["equations"][0], "validity", Status.PASS),
    "claim evidence ids": (lambda d: d["claims"][0], "evidence_ids", Status.FAIL),
    "verification input columns": (lambda d: d["claims"][0]["verification"], "input_columns", Status.FAIL),
    "verification tolerance": (lambda d: d["claims"][0]["verification"], "tolerance", Status.PASS),
}


@pytest.mark.parametrize("field", list(NULLS))
def test_a_null_field_of_the_manifest_takes_its_default(tmp_path, field):
    data = clean_manifest()
    where, key, expected = NULLS[field]
    where(data)[key] = None
    res = audit(load_manifest(tmp_path, data))  # loads, audits, and the missing field is handled where it is used
    assert not hits(res, "RF-INT-001")
    assert res.overall == expected, f"{field}: {[(f.check_id, f.code, f.status.value) for f in res.issues()]}"


def test_a_record_without_an_id_is_refused_when_the_manifest_is_loaded(tmp_path):
    data = clean_manifest()
    data["parameters"][1]["id"] = None
    with pytest.raises(ProjectLoadError, match="must have an id"):
        load_manifest(tmp_path, data)


def test_null_inside_evidence_ids_is_dropped_and_other_values_become_text(tmp_path):
    data = clean_manifest()
    data["claims"][0]["evidence_ids"] = ["EV_DS1", None, 7]
    assert load_manifest(tmp_path, data).get("claims", "CL_1").evidence_ids == ["EV_DS1", "7"]


# ---- fields of the wrong type are reported with a finding, never as a crash -----------------------------------

def decl(value):
    return lambda p: setattr(p.dataset("DS_LOAD"), "declared_parameters", [value])


def rules(*rule):
    return lambda p: setattr(p.equation("EQ_DEFL"), "validity", list(rule))


WRONG_TYPE = [  # (what is wrong, how to damage a clean copy, the finding that must name it)
    ("boundary condition type null", lambda p: setattr(p.bc("BC_FIXED"), "bc_type", None), ("RF-BCX-003", "BC_TYPE_MISSING")),
    ("boundary condition type number", lambda p: setattr(p.bc("BC_FIXED"), "bc_type", 5), ("RF-BCX-001", "BC_MISMATCH")),
    ("pinned hash number", lambda p: setattr(p.dataset("DS_LOAD"), "sha256", 5), ("RF-HSH-001", "HASH_MISMATCH")),
    ("pinned hash null", lambda p: setattr(p.dataset("DS_LOAD"), "sha256", None), ("RF-HSH-002", "HASH_NOT_PINNED")),
    ("parameter unit number", lambda p: setattr(p.get("parameters", "P_L"), "unit", 5), ("RF-UNT-001", "UNIT_UNPARSEABLE")),
    ("parameter unit null", lambda p: setattr(p.get("parameters", "P_L"), "unit", None), ("RF-UNT-001", "UNIT_UNPARSEABLE")),
    ("equation symbol unit null", lambda p: setattr(p.equation("EQ_DEFL").symbols[1], "unit", None), ("RF-UNT-001", "UNIT_UNPARSEABLE")),
    ("equation output unit number", lambda p: setattr(p.equation("EQ_DEFL"), "output_unit", 5), ("RF-UNT-001", "UNIT_UNPARSEABLE")),
    ("dataset column unit number", lambda p: p.dataset("DS_LOAD").columns.__setitem__("load_N", 5), ("RF-UNT-001", "UNIT_UNPARSEABLE")),
    ("dataset columns null", lambda p: setattr(p.dataset("DS_LOAD"), "columns", None), ("RF-NUM-002", "VERIFICATION_BLOCKED")),
    ("validity null", lambda p: setattr(p.equation("EQ_DEFL"), "validity", None), None),
    ("validity rule is text", rules("F"), ("RF-EQN-001", "VALIDITY_RULE_INVALID")),
    ("validity bound null", rules({"symbol": "F", "min": None, "max": None, "unit": "N"}), None),
    ("validity bound text", rules({"symbol": "F", "min": "abc", "max": 30, "unit": "N"}), ("RF-EQN-001", "VALIDITY_RULE_INVALID")),
    ("declared parameter null", decl(None), ("RF-PAR-001", "DECLARED_PARAMETER_INVALID")),
    ("declared parameter is text", decl("L"), ("RF-PAR-001", "DECLARED_PARAMETER_INVALID")),
    ("declared parameter without value", decl({"symbol": "L", "unit": "mm"}), ("RF-PAR-001", "DECLARED_PARAMETER_MISSING")),
    ("declared parameter without unit", decl({"symbol": "L", "value": 300}), ("RF-UNT-002", "UNIT_DIMENSION_MISMATCH")),
    ("declared parameter unit null", decl({"symbol": "L", "value": 300, "unit": None}), ("RF-UNT-002", "UNIT_DIMENSION_MISMATCH")),
    ("parameter value null", lambda p: setattr(p.get("parameters", "P_L"), "value", None), ("RF-DAT-002", "INVALID_PARAMETER_VALUE")),
    ("parameter value text", lambda p: setattr(p.get("parameters", "P_L"), "value", "abc"), ("RF-DAT-002", "INVALID_PARAMETER_VALUE")),
    ("parameter value numeric text", lambda p: setattr(p.get("parameters", "P_L"), "value", "200"), ("RF-PAR-001", "PARAMETER_MISMATCH")),
    ("parameter value empty list", lambda p: setattr(p.get("parameters", "P_L"), "value", []), ("RF-DAT-002", "INVALID_PARAMETER_VALUE")),
    ("parameter value nan", lambda p: setattr(p.get("parameters", "P_L"), "value", float("nan")), ("RF-DAT-002", "INVALID_PARAMETER_VALUE")),
    ("evidence ids null", lambda p: setattr(p.get("claims", "CL_1"), "evidence_ids", None), ("RF-EVD-001", "MISSING_EVIDENCE")),
    ("evidence id null", lambda p: setattr(p.get("claims", "CL_1"), "evidence_ids", ["EV_DS1", None]), ("RF-EVD-002", "BROKEN_REFERENCE")),
    ("tolerance text", lambda p: setattr(p.get("claims", "CL_1").verification, "tolerance", "abc"), ("RF-NUM-002", "INVALID_TOLERANCE")),
    ("input columns null", lambda p: setattr(p.get("claims", "CL_1").verification, "input_columns", None), ("RF-NUM-002", "VERIFICATION_BLOCKED")),
    ("dataset path null", lambda p: setattr(p.dataset("DS_LOAD"), "path", None), ("RF-FIL-002", "PATH_OUTSIDE_PROJECT")),
    ("dataset boundary condition link null", lambda p: setattr(p.dataset("DS_LOAD"), "bc_id", None), ("RF-BCX-002", "BC_NOT_SPECIFIED")),
    ("equation expression number", lambda p: setattr(p.equation("EQ_DEFL"), "expression", 5), ("RF-EQN-001", "EXPRESSION_REJECTED")),
    ("equation expression null", lambda p: setattr(p.equation("EQ_DEFL"), "expression", None), ("RF-EQN-001", "EXPRESSION_REJECTED")),
]


@pytest.mark.parametrize("what,damage,finding", WRONG_TYPE, ids=[w for w, _, _ in WRONG_TYPE])
def test_a_field_of_the_wrong_type_is_reported_with_a_finding_and_never_crashes(clean_copy, what, damage, finding):
    damage(clean_copy)
    res = audit(clean_copy)  # in R1, twelve of these raised TypeError, ValueError, OverflowError or AttributeError out of audit()
    internal = hits(res, "RF-INT-001")
    assert not internal, f"{what} was left to the last-resort guard: {internal[0].message if internal else ''}"
    if finding:  # a specific check names the problem
        found = [f for f in res.findings if f.check_id == finding[0] and f.code == finding[1]]
        assert found and found[0].status != Status.PASS, f"{what}: {finding} not reported"
        assert res.overall != Status.PASS
    else:  # nothing is left to compare with: no validity rule, or a rule without bounds
        assert res.overall in (Status.PASS, Status.WARNING, Status.FAIL)


# ---- limited improvements that came with R2 -------------------------------------------------------------------

def test_calculator_shows_the_substituted_formula_as_code():
    at = open_page(press(AppTest.from_file(APP, default_timeout=90).run(), "Load DEMO_CLEAN"), "Numerical Verification")
    assert not at.exception
    line = [c.value for c in at.code if c.value.startswith("Substituted:")]
    assert len(line) == 1 and "**3" in line[0] and "*" in line[0]  # the operators are text, so Markdown cannot swallow them


def test_evidence_graph_caption_matches_the_lines_that_are_drawn():
    at = open_page(press(AppTest.from_file(APP, default_timeout=90).run(), "Start guided demo"), "Evidence Graph")
    assert not at.exception
    captions = " ".join(c.value for c in at.caption)
    assert "Lines connect each record" in captions and "Arrows point" not in captions


def test_upload_plot_names_its_source_and_the_real_data_rows():
    rows = [2, 3, 5, 6]  # rows 1 and 4 of the upload were dropped before plotting
    series = {"x": [3.0, 1.0, 2.0, 4.0], "y_obs": [3.0, 1.0, 2.0, 4.0], "y_pred": [3.0, 1.0, 2.0, 4.0], "residual": [0, 0, 0, 0],
              "x_label": "x", "y_label": "y", "x_unit": "N", "y_unit": "mm", "rows": rows}
    fig = plots.data_vs_model(series, "t", "Linear fit", "uploaded run.csv, sha256 0123456789ab...")
    assert "uploaded run.csv, sha256 0123456789ab..." in fig.data[0].hovertemplate
    assert [int(r) for r in fig.data[0].customdata] == [3, 5, 2, 6]  # sorted by x: the real data row of each point
    raw = plots.raw_curve([3.0, 1.0], [3.0, 1.0], "x", "", "y", "", rows=[2, 6])
    assert [int(r) for r in raw.data[0].customdata] == [2, 6]


def test_data_of_a_file_whose_hash_does_not_match_is_marked_and_announced():
    at = press(AppTest.from_file(APP, default_timeout=90).run(), "Start guided demo")
    at = open_page(at, "Data Explorer")
    assert not at.exception and not [w.value for w in at.warning if "MISMATCH" in w.value]
    [s for s in at.selectbox if s.label == "Dataset"][0].select("DS_STALE").run()  # run 3 was edited after its hash was pinned
    assert not at.exception
    assert any("SHA-256 MISMATCH" in w.value and "orange" in w.value for w in at.warning)


def test_trace_dropdown_gives_two_findings_that_start_alike_different_labels():
    at = press(AppTest.from_file(APP, default_timeout=90).run(), "Start guided demo")
    options = [s for s in at.selectbox if s.label == "Select an issue to trace"][0].options
    assert len(options) == len(set(options))  # two RF-BCX-001 findings on DS_LOAD share their first 70 characters
    assert sum(o.startswith("[FAIL] RF-BCX-001 DS_LOAD") for o in options) == 2
