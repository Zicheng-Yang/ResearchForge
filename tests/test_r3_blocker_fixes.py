"""Regression tests for the two defects that blocked release candidate R2 (independent review QA_GEMINI_R2_FINAL).

A  In a real project.json, parameters[].value = null (or no "value" key) was loaded as 0.0. The parameter then got
   PARAMETER_OK, a zero-offset parameter that no data log declares gave an overall PASS, and 0.0 entered the equations.
   The value is now kept as "missing": it is reported, never compared and never calculated with. A real zero stays a value.
B  The tolerance of a verification was not checked. Infinity let a wrong result pass; NaN, a negative number, zero
   and booleans were silently replaced by the default; a null tolerance used 0.05 instead of the project default; and
   an invalid project default was loaded. A tolerance must now be a finite number above zero (no upper limit).

Every case writes a manifest to disk and loads it with load_project(), which is the path a real project.json takes.
"""
import json
import shutil
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from researchforge import fixes
from researchforge.auditor import audit
from researchforge.demo_builder import DEMO_ROOT
from researchforge.graph import build_graph
from researchforge.loader import ProjectLoadError, load_project, save_project
from researchforge.models import Status, positive_number

from conftest import hits

ROOT = Path(__file__).resolve().parent.parent
APP = str(ROOT / "app.py")
CLEAN_DIR = DEMO_ROOT / "DEMO_CLEAN"
CLEAN_FINGERPRINT = "c52cb6c905f7531a"  # DEMO_CLEAN as audited in RELEASE_CANDIDATE_R1 and R2: findings and metrics must not change
OVERFLOW = "1e999SENTINEL"  # written into the manifest as the JSON number 1e999, which overflows to infinity when parsed


def manifest():
    return json.loads((CLEAN_DIR / "project.json").read_text(encoding="utf-8"))


def record(items, item_id):
    return next(x for x in items if x["id"] == item_id)


def parameter(data, pid):
    return record(data["parameters"], pid)


def claim(data, cid):
    return record(data["claims"], cid)


def loaded(tmp_path, damage=None):
    """Write a changed copy of DEMO_CLEAN to disk and load it with load_project(). Returns (project, folder)."""
    folder = tmp_path / "project"
    folder.mkdir(exist_ok=True)
    data = manifest()
    if damage:
        damage(data)
    for name in ("load_deflection_run1.csv", "load_deflection_run2.csv"):
        shutil.copyfile(CLEAN_DIR / name, folder / name)
    text = json.dumps(data, indent=1).replace(f'"{OVERFLOW}"', "1e999")  # json.dumps writes NaN and Infinity as such
    (folder / "project.json").write_text(text, encoding="utf-8")
    return load_project(folder), folder


def audit_of(project):
    res = audit(project)
    graph = build_graph(project, res)
    return res, {c.id: graph.nodes[c.id]["status"] for c in project.claims if c.id in graph}


# ---- A: a parameter without a value is missing, not zero ------------------------------------------------------

@pytest.mark.parametrize("how", ["null", "key omitted"])
def test_a_parameter_without_a_value_from_disk_is_missing_and_blocks_the_verifications(tmp_path, how):
    def damage(d):
        if how == "null":
            parameter(d, "P_L")["value"] = None
        else:
            parameter(d, "P_L").pop("value")

    project, _ = loaded(tmp_path, damage)
    assert project.get("parameters", "P_L").value is None  # in R2 this was 0.0
    res, claims = audit_of(project)
    own = hits(res, "RF-DAT-002", Status.FAIL, "P_L", "INVALID_PARAMETER_VALUE")
    assert len(own) == 1 and "missing" in own[0].message
    assert not hits(res, "RF-UNT-002", Status.PASS, "P_L", "PARAMETER_OK")
    assert not [f for f in hits(res, "RF-PAR-001", obj="P_L") if "L = 0 m" in f.message]  # no comparison with a made-up zero
    assert len(hits(res, "RF-PAR-001", Status.FAIL, "P_L", "INVALID_PARAMETER_VALUE")) == 2  # one per data log that declares L
    for vr in res.verifications:  # all three claims need the length: none of them is compared with the theory
        assert vr.status == Status.FAIL and "parameter P_L has a missing value" in vr.message
    assert res.verification_for("CL_1").metrics == {} and res.verification_for("CL_3").metrics == {}  # no prediction from a missing length
    assert res.overall == Status.FAIL and set(claims.values()) == {Status.FAIL}


