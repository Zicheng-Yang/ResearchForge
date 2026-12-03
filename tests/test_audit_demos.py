"""Audit behaviour on the two demo projects and on single injected defects."""
import copy

import pytest

from researchforge.auditor import audit
from researchforge.demo_builder import PLANTED_DEFECTS
from researchforge.graph import build_graph
from researchforge.loader import resolve_dataset_path
from researchforge.models import BoundaryCondition, Parameter, Status

from conftest import hits, non_pass


# ---- DEMO_CLEAN ----------------------------------------------------------------------------------------

def test_clean_demo_passes_every_check(clean):
    res = audit(clean)
    assert non_pass(res) == []
    assert res.overall == Status.PASS
    assert res.counts["FAIL"] == 0 and res.counts["PASS"] > 20


def test_clean_demo_claims_all_pass_and_numbers_are_real(clean):
    res = audit(clean)
    g = build_graph(clean, res)
    assert all(g.nodes[c.id]["status"] == Status.PASS for c in clean.claims)
    vr = {v.claim_id: v for v in res.verifications}
    assert vr["CL_1"].metrics["nrmse"] < 0.05
    assert vr["CL_3"].metrics["max_rel_error"] < 0.05
    # fitted stiffness must be close to the analytic 3EI/L^3 = 1000 N/m
    assert vr["CL_2"].metrics["fitted_value_in_expected_unit"] == pytest.approx(1000.0, rel=0.02)
    assert vr["CL_2"].metrics["expected_value"] == pytest.approx(1000.0, rel=1e-9)
    assert vr["CL_2"].metrics["r2"] > 0.999


def test_clean_hashes_match_files(clean):
    res = audit(clean)
    assert [r["hash_status"] for r in res.file_info] == ["MATCH", "MATCH"]


# ---- DEMO_CONFLICT -------------------------------------------------------------------------------------

@pytest.mark.parametrize("description,check_id,obj", PLANTED_DEFECTS)
def test_every_planted_defect_is_detected(conflict, description, check_id, obj):
    res = audit(conflict)
    found = [f for f in hits(res, check_id=check_id, obj=obj) if f.status != Status.PASS]
    assert found, f"not detected: {description}"


def test_conflict_demo_shows_all_four_statuses(conflict):
    res = audit(conflict)
    assert all(res.counts[s.value] > 0 for s in Status)
    assert res.overall == Status.FAIL


def test_conflict_claim_statuses(conflict):
    g = build_graph(conflict, audit(conflict))
    st = {c.id: g.nodes[c.id]["status"] for c in conflict.claims}
    assert st["CL_1"] == Status.FAIL and st["CL_4"] == Status.FAIL
    assert st["CL_5"] == Status.NOT_VERIFIED
    assert st["CL_6"] == Status.FAIL and st["CL_7"] == Status.FAIL


def test_conflict_numerics_really_fail_because_of_inputs(conflict):
    res = audit(conflict)
    vr = res.verification_for("CL_1")
    assert vr.status == Status.FAIL and vr.metrics["nrmse"] > 1.0
    f = hits(res, check_id="RF-NUM-001", obj="CL_1")[0]
    assert "ratio" in f.message.lower() or "factor" in f.remediation.lower()


def test_blocked_verifications_do_not_report_numbers(conflict):
    res = audit(conflict)
    for cid in ("CL_6", "CL_7"):
        vr = res.verification_for(cid)
        assert vr.status == Status.FAIL and vr.metrics == {}
        assert hits(res, check_id="RF-NUM-002", obj=cid)


# ---- single injected defects on a clean copy ---------------------------------------------------------------

def run(project):
    return audit(project)


def test_unit_dimension_error_in_parameter(clean_copy):
    clean_copy.get("parameters", "P_L").unit = "kg"
    res = run(clean_copy)
    assert hits(res, "RF-UNT-002", Status.FAIL, "P_L")
    assert res.verification_for("CL_1").status == Status.FAIL


def test_unparseable_unit(clean_copy):
    clean_copy.get("parameters", "P_E").unit = "florps"
    res = run(clean_copy)
    assert hits(res, "RF-UNT-001", Status.FAIL, "P_E")


def test_parameter_mismatch_with_data_log(clean_copy):
    clean_copy.get("parameters", "P_L").value = 0.31
    res = run(clean_copy)
    assert hits(res, "RF-PAR-001", Status.FAIL, "P_L")
    assert res.verification_for("CL_1").status == Status.FAIL


def test_parameter_in_equivalent_unit_is_not_a_mismatch(clean_copy):
    p = clean_copy.get("parameters", "P_L")
    p.value, p.unit = 300.0, "mm"
    res = run(clean_copy)
    assert res.overall == Status.PASS


