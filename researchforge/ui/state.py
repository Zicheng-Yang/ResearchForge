"""Session state helpers. The only module besides pages that imports Streamlit state."""
from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

import streamlit as st

from ..auditor import AuditResult, audit
from ..demo_builder import DEMO_ROOT
from ..graph import build_graph
from ..loader import MAX_CSV_BYTES, ProjectLoadError, load_project
from ..models import Project

import networkx as nx

PAGES = [
    "Overview",
    "Evidence Graph",
    "Numerical Verification",
    "Data Explorer",
    "Consistency Audit",
    "Export Report",
]


@dataclass
class Context:
    project: Project | None
    audit: AuditResult | None
    graph: nx.DiGraph | None


def init() -> None:
    ss = st.session_state
    ss.setdefault("project", None)
    ss.setdefault("original", None)
    ss.setdefault("baseline", None)
    ss.setdefault("guided_done", 0)
    ss.setdefault("flash", [])
    ss.setdefault("exported", False)
    ss.setdefault("page", PAGES[0])
    ss.setdefault("viewed_trace", False)
    ss.setdefault("_tmpdirs", [])


def summarize(project: Project, res: AuditResult, graph: nx.DiGraph) -> dict:
    return {
        "overall": res.overall.value,
        "counts": dict(res.counts),
        "claims": {c.id: graph.nodes[c.id]["status"].value for c in project.claims if c.id in graph},
        "fingerprint": res.fingerprint,
        "verifications": {v.claim_id: (v.status.value, v.metrics.get(v.metric)) for v in res.verifications},
    }


def set_project(project: Project, reset_baseline: bool = False) -> None:
    ss = st.session_state
    ss.project = project
    if reset_baseline:
        ss.original = project.copy()
        res = audit(project)
        ss.baseline = summarize(project, res, build_graph(project, res))
        ss.guided_done = 0
        ss.exported = False
        ss.viewed_trace = False


def load_demo(name: str) -> None:
    project = load_project(DEMO_ROOT / name)
    set_project(project, reset_baseline=True)
    flash(f"Loaded {name} (SYNTHETIC DEMO DATA).")


def reset_project() -> None:
    ss = st.session_state
    if ss.original is not None:
        set_project(ss.original.copy(), reset_baseline=True)
        flash("Project reset to its loaded state.")


def load_uploaded_project(manifest_bytes: bytes, csv_files: dict[str, bytes]) -> None:
    """Write an uploaded manifest and CSV files into a private temp folder and load it from there."""
    tmp = tempfile.mkdtemp(prefix="researchforge_")
    st.session_state["_tmpdirs"].append(tmp)
    folder = Path(tmp)
    (folder / "project.json").write_bytes(manifest_bytes)
    for name, data in csv_files.items():
        safe = Path(name).name  # strip any directory part
        if len(data) > MAX_CSV_BYTES:
            raise ProjectLoadError(f"{safe} exceeds the {MAX_CSV_BYTES // (1024 * 1024)} MB limit")
        (folder / safe).write_bytes(data)
    project = load_project(folder)
    set_project(project, reset_baseline=True)
    flash(f"Loaded uploaded project {project.project_id}.")


def flash(message: str, level: str = "success") -> None:
    st.session_state["flash"].append((level, message))


def show_flash() -> None:
    for level, msg in st.session_state["flash"]:
        getattr(st, level, st.info)(msg)
    st.session_state["flash"] = []


def goto(page: str) -> None:
    st.session_state["page"] = page


def apply_query_params() -> None:
    """Deep links for judges: ?demo=DEMO_CONFLICT&page=Consistency%20Audit. Values are checked against whitelists."""
    ss = st.session_state
    if ss.get("_qp_done"):
        return
    ss["_qp_done"] = True
    from ..demo_builder import DEMOS  # local import keeps the module header small

    demo = st.query_params.get("demo")
    if demo in DEMOS:
        load_demo(demo)
    page = st.query_params.get("page")
    if page in PAGES:
        ss["page"] = page


def make_context() -> Context:
    project = st.session_state.get("project")
    if project is None:
        return Context(None, None, None)
    res = audit(project)
    return Context(project, res, build_graph(project, res))