def add_zero_offset(d, value):
    d["parameters"].append({"id": "P_ZERO", "name": "Zero offset", "symbol": "d0", "value": value, "unit": "mm",
                            "expected_unit": "mm", "source": "test"})
    return d


def use_zero_offset(d):
    eq = record(d["equations"], "EQ_DEFL")
    eq["expression"] = "F*L**3/(3*E*(b*h**3/12)) + d0"
    eq["symbols"].append({"symbol": "d0", "unit": "mm", "role": "parameter", "meaning": "Zero offset of the gauge"})
    return d


def test_a_missing_parameter_that_nothing_uses_still_fails_the_audit(tmp_path):
    """The reviewer's case B: in R2 the null was loaded as 0.0, the audit said PARAMETER_OK and overall PASS."""
    project, _ = loaded(tmp_path, lambda d: add_zero_offset(d, None))
    assert project.get("parameters", "P_ZERO").value is None
    res, _ = audit_of(project)
    assert res.overall == Status.FAIL
    assert hits(res, "RF-DAT-002", Status.FAIL, "P_ZERO", "INVALID_PARAMETER_VALUE")
    assert not hits(res, "RF-UNT-002", Status.PASS, "P_ZERO", "PARAMETER_OK")


def test_a_missing_parameter_in_an_equation_never_enters_the_calculation(tmp_path):
    """The reviewer's case C: in R2 the equations were computed with d0 = 0 and every claim passed."""
    project, _ = loaded(tmp_path, lambda d: use_zero_offset(add_zero_offset(d, None)))
    res, claims = audit_of(project)
    for cid in ("CL_1", "CL_3"):  # the two claims that use EQ_DEFL
        vr = res.verification_for(cid)
        assert vr.status == Status.FAIL and vr.metrics == {} and "parameter P_ZERO has a missing value" in vr.message
    assert claims["CL_1"] == Status.FAIL and claims["CL_3"] == Status.FAIL and res.overall == Status.FAIL
    assert res.verification_for("CL_2").status == Status.PASS  # the stiffness check does not use the offset


@pytest.mark.parametrize("in_equation", [False, True])
def test_a_legitimate_zero_is_a_value(tmp_path, in_equation):
    damage = (lambda d: use_zero_offset(add_zero_offset(d, 0))) if in_equation else (lambda d: add_zero_offset(d, 0))
    project, _ = loaded(tmp_path, damage)
    res, _ = audit_of(project)
    ok = hits(res, "RF-UNT-002", Status.PASS, "P_ZERO", "PARAMETER_OK")
    assert len(ok) == 1 and "d0 = 0 mm" in ok[0].message
    assert not hits(res, Status.FAIL, "P_ZERO") and res.overall == Status.PASS
    assert res.counts == {"PASS": 36, "WARNING": 0, "FAIL": 0, "NOT_VERIFIED": 0}


def test_a_legitimate_zero_of_a_cross_checked_parameter_is_compared_and_not_called_missing(tmp_path):
    project, _ = loaded(tmp_path, lambda d: parameter(d, "P_L").__setitem__("value", 0))
    res, _ = audit_of(project)
    assert len(hits(res, "RF-UNT-002", Status.PASS, "P_L", "PARAMETER_OK")) == 1
    assert len(hits(res, "RF-PAR-001", Status.FAIL, "P_L", "PARAMETER_MISMATCH")) == 2  # 0 m against the 300 mm of the data logs
    assert not hits(res, "RF-DAT-002", Status.FAIL, "P_L", "INVALID_PARAMETER_VALUE")


