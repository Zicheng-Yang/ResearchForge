"""Smoke tests that run the real app.py through Streamlit's AppTest harness."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from researchforge.demo_builder import GUIDED_FIXES
from researchforge.ui.state import PAGES

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def fresh() -> AppTest:
    return AppTest.from_file(APP, default_timeout=90).run()


def press(at: AppTest, label_start: str) -> AppTest:
    matches = [b for b in at.button if b.label.startswith(label_start)]
    assert matches, f"button starting with {label_start!r} not found; have {[b.label for b in at.button]}"
    return matches[0].click().run()


def goto_page(at: AppTest, page: str) -> AppTest:
    at.session_state["page"] = page
    return at.run()


def test_app_starts_without_exception():
    at = fresh()
    assert not at.exception
    assert at.session_state["project"] is None
    assert any("ResearchForge" in t.value for t in at.title)


def test_every_page_renders_without_a_project():
    at = fresh()
    for page in PAGES:
        at = goto_page(at, page)
        assert not at.exception, f"{page}: {at.exception}"


def test_guided_demo_button_loads_conflict_project_and_runs_audit():
    at = press(fresh(), "Start guided demo")
    assert not at.exception
    assert at.session_state["project"].project_id == "DEMO_CONFLICT"
    assert at.session_state["page"] == "Consistency Audit"


@pytest.mark.parametrize("loader", ["Start guided demo", "Load DEMO_CLEAN"])
def test_every_page_renders_with_each_demo(loader):
    at = press(fresh(), loader)
    for page in PAGES:
        at = goto_page(at, page)
        assert not at.exception, f"{loader} / {page}: {at.exception}"


def test_full_workflow_through_the_ui():
    at = press(fresh(), "Start guided demo")
    before = at.session_state["baseline"]["counts"]["FAIL"]
    assert before > 5
    at = press(at, "Apply all remaining")
    assert not at.exception
    proj = at.session_state["project"]
    assert len(proj.change_log) >= len(GUIDED_FIXES)
    assert at.session_state["guided_done"] == len(GUIDED_FIXES)
    at = goto_page(at, "Export Report")
    assert not at.exception
    at = goto_page(at, "Overview")
    assert not at.exception


def test_reset_restores_original_inputs():
    at = press(fresh(), "Start guided demo")
    at = press(at, "Apply next correction")
    assert at.session_state["project"].change_log
    at = press(at, "Reset project")
    assert not at.session_state["project"].change_log
    assert not at.exception


def test_deep_link_loads_demo_and_page():
    at = AppTest.from_file(APP, default_timeout=90)
    at.query_params["demo"] = "DEMO_CONFLICT"
    at.query_params["page"] = "Evidence Graph"
    at.run()
    assert not at.exception
    assert at.session_state["project"].project_id == "DEMO_CONFLICT"
    assert at.session_state["page"] == "Evidence Graph"


def test_deep_link_ignores_unknown_values():
    at = AppTest.from_file(APP, default_timeout=90)
    at.query_params["demo"] = "../../etc"
    at.query_params["page"] = "<script>"
    at.run()
    assert not at.exception
    assert at.session_state["project"] is None
    assert at.session_state["page"] == "Overview"


def test_clean_demo_has_no_guided_fixes_enabled():
    at = press(fresh(), "Load DEMO_CLEAN")
    btn = [b for b in at.button if b.label.startswith("Apply next correction")][0]
    assert btn.disabled