def test_unit_mislabel_detected_by_numerics(clean_copy):
    clean_copy.get("parameters", "P_E").unit = "MPa"
    res = run(clean_copy)
    assert res.verification_for("CL_1").status == Status.FAIL
    assert hits(res, "RF-NUM-001", Status.FAIL, "CL_1")


def test_boundary_condition_conflict(clean_copy):
    clean_copy.boundary_conditions.append(BoundaryCondition("BC_X", "pinned", "simply-supported"))
    clean_copy.dataset("DS_LOAD").bc_id = "BC_X"
    res = run(clean_copy)
    assert hits(res, "RF-BCX-001", Status.FAIL, "DS_LOAD")


def test_unknown_boundary_condition_reference(clean_copy):
    clean_copy.dataset("DS_LOAD").bc_id = "BC_NOPE"
    assert hits(run(clean_copy), "RF-BCX-002", Status.FAIL, "DS_LOAD")


def test_missing_evidence(clean_copy):
    clean_copy.get("claims", "CL_1").evidence_ids = []
    res = run(clean_copy)
    assert hits(res, "RF-EVD-001", Status.FAIL, "CL_1")
    assert build_graph(clean_copy, res).nodes["CL_1"]["status"] == Status.FAIL


def test_unknown_evidence_reference(clean_copy):
    clean_copy.get("claims", "CL_1").evidence_ids.append("EV_GHOST")
    res = run(clean_copy)
    assert hits(res, "RF-EVD-002", Status.FAIL, "CL_1")
    g = build_graph(clean_copy, res)
    assert "MISSING:EV_GHOST" in g.nodes


def test_evidence_pointing_to_missing_dataset(clean_copy):
    clean_copy.get("evidence", "EV_DS1").ref_id = "DS_GHOST"
    assert hits(run(clean_copy), "RF-EVD-002", Status.FAIL, "EV_DS1")


def test_missing_data_file(clean_copy):
    resolve_dataset_path(clean_copy, clean_copy.dataset("DS_LOAD")).unlink()
    res = run(clean_copy)
    assert hits(res, "RF-FIL-001", Status.FAIL, "DS_LOAD")
    assert res.verification_for("CL_1").status == Status.FAIL
    assert res.verification_for("CL_1").metrics == {}


def test_hash_change_detected(clean_copy):
    path = resolve_dataset_path(clean_copy, clean_copy.dataset("DS_LOAD"))
    data = bytearray(path.read_bytes())
    data[-3] = ord("7") if data[-3] != ord("7") else ord("8")
    path.write_bytes(bytes(data))
    res = run(clean_copy)
    assert hits(res, "RF-HSH-001", Status.FAIL, "DS_LOAD")
    assert build_graph(clean_copy, res).nodes["CL_1"]["status"] == Status.FAIL


def test_hash_not_pinned_is_a_warning(clean_copy):
    clean_copy.dataset("DS_LOAD").sha256 = ""
    res = run(clean_copy)
    assert hits(res, "RF-HSH-002", Status.WARNING, "DS_LOAD")
    assert res.overall == Status.WARNING


def test_invalid_cell_in_data(clean_copy):
    path = resolve_dataset_path(clean_copy, clean_copy.dataset("DS_LOAD"))
    lines = path.read_text(encoding="utf-8").splitlines()
    idx = next(i for i, ln in enumerate(lines) if ln.startswith("10.0,"))
    lines[idx] = "10.0,not_a_number"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    clean_copy.dataset("DS_LOAD").sha256 = ""
    res = run(clean_copy)
    assert hits(res, "RF-DAT-002", Status.FAIL, "DS_LOAD")
    assert res.verification_for("CL_1").metrics == {}


def test_unreadable_csv(clean_copy):
    path = resolve_dataset_path(clean_copy, clean_copy.dataset("DS_LOAD"))
    path.write_bytes(b"\x00\x01\x02 not a csv")
    res = run(clean_copy)
    assert hits(res, "RF-DAT-001", Status.FAIL, "DS_LOAD")


def test_declared_column_missing_from_file(clean_copy):
    clean_copy.dataset("DS_LOAD").columns["ghost_col"] = "N"
    assert hits(run(clean_copy), "RF-DAT-003", Status.FAIL, "DS_LOAD")


def test_duplicate_id(clean_copy):
    clean_copy.parameters.append(copy.deepcopy(clean_copy.get("parameters", "P_B")))
    res = run(clean_copy)
    assert hits(res, "RF-ID-001", Status.FAIL, "P_B")
    assert hits(res, "RF-PAR-003", Status.FAIL)  # two parameters now share the symbol b


def test_duplicate_id_across_kinds(clean_copy):
    clean_copy.parameters.append(Parameter("DS_LOAD", "x", "q", 1.0, "m"))
    assert hits(run(clean_copy), "RF-ID-001", Status.FAIL, "DS_LOAD")