def test_a_correcting_only_the_unit_does_not_give_a_missing_parameter_a_value(tmp_path):
    project, _ = loaded(tmp_path, lambda d: parameter(d, "P_L").__setitem__("value", None))
    unit_only = fixes.set_parameter(project, "P_L", unit="mm")
    assert unit_only.get("parameters", "P_L").value is None and audit(unit_only).overall == Status.FAIL
    repaired = fixes.set_parameter(unit_only, "P_L", value=300.0)  # the edit a user makes in the app
    assert repaired.get("parameters", "P_L").value == 300.0 and audit(repaired).overall == Status.PASS


def test_a_missing_value_is_written_as_null_and_is_still_missing_after_loading_again(tmp_path):
    project, folder = loaded(tmp_path, lambda d: parameter(d, "P_L").__setitem__("value", None))
    saved = save_project(project, folder / "saved")
    assert record(json.loads(saved.read_text(encoding="utf-8"))["parameters"], "P_L")["value"] is None
    assert load_project(saved).get("parameters", "P_L").value is None


def test_a_the_app_shows_a_project_from_disk_whose_parameter_has_no_value(tmp_path):
    project, _ = loaded(tmp_path, lambda d: parameter(d, "P_L").__setitem__("value", None))
    at = AppTest.from_file(APP, default_timeout=90).run()
    at = next(b for b in at.button if b.label.startswith("Load DEMO_CLEAN")).click().run()
    at.session_state["project"] = project
    at.session_state["page"] = "Numerical Verification"
    at = at.run()
    assert not at.exception
    assert any("parameter P_L has a missing value" in m.value for m in at.markdown)
    assert at.session_state["project"].get("parameters", "P_L").value is None  # the page did not fill in a number


# ---- B: a tolerance is a finite number above zero -------------------------------------------------------------

def halve_the_modulus(d):
    parameter(d, "P_E")["value"] = 100.0  # the prediction becomes twice the data: nrmse about 1.18


def local_tolerance(d, value):
    claim(d, "CL_1")["verification"]["tolerance"] = value
    return d


@pytest.mark.parametrize("value", [float("inf"), OVERFLOW, float("-inf")], ids=["Infinity", "1e999", "-Infinity"])
def test_b_an_infinite_tolerance_no_longer_lets_a_wrong_result_pass(tmp_path, value):
    """The reviewer's case: nrmse = 1.18 passed because it was compared with tolerance inf."""
    project, _ = loaded(tmp_path, lambda d: (halve_the_modulus(d), local_tolerance(d, value)))
    res, claims = audit_of(project)
    vr = res.verification_for("CL_1")
    assert vr.status == Status.FAIL and vr.metrics == {} and vr.tolerance is None
    assert "not a finite number" in vr.message
    assert len(hits(res, "RF-NUM-002", Status.FAIL, "CL_1", "INVALID_TOLERANCE")) == 1
    assert claims["CL_1"] == Status.FAIL and res.overall == Status.FAIL


NOT_USABLE = [(float("nan"), "not a finite number"), (-0.05, "not a positive number"), (0, "not a positive number"),
              (-0.0, "not a positive number"), (True, "not a number"), (False, "not a number")]
NOT_USABLE_IDS = ["NaN", "negative", "zero", "negative zero", "true", "false"]


@pytest.mark.parametrize("value,problem", NOT_USABLE, ids=NOT_USABLE_IDS)
def test_b_a_tolerance_that_is_given_but_not_usable_is_reported_and_never_replaced(tmp_path, value, problem):
    """On an otherwise correct project: in R2 each of these silently became 0.05 and CL_1 passed."""
    project, _ = loaded(tmp_path, lambda d: local_tolerance(d, value))
    res, claims = audit_of(project)
    vr = res.verification_for("CL_1")
    assert vr.status == Status.FAIL and vr.metrics == {} and problem in vr.message
    assert len(hits(res, "RF-NUM-002", Status.FAIL, "CL_1", "INVALID_TOLERANCE")) == 1
    assert claims["CL_1"] == Status.FAIL and res.overall == Status.FAIL
    assert res.verification_for("CL_2").status == Status.PASS and res.verification_for("CL_3").status == Status.PASS


