"""Correction, recompute, hash change, report export and repeatability."""
import json
import re
import shutil

import pytest

from researchforge import fixes
from researchforge.auditor import audit
from researchforge.demo_builder import DEMO_ROOT, GUIDED_FIXES, build_all
from researchforge.graph import broken_chains, build_graph, missing_evidence_claims, trace_paths
from researchforge.loader import load_project, resolve_dataset_path
from researchforge.models import Status
from researchforge.report import build_report, to_html, to_json, to_markdown

from conftest import hits


# ---- correcting inputs and recomputing -------------------------------------------------------------------

def test_guided_fixes_resolve_what_can_be_resolved(conflict):
    proj = conflict
    for _, fn in GUIDED_FIXES:
        proj = fn(proj)
    res = audit(proj)
    g = build_graph(proj, res)
    st = {c.id: g.nodes[c.id]["status"] for c in proj.claims}
    assert st["CL_1"] == st["CL_2"] == st["CL_4"] == Status.PASS
    assert st["CL_3"] == Status.WARNING  # data beyond the validity range of the formula
    assert st["CL_5"] == Status.NOT_VERIFIED
    assert st["CL_6"] == st["CL_7"] == Status.FAIL
    failing = {f.object_id for f in res.findings if f.status == Status.FAIL}
    assert failing == {"DS_BADVAL", "DS_GONE", "CL_6", "CL_7"}
    assert len(proj.change_log) >= len(GUIDED_FIXES)


def test_fixes_do_not_mutate_the_original(conflict):
    before = conflict.to_dict()
    fixes.set_parameter(conflict, "P_E", unit="GPa")
    assert conflict.to_dict() == before


def test_recompute_after_each_correction_changes_results(conflict):
    r0 = audit(conflict).verification_for("CL_1")
    p1 = fixes.set_parameter(conflict, "P_E", unit="GPa")
    r1 = audit(p1).verification_for("CL_1")
    p2 = fixes.set_parameter(p1, "P_L", value=0.30)
    r2 = audit(p2).verification_for("CL_1")
    assert r0.metrics["nrmse"] > r1.metrics["nrmse"] > r2.metrics["nrmse"]
    assert r0.status == r1.status == Status.FAIL
    assert r2.metrics["nrmse"] < 0.05 and r2.status == Status.PASS  # the numbers now agree
    g = build_graph(p2, audit(p2))
    assert g.nodes["CL_1"]["status"] == Status.FAIL  # but the boundary condition conflict still fails the claim


def test_correcting_one_input_changes_the_fingerprint(clean):
    f0 = audit(clean).fingerprint
    f1 = audit(fixes.set_parameter(clean, "P_E", value=210.0)).fingerprint
    assert f0 != f1


def test_unit_invariance_of_verification(clean):
    a = audit(clean).verification_for("CL_1").metrics["nrmse"]
    alt = fixes.set_parameter(clean, "P_L", value=300.0, unit="mm")
    alt = fixes.set_parameter(alt, "P_E", value=200000.0, unit="MPa")
    b = audit(alt).verification_for("CL_1").metrics["nrmse"]
    assert a == pytest.approx(b, rel=1e-9)


def test_fix_errors_are_explicit(clean):
    with pytest.raises(fixes.FixError):
        fixes.set_parameter(clean, "P_NOPE", value=1.0)
    with pytest.raises(fixes.FixError):
        fixes.set_dataset_bc(clean, "DS_LOAD", "BC_NOPE")
    with pytest.raises(fixes.FixError):
        fixes.rename_id(clean, "evidence", "EV_DS1", "EV_DS2")
    with pytest.raises(fixes.FixError):
        fixes.set_figure_source(clean, "FIG_1", "DS_NOPE", "a", "b")


# ---- hash change and re-pin --------------------------------------------------------------------------------

def test_hash_change_then_repin(clean_copy):
    path = resolve_dataset_path(clean_copy, clean_copy.dataset("DS_LOAD"))
    original = path.read_bytes()
    path.write_bytes(original.replace(b"load_N", b"load_n", 1))
    res = audit(clean_copy)
    assert hits(res, "RF-HSH-001", Status.FAIL, "DS_LOAD")
    fixed = fixes.repin_hash(clean_copy, "DS_LOAD")
    res2 = audit(fixed)
    assert not hits(res2, "RF-HSH-001", Status.FAIL)
    assert any("re-pinned" in e for e in fixed.change_log)


def test_restoring_the_file_clears_the_hash_failure(clean_copy):
    path = resolve_dataset_path(clean_copy, clean_copy.dataset("DS_LOAD"))
    original = path.read_bytes()
    path.write_bytes(original + b"\n# tampered\n")
    assert hits(audit(clean_copy), "RF-HSH-001", Status.FAIL)
    path.write_bytes(original)
    assert not hits(audit(clean_copy), "RF-HSH-001", Status.FAIL)


def test_repin_of_missing_file_is_refused(clean_copy):
    resolve_dataset_path(clean_copy, clean_copy.dataset("DS_LOAD")).unlink()
    with pytest.raises(fixes.FixError):
        fixes.repin_hash(clean_copy, "DS_LOAD")


# ---- graph -------------------------------------------------------------------------------------------------

def test_graph_structure_and_traces(clean):
    g = build_graph(clean, audit(clean))
    kinds = {d["kind"] for _, d in g.nodes(data=True)}
    assert {"Claim", "Evidence", "Dataset", "Equation", "Parameter", "Boundary Condition", "Figure", "Verification Result"} <= kinds
    paths = trace_paths(g, "CL_1")
    assert any(p[-1] == "BC_FIXED" for p in paths)
    assert any("P_E" in p for p in paths)