def test_untraceable_figure(clean_copy):
    clean_copy.get("figures", "FIG_1").dataset_id = ""
    assert hits(run(clean_copy), "RF-FIG-001", Status.FAIL, "FIG_1")


def test_figure_with_wrong_column(clean_copy):
    clean_copy.get("figures", "FIG_1").y_column = "nope"
    assert hits(run(clean_copy), "RF-FIG-001", Status.FAIL, "FIG_1")


def test_tolerance_exceeded(clean_copy):
    clean_copy.get("claims", "CL_1").verification.tolerance = 1e-6
    res = run(clean_copy)
    assert hits(res, "RF-NUM-001", Status.FAIL, "CL_1")


def test_path_traversal_is_blocked(clean_copy):
    clean_copy.dataset("DS_LOAD").path = "../../secret.csv"
    res = run(clean_copy)
    assert hits(res, "RF-FIL-002", Status.FAIL, "DS_LOAD")


def test_absolute_path_is_blocked(clean_copy):
    clean_copy.dataset("DS_LOAD").path = "C:\\Windows\\system.ini"
    assert hits(run(clean_copy), "RF-FIL-002", Status.FAIL, "DS_LOAD")


def test_unsafe_equation_is_rejected(clean_copy):
    clean_copy.equation("EQ_DEFL").expression = "__import__('os').getcwd()"
    res = run(clean_copy)
    assert hits(res, "RF-EQN-001", Status.FAIL, "EQ_DEFL")
    assert res.verification_for("CL_1").status == Status.FAIL


def test_equation_with_wrong_declared_output_unit(clean_copy):
    clean_copy.equation("EQ_DEFL").output_unit = "N"
    res = run(clean_copy)
    assert hits(res, "RF-UNT-002", Status.FAIL, "EQ_DEFL")
    assert res.verification_for("CL_1").status == Status.FAIL


def test_equation_with_undeclared_symbol(clean_copy):
    clean_copy.equation("EQ_K").expression = "3*E*(b*h**3/12)/L**3 + zzz"
    assert hits(run(clean_copy), "RF-EQN-001", Status.FAIL, "EQ_K")


def test_missing_parameter_for_equation(clean_copy):
    clean_copy.parameters = [p for p in clean_copy.parameters if p.id != "P_E"]
    res = run(clean_copy)
    assert hits(res, "RF-PAR-002", Status.FAIL, "EQ_DEFL")
    assert res.verification_for("CL_1").status == Status.FAIL


def test_out_of_validity_range_is_a_warning(clean_copy):
    clean_copy.equation("EQ_DEFL").validity[0]["max"] = 10.0
    res = run(clean_copy)
    assert hits(res, "RF-NUM-003", Status.WARNING, "CL_1")
    assert res.verification_for("CL_1").status == Status.WARNING


def test_claim_without_verification_is_not_verified(clean_copy):
    clean_copy.get("claims", "CL_3").verification = None
    res = run(clean_copy)
    assert hits(res, "RF-CLM-001", Status.NOT_VERIFIED, "CL_3")
    assert res.overall == Status.NOT_VERIFIED


def test_external_document_evidence_is_not_verified(clean_copy):
    clean_copy.get("evidence", "EV_EQ_K").kind = "document"
    clean_copy.get("evidence", "EV_EQ_K").ref_id = ""
    assert hits(run(clean_copy), "RF-EVD-003", Status.NOT_VERIFIED, "EV_EQ_K")


def test_verification_input_not_cited_is_a_warning(clean_copy):
    clean_copy.get("claims", "CL_1").evidence_ids = ["EV_EQ_DEFL"]
    assert hits(run(clean_copy), "RF-EVD-004", Status.WARNING, "CL_1")


def test_nonfinite_parameter_value(clean_copy):
    clean_copy.get("parameters", "P_E").value = float("nan")
    assert hits(run(clean_copy), "RF-DAT-002", Status.FAIL, "P_E")


def test_systematic_offset_warning(clean_copy):
    path = resolve_dataset_path(clean_copy, clean_copy.dataset("DS_LOAD"))
    lines = path.read_text(encoding="utf-8").splitlines()
    out = []
    for ln in lines:
        if ln and not ln.startswith("#") and not ln.startswith("load_N"):
            f, d = ln.split(",")
            ln = f"{f},{float(d) + 1.0:.4f}"  # 1 mm zero offset
        out.append(ln)
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    clean_copy.dataset("DS_LOAD").sha256 = ""
    clean_copy.get("claims", "CL_2").verification.tolerance = 5.0  # let the slope pass so only the offset warning is isolated
    res = run(clean_copy)
    assert hits(res, "RF-NUM-004", Status.WARNING, "CL_2")