@pytest.mark.parametrize("value", ["abc", "", "0.05", [0.05], {"value": 0.05}], ids=["text", "empty text", "numeric text", "list", "object"])
def test_b_text_or_another_type_as_tolerance_is_not_a_number(tmp_path, value):
    project, _ = loaded(tmp_path, lambda d: local_tolerance(d, value))
    vr = audit(project).verification_for("CL_1")
    assert vr.status == Status.FAIL and "is not a number" in vr.message


@pytest.mark.parametrize("how", ["null", "key omitted"])
@pytest.mark.parametrize("default,passes", [(0.001, False), (0.02, True)])
def test_b_a_claim_without_a_tolerance_uses_the_project_default(tmp_path, how, default, passes):
    def damage(d):
        d["default_tolerance"] = default
        if how == "null":
            local_tolerance(d, None)
        else:
            claim(d, "CL_1")["verification"].pop("tolerance")

    project, _ = loaded(tmp_path, damage)
    res, _ = audit_of(project)
    vr = res.verification_for("CL_1")  # nrmse is 0.008775: above 0.001, below 0.02
    assert vr.tolerance == default and vr.status == (Status.PASS if passes else Status.FAIL)  # in R2 the tolerance was 0.05
    assert f"tolerance {default:g}" in vr.message
    assert res.verification_for("CL_2").tolerance == 0.05 and res.verification_for("CL_3").tolerance == 0.05  # their own


BAD_DEFAULTS = [float("inf"), OVERFLOW, float("nan"), -0.05, 0, True, "abc", None, [0.05]]
BAD_DEFAULT_IDS = ["Infinity", "1e999", "NaN", "negative", "zero", "true", "text", "null", "list"]


@pytest.mark.parametrize("value", BAD_DEFAULTS, ids=BAD_DEFAULT_IDS)
def test_b_a_project_default_that_is_not_a_positive_number_is_refused_when_the_manifest_is_loaded(tmp_path, value):
    with pytest.raises(ProjectLoadError, match="default_tolerance must be a positive number"):
        loaded(tmp_path, lambda d: d.__setitem__("default_tolerance", value))


def test_b_a_project_default_written_as_numeric_text_is_read_as_before(tmp_path):
    project, _ = loaded(tmp_path, lambda d: d.__setitem__("default_tolerance", "0.02"))
    assert project.default_tolerance == 0.02


def test_b_an_invalid_project_default_blocks_a_verification_that_needs_it(clean_copy):
    """A project that did not come from disk is checked where the default is used."""
    clean_copy.default_tolerance = float("inf")
    clean_copy.get("claims", "CL_1").verification.tolerance = None
    vr = audit(clean_copy).verification_for("CL_1")
    assert vr.status == Status.FAIL and "the project default tolerance inf is not a finite number" in vr.message


def test_b_a_tolerance_has_no_upper_limit(tmp_path):
    """The interface fixes no upper bound, so a large tolerance is legal. It is the author's decision and it is shown."""
    project, _ = loaded(tmp_path, lambda d: (halve_the_modulus(d), local_tolerance(d, 1e6)))
    vr = audit(project).verification_for("CL_1")
    assert vr.status == Status.PASS and vr.tolerance == 1e6 and "tolerance 1e+06" in vr.message


def test_b_positive_number_names_what_is_wrong():
    assert positive_number(0.05) == (0.05, "") and positive_number(1e6) == (1e6, "") and positive_number(5e-324) == (5e-324, "")
    assert positive_number(0) == (None, "not positive") and positive_number(-1) == (None, "not positive")
    assert positive_number(float("inf")) == (None, "non-finite") and positive_number(float("nan")) == (None, "non-finite")
    assert positive_number(True) == (None, "non-numeric") and positive_number("abc") == (None, "non-numeric")
    assert positive_number(None) == (None, "missing")


# ---- the two demo projects are audited as before ---------------------------------------------------------------

def test_the_demos_are_audited_as_before(clean, conflict):
    res = audit(clean)
    assert res.fingerprint[:16] == CLEAN_FINGERPRINT and [v.tolerance for v in res.verifications] == [0.05, 0.05, 0.05]
    other = audit(conflict)
    assert other.counts == {"PASS": 37, "WARNING": 3, "FAIL": 19, "NOT_VERIFIED": 2}
    assert all(v.tolerance == 0.05 for v in other.verifications)