def test_graph_reports_gaps(conflict):
    res = audit(conflict)
    g = build_graph(conflict, res)
    assert missing_evidence_claims(conflict) == ["CL_4"]
    assert broken_chains(g) == []
    conflict.get("claims", "CL_1").evidence_ids.append("EV_GHOST")
    g2 = build_graph(conflict, audit(conflict))
    chain = broken_chains(g2)
    assert chain and chain[0]["missing"] == "EV_GHOST" and "CL_1" in chain[0]["claims_affected"]


def test_failing_dataset_propagates_to_claim(conflict):
    g = build_graph(conflict, audit(conflict))
    assert g.nodes["DS_STALE"]["own_status"] == Status.FAIL
    assert g.nodes["CL_3"]["status"] == Status.FAIL


# ---- report -------------------------------------------------------------------------------------------------

def test_report_contains_required_sections(conflict):
    proj = fixes.set_parameter(conflict, "P_E", unit="GPa")
    rep = build_report(proj, audit(proj))
    for key in ("tool", "generated_utc", "software", "project", "summary", "inputs", "theory", "parameters",
                "computations", "checks", "issues", "unfinished_verifications", "input_edit_log", "disclaimer"):
        assert key in rep
    assert rep["software"]["python"] and rep["software"]["numpy"] != "not installed"
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", rep["generated_utc"])
    assert rep["project"]["synthetic"] is True and rep["project"]["label"] == "SYNTHETIC DEMO DATA"
    files = {f["dataset_id"]: f for f in rep["inputs"]["files"]}
    assert len(files["DS_LOAD"]["actual_sha256"]) == 64 and files["DS_LOAD"]["hash_status"] == "MATCH"
    assert files["DS_STALE"]["hash_status"] == "MISMATCH"
    assert rep["input_edit_log"] == proj.change_log and len(rep["input_edit_log"]) == 1
    assert rep["unfinished_verifications"], "NOT_VERIFIED items must be listed"


def test_markdown_report_text(conflict):
    md = to_markdown(build_report(conflict, audit(conflict)))
    assert "SYNTHETIC DEMO DATA" in md
    assert "does not prove" in md
    assert "NOT_VERIFIED" in md and "RF-HSH-001" in md
    assert re.search(r"`[0-9a-f]{64}`", md)
    assert "Verification not completed" in md


def test_json_report_round_trips(clean):
    rep = build_report(clean, audit(clean))
    back = json.loads(to_json(rep))
    assert back["summary"]["overall_status"] == "PASS"
    assert back["summary"]["fingerprint"] == rep["summary"]["fingerprint"]
    assert len(back["checks"]) == len(rep["checks"])


def test_html_report_is_well_formed_enough(clean):
    html = to_html(build_report(clean, audit(clean)))
    assert html.startswith("<!doctype html>") and html.count("<table>") == html.count("</table>") >= 3
    assert "<script" not in html.lower()


def test_report_escapes_markup_in_html():
    from researchforge.models import Claim, Project
    proj = Project("X", claims=[Claim("C1", "<script>alert(1)</script>")])
    html = to_html(build_report(proj, audit(proj)))
    assert "<script>alert" not in html


def test_report_for_empty_project_is_valid():
    from researchforge.models import Project
    rep = build_report(Project("EMPTY"), audit(Project("EMPTY")))
    assert json.loads(to_json(rep))["project"]["id"] == "EMPTY"
    assert "reproducibility report" in to_markdown(rep)


# ---- repeatability ------------------------------------------------------------------------------------------

def test_repeated_audits_are_identical(conflict):
    a, b = audit(conflict), audit(conflict)
    assert a.fingerprint == b.fingerprint
    assert [f.to_dict() for f in a.findings] == [f.to_dict() for f in b.findings]
    assert [v.to_dict() for v in a.verifications] == [v.to_dict() for v in b.verifications]


def test_reports_are_identical_except_for_times(clean):
    a, b = build_report(clean, audit(clean)), build_report(clean, audit(clean))
    for r in (a, b):
        for k in ("generated_utc", "audit_started_utc", "audit_duration_s"):
            r.pop(k)
    assert a == b


def test_load_from_disk_twice_gives_same_fingerprint():
    a = audit(load_project(DEMO_ROOT / "DEMO_CLEAN")).fingerprint
    b = audit(load_project(DEMO_ROOT / "DEMO_CLEAN")).fingerprint
    assert a == b


def test_demo_generator_reproduces_committed_files(tmp_path):
    build_all(tmp_path)
    for name in ("DEMO_CLEAN", "DEMO_CONFLICT"):
        committed, rebuilt = DEMO_ROOT / name, tmp_path / name
        files = sorted(p.name for p in committed.iterdir())
        assert files == sorted(p.name for p in rebuilt.iterdir())
        for f in files:
            assert (committed / f).read_bytes() == (rebuilt / f).read_bytes(), f"{name}/{f} differs from generator output"


def test_demo_data_is_labelled_synthetic():
    for name in ("DEMO_CLEAN", "DEMO_CONFLICT"):
        proj = load_project(DEMO_ROOT / name)
        assert proj.synthetic and "SYNTHETIC DEMO DATA" in proj.description
        for ds in proj.datasets:
            path = DEMO_ROOT / name / ds.path
            if path.exists():
                assert "SYNTHETIC DEMO DATA" in path.read_text(encoding="utf-8").splitlines()[0]
