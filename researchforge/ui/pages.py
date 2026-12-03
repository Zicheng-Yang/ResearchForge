"""The six ResearchForge pages."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import networkx as nx
import numpy as np
import pandas as pd
import streamlit as st

from .. import PASS_DISCLAIMER, SYNTHETIC_LABEL, __version__, fixes, numerics, plots, safe_expr
from ..demo_builder import DEMOS, GUIDED_FIXES, PLANTED_DEFECTS
from ..formulas import FORMULAS, evaluate_expression, evaluate_formula
from ..graph import broken_chains, missing_evidence_claims, trace_paths
from ..labels import category
from ..loader import CSVImportError, ProjectLoadError, read_csv_table, sha256_bytes
from ..models import Status, finite_number
from ..report import build_report, to_html, to_json, to_markdown
from ..units import UnitError
from . import state
from .state import Context, flash, goto, set_project

STATUS_ORDER = ["FAIL", "NOT_VERIFIED", "WARNING", "PASS"]


# --------------------------------------------------------------------------- shared helpers

THEME_CSS = """
<style>
.rf-badge{display:inline-block;padding:1px 9px;border-radius:3px;font-weight:600;font-size:0.82rem;color:#fff;letter-spacing:.02em}
.rf-PASS{background:#2E7D32}.rf-WARNING{background:#B26A00}.rf-FAIL{background:#C62828}.rf-NOT_VERIFIED{background:#546E7A}
.rf-note{border-left:4px solid #0B5C8E;background:#EEF4F9;padding:.5rem .8rem;margin:.4rem 0;font-size:.92rem}
.rf-synth{border-left:4px solid #B26A00;background:#FFF6E5;padding:.4rem .8rem;margin:.4rem 0;font-size:.9rem;font-weight:600}
h1,h2,h3{color:#1B2733}
</style>
"""


def badge(status: str) -> str:
    return f"<span class='rf-badge rf-{status}'>{status}</span>"


def _color_status(value: str) -> str:
    colors = plots.STATUS_COLORS
    return f"color:{colors[value]};font-weight:600" if value in colors else ""


def show_table(df: pd.DataFrame, status_cols: tuple[str, ...] = (), height: int | None = None, column_config: dict | None = None) -> None:
    kwargs = {"hide_index": True, "width": "stretch"}
    if height is not None:
        kwargs["height"] = int(height)
    if column_config:
        kwargs["column_config"] = column_config
    if status_cols:
        cols = [c for c in status_cols if c in df.columns]
        try:
            styled = df.style.map(_color_status, subset=cols)
            st.dataframe(styled, **kwargs)
            return
        except Exception:  # noqa: BLE001 - styling is optional
            pass
    st.dataframe(df, **kwargs)


def need_project(ctx: Context) -> bool:
    if ctx.project is None:
        st.info("No project is loaded. Go to Overview and start a demo or load a project.")
        st.button("Go to Overview", on_click=goto, args=("Overview",))
        return False
    return True


def synthetic_banner(ctx: Context) -> None:
    if ctx.project is not None and ctx.project.synthetic:
        st.markdown(f"<div class='rf-synth'>{SYNTHETIC_LABEL}: this project was generated from scratch and is not real measurement data.</div>",
                    unsafe_allow_html=True)


def disclaimer() -> None:
    st.markdown(f"<div class='rf-note'>{PASS_DISCLAIMER}</div>", unsafe_allow_html=True)


CLAIM_COLUMNS = {"Claim": st.column_config.TextColumn(width="small"), "Claim status": st.column_config.TextColumn(width="medium"),
                 "Evidence": st.column_config.TextColumn(width="medium"), "Verification": st.column_config.TextColumn(width="medium"),
                 "Numerical check": st.column_config.TextColumn(width="medium"), "Statement": st.column_config.TextColumn(width="large")}


def claim_status_rows(ctx: Context) -> pd.DataFrame:
    """One row per claim. The status of the claim and the status of its numerical check are different things
    and are shown in different columns."""
    rows = []
    for cl in ctx.project.claims:
        vr = ctx.audit.verification_for(cl.id)
        rows.append({
            "Claim": cl.id,
            "Claim status": ctx.graph.nodes[cl.id]["status"].value if cl.id in ctx.graph else "NOT_VERIFIED",
            "Evidence": ", ".join(map(str, cl.evidence_ids)) or "NONE",
            "Verification": vr.type if vr else "none",
            "Numerical check": vr.status.value if vr else "none",
            "Statement": cl.text,
        })
    return pd.DataFrame(rows)


def findings_df(ctx: Context, only_issues: bool = False) -> pd.DataFrame:
    items = ctx.audit.issues() if only_issues else ctx.audit.findings
    return pd.DataFrame([{
        "Status": f.status.value, "Category": category(f.code), "Check": f.check_id, "Object": f.object_id, "Kind": f.object_kind,
        "Message": f.message, "Suggested action": f.remediation,
    } for f in items], columns=["Status", "Category", "Check", "Object", "Kind", "Message", "Suggested action"])


def _flatten(d: dict, prefix: str = "") -> list[tuple[str, object]]:
    out = []
    for k, v in d.items():
        if isinstance(v, dict):
            out += _flatten(v, f"{prefix}{k}.")
        else:
            out.append((f"{prefix}{k}", v))
    return out


# --------------------------------------------------------------------------- Overview

def _start_guided() -> None:
    state.load_demo("DEMO_CONFLICT")
    goto("Consistency Audit")


def _start_clean() -> None:
    state.load_demo("DEMO_CLEAN")
    goto("Consistency Audit")


def overview(ctx: Context) -> None:
    st.title("ResearchForge")
    st.markdown("**Scientific Evidence & Reproducibility Auditor.** Check that claims, data files, equations, parameters, "
                "boundary conditions and figures agree with each other, and that the numbers can be recomputed.")
    disclaimer()
    left, right = st.columns([3, 2], gap="large")
    with left:
        st.subheader("Start the guided demo")
        st.markdown("The demo is a synthetic cantilever beam that behaves as a linear spring. "
                    "`DEMO_CONFLICT` has defects planted in its records. You find them, trace them to their source, correct the inputs, "
                    "recompute and export a report. Every status on screen is computed when the page runs.")
        c1, c2 = st.columns(2)
        c1.button("Start guided demo: DEMO_CONFLICT", type="primary", on_click=_start_guided, width="stretch")
        c2.button("Load DEMO_CLEAN (all consistent)", on_click=_start_clean, width="stretch")
        for name, meta in DEMOS.items():
            st.caption(f"{name}: {meta['summary']}")
        with st.expander("Load your own project (project.json plus CSV files)"):
            st.caption("Files are kept in a private temporary folder for this session only. Dataset paths must be relative file names.")
            manifest = st.file_uploader("project.json", type=["json"], key="up_manifest")
            csvs = st.file_uploader("CSV data files referenced by the manifest", type=["csv"], accept_multiple_files=True, key="up_csvs")
            if st.button("Load uploaded project", disabled=manifest is None):
                try:
                    state.load_uploaded_project(manifest.getvalue(), {f.name: f.getvalue() for f in csvs or []})
                    st.rerun()
                except ProjectLoadError as exc:
                    st.error(f"Could not load the project: {exc}")
    with right:
        st.subheader("Workflow")
        ss = st.session_state
        loaded = ctx.project is not None
        issues = len(ctx.audit.issues()) if loaded else 0
        changed = loaded and bool(ctx.project.change_log)
        recomputed = loaded and ss.baseline is not None and ss.baseline["fingerprint"] != ctx.audit.fingerprint
        steps = [
            ("1. Load a project", loaded, "Overview", "done" if loaded else "to do"),
            ("2. Find problems", loaded and issues > 0, "Consistency Audit", f"{issues} issue(s)" if loaded else "to do"),
            ("3. Trace evidence", ss.viewed_trace, "Evidence Graph", "done" if ss.viewed_trace else "to do"),
            ("4. Edit inputs", changed, "Numerical Verification", f"{len(ctx.project.change_log)} edit(s)" if changed else "to do"),
            ("5. Recompute and compare", recomputed, "Consistency Audit", "results changed" if recomputed else "to do"),
            ("6. Export report", ss.exported, "Export Report", "done" if ss.exported else "to do"),
        ]
        for label, done, page, note in steps:
            a, b, c = st.columns([5, 3, 2])
            a.markdown(f"**{label}**")
            b.caption(note)
            c.button("Open", key=f"wf_{page}_{label[:1]}", on_click=goto, args=(page,))
    if ctx.project is None:
        return
    st.divider()
    synthetic_banner(ctx)
    st.subheader(f"Current project: {ctx.project.project_id}")
    st.caption(ctx.project.title)
    m = st.columns(5)
    m[0].markdown(f"Overall<br>{badge(ctx.audit.overall.value)}", unsafe_allow_html=True)
    for col, s in zip(m[1:], STATUS_ORDER):
        col.metric(s, ctx.audit.counts.get(s, 0))
    show_table(claim_status_rows(ctx), status_cols=("Claim status", "Numerical check"), column_config=CLAIM_COLUMNS)
    if ctx.project.project_id == "DEMO_CONFLICT":
        with st.expander("Answer key: what was planted in DEMO_CONFLICT"):
            st.caption("Documentation only. The audit does not read this list. Tests check that each defect is detected by its check code.")
            show_table(pd.DataFrame(PLANTED_DEFECTS, columns=["Planted defect", "Expected check", "Object"]))


# --------------------------------------------------------------------------- Evidence Graph

def evidence_graph(ctx: Context) -> None:
    st.header("Evidence Graph")
    if not need_project(ctx):
        return
    synthetic_banner(ctx)
    st.caption("Lines connect each record to the records it depends on: read them from left to right, a claim depends on the "
               "records to its right. A claim takes the worst status of everything it depends on. "
               "Hover for details, drag to pan, scroll to zoom.")
    nodes = sorted(ctx.graph.nodes)
    selected = st.selectbox("Inspect an object", nodes, key="graph_select",
                            format_func=lambda n: f"{n}  ({ctx.graph.nodes[n]['kind']}, {ctx.graph.nodes[n]['status'].value})")
    st.plotly_chart(plots.status_graph(ctx.graph, highlight=selected), width="stretch")
    if selected:
        data = ctx.graph.nodes[selected]
        a, b = st.columns(2)
        with a:
            st.markdown(f"**{selected}** ({data['kind']}) {badge(data['status'].value)}", unsafe_allow_html=True)
            st.write(f"Source: {data.get('source') or 'not recorded'}")
            st.write(f"Description: {data.get('label') or '-'}")
            own = ctx.audit.for_object(selected)
            if own:
                show_table(pd.DataFrame([{"Status": f.status.value, "Check": f.check_id, "Message": f.message} for f in own]),
                           status_cols=("Status",))
            else:
                st.caption("No checks attached to this object.")
        with b:
            st.markdown("**Depends on**")
            st.write(", ".join(ctx.graph.successors(selected)) or "nothing")
            st.markdown("**Is used by**")
            st.write(", ".join(ctx.graph.predecessors(selected)) or "nothing")
        if data["kind"] == "Claim":
            st.markdown("**Source chains of this claim**")
            for path in trace_paths(ctx.graph, selected):
                text = " -> ".join(f"{n} [{ctx.graph.nodes[n]['status'].value}]" for n in path)
                st.code(text, language=None)
            st.session_state.viewed_trace = True
    st.subheader("Gaps in the evidence chain")
    missing = missing_evidence_claims(ctx.project)
    chains = broken_chains(ctx.graph)
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Claims without evidence**")
        if missing:
            for cid in missing:
                st.markdown(f"- {cid}: {next(c.text for c in ctx.project.claims if c.id == cid)}")
        else:
            st.write("None.")
    with c2:
        st.markdown("**References to records that do not exist**")
        if chains:
            show_table(pd.DataFrame([{"Missing": c["missing"], "Referenced by": ", ".join(c["referenced_by"]),
                                      "Claims affected": ", ".join(c["claims_affected"])} for c in chains]))
        else:
            st.write("None.")
    failing_chain = [c for c in ctx.project.claims if c.id in ctx.graph and ctx.graph.nodes[c.id]["status"] == Status.FAIL]
    if failing_chain:
        st.markdown("**Claims whose source chain contains a failing record**")
        rows = []
        for cl in failing_chain:
            bad = sorted(n for n in nx.descendants(ctx.graph, cl.id) if ctx.graph.nodes[n]["own_status"] == Status.FAIL)
            rows.append({"Claim": cl.id, "Failing records in chain": ", ".join(bad) or "(own checks)"})
        show_table(pd.DataFrame(rows))


# --------------------------------------------------------------------------- Numerical Verification

def _claim_status(ctx: Context, claim_id: str) -> str:
    return ctx.graph.nodes[claim_id]["status"].value if claim_id in ctx.graph else "NOT_VERIFIED"


def _verification_tab(ctx: Context) -> None:
    if not ctx.audit.verifications:
        st.info("No claim has an executable verification.")
        return
    vrs = {v.id: v for v in ctx.audit.verifications}
    vid = st.selectbox("Verification", list(vrs), format_func=lambda i: f"{i}  (numerical check {vrs[i].status.value}, claim {_claim_status(ctx, vrs[i].claim_id)})")
    vr = vrs[vid]
    claim = next(c for c in ctx.project.claims if c.id == vr.claim_id)
    claim_status = _claim_status(ctx, vr.claim_id)
    st.caption("Three different statuses. **Numerical check**: do the recomputed numbers meet the tolerance. "
               "**Status of claim**: the worst of the numerical check and of every record the claim depends on (evidence, "
               "data files, parameters, boundary conditions). **Overall audit status**: the worst status of all checks in the project.")
    # Every badge is labelled. A PASS of the numerical check is never shown as the status of the claim.
    st.markdown(f"Numerical check {badge(vr.status.value)} &nbsp;|&nbsp; Status of claim {vr.claim_id} {badge(claim_status)} "
                f"&nbsp;|&nbsp; Overall audit status {badge(ctx.audit.overall.value)}", unsafe_allow_html=True)
    st.markdown(f"**Claim {vr.claim_id}**: {claim.text}")
    st.write(vr.message)
    if Status(claim_status).severity > vr.status.severity:
        note = (f"The numerical check is {vr.status.value}, but claim {vr.claim_id} is {claim_status}. "
                "A claim also depends on its evidence, data files, parameters and boundary conditions. "
                "See the Consistency Audit page for the checks that are still open.")
        (st.error if claim_status == Status.FAIL.value else st.warning)(note)
    if vr.metrics:
        rows = [{"Metric": k, "Value": (f"{v:.6g}" if isinstance(v, float) else str(v))} for k, v in _flatten(vr.metrics)]
        a, b = st.columns([2, 3])
        with a:
            st.markdown(f"Type: `{vr.type}`  \nTolerance on `{vr.metric}`: {vr.tolerance}")
            show_table(pd.DataFrame(rows))
        with b:
            if vr.series:
                name = "Linear fit" if vr.type == "linear_fit" else "Theory"
                st.plotly_chart(plots.data_vs_model(vr.series, f"{vr.id}: data and {name.lower()}", name,
                                                    _source_note(ctx, vr.dataset_id)), width="stretch")
        if vr.series:
            st.plotly_chart(plots.residuals(vr.series), width="stretch")
    else:
        st.warning("No numbers were computed. See the Consistency Audit page for the blocking finding.")
    base = st.session_state.baseline
    if base:
        st.subheader("Results now and when the project was loaded")
        rows = []
        for v in ctx.audit.verifications:
            before = base["verifications"].get(v.claim_id, ("-", None))
            now_metric = v.metrics.get(v.metric)
            rows.append({"Verification": v.id, "Numerical check at load": before[0], "Numerical check now": v.status.value,
                         "Claim status now": _claim_status(ctx, v.claim_id),
                         "Metric": v.metric, "Value at load": "-" if before[1] is None else f"{before[1]:.4g}",
                         "Value now": "-" if now_metric is None else f"{now_metric:.4g}"})
        show_table(pd.DataFrame(rows), status_cols=("Numerical check at load", "Numerical check now", "Claim status now"))


def _inputs_tab(ctx: Context) -> None:
    st.markdown("Edit a parameter value or unit and apply. The audit and all verifications are recomputed from the edited inputs.")
    # A parameter without a finite number is shown as an empty cell to be filled in; it never breaks the editor.
    df = pd.DataFrame([{"id": p.id, "name": p.name, "symbol": p.symbol, "unit": p.unit if isinstance(p.unit, str) else str(p.unit),
                         "value": finite_number(p.value)[0]} for p in ctx.project.parameters])
    df["value"] = df["value"].astype(float)  # None (no finite number) becomes NaN, an empty cell
    edited = st.data_editor(df, hide_index=True, disabled=["id", "name", "symbol"], width="stretch",
                            key=f"param_editor_{len(ctx.project.change_log)}")
    if st.button("Apply edits and recompute", type="primary"):
        proj, n = ctx.project, 0
        for _, row in edited.iterrows():
            old = proj.get("parameters", row["id"])
            old_value = finite_number(old.value)[0]
            same_value = float(row["value"]) == old_value or (old_value is None and pd.isna(row["value"]))
            if not same_value or str(row["unit"]) != old.unit:
                proj = fixes.set_parameter(proj, row["id"], value=float(row["value"]), unit=str(row["unit"]))
                n += 1
        if n:
            set_project(proj)
            flash(f"Applied {n} edit(s). All checks and verifications were recomputed.")
            st.rerun()
        else:
            st.info("No changes to apply.")
    if ctx.project.change_log:
        st.markdown("**Edit log**")
        for i, entry in enumerate(ctx.project.change_log, 1):
            st.markdown(f"{i}. {entry}")


def _calculator_tab(ctx: Context) -> None:
    st.markdown("Recalculate a documented formula by hand. Units are carried by Pint and checked.")
    key = st.selectbox("Formula", list(FORMULAS), format_func=lambda k: FORMULAS[k].name)
    spec = FORMULAS[key]
    st.code(f"{spec.output_symbol} = {spec.expression}   [{spec.output_unit}]", language=None)
    st.markdown("**Symbols**")
    show_table(pd.DataFrame([{"Symbol": s, "Unit": u, "Role": r, "Meaning": m} for s, u, r, m in spec.symbols]))
    st.markdown("**Assumptions:** " + "; ".join(spec.assumptions))
    st.markdown(f"**Validity:** {spec.validity_note}  \n**Reference:** {spec.reference}")
    st.markdown("**Inputs**")
    inputs: dict[str, tuple[float, str]] = {}
    for sym, unit, role, meaning in spec.symbols:
        default_val, default_unit = (10.0 if role == "variable" else 1.0), unit
        if ctx.project is not None:
            p = next(iter(ctx.project.parameter_by_symbol(sym)), None)
            if p is not None:
                number = finite_number(p.value)[0]
                default_val = number if number is not None else default_val  # a value that is no finite number is no start value
                default_unit = p.unit if isinstance(p.unit, str) else unit
        c1, c2 = st.columns([2, 1])
        val = c1.number_input(f"{sym}: {meaning}", value=float(default_val), format="%.6g", key=f"calc_{key}_{sym}_v")
        unt = c2.text_input("unit", value=default_unit, key=f"calc_{key}_{sym}_u")
        inputs[sym] = (val, unt)
    try:
        result = evaluate_formula(key, inputs)
        subst = spec.expression
        for sym, (v, u) in inputs.items():
            subst = re.sub(rf"\b{re.escape(sym)}\b", f"({v:g} {u})", subst)
        st.markdown(f"**Result:** `{spec.output_symbol} = {result.magnitude:.6g} {result.units:~P}`")
        st.code(f"Substituted: {subst}", language=None)  # code, not Markdown: '*' and '**' must stay visible
    except (UnitError, safe_expr.UnsafeExpressionError, ArithmeticError, ValueError, Exception) as exc:  # noqa: BLE001
        st.error(f"Cannot calculate: {exc}")
    st.divider()
    st.markdown("**Custom expression (whitelist evaluator, no `eval`)**")
    expr = st.text_input("Expression", value="F*L**3/(3*E*I)", key="custom_expr")
    try:
        names = safe_expr.free_symbols(expr)
    except safe_expr.UnsafeExpressionError as exc:
        st.error(f"Expression rejected: {exc}")
        return
    var_df = pd.DataFrame([{"symbol": n, "value": 1.0, "unit": ""} for n in names])
    if var_df.empty:
        st.info("The expression has no variables.")
    sig = hashlib.sha1(",".join(names).encode()).hexdigest()[:8]
    edited = st.data_editor(var_df, hide_index=True, disabled=["symbol"], width="stretch", key=f"custom_vars_{sig}")
    try:
        inputs2 = {r["symbol"]: (float(r["value"]), str(r["unit"] or "")) for _, r in edited.iterrows()}
        res = evaluate_expression(expr, inputs2)
        unit_text = f"{res.units:~P}" if hasattr(res, "units") else ""
        mag = res.magnitude if hasattr(res, "magnitude") else res
        st.markdown(f"**Result:** `{mag:.6g} {unit_text}`")
    except Exception as exc:  # noqa: BLE001
        st.error(f"Cannot calculate: {exc}")


def numerical_verification(ctx: Context) -> None:
    st.header("Numerical Verification")
    if not need_project(ctx):
        return
    synthetic_banner(ctx)
    t1, t2, t3, t4 = st.tabs(["Claim verifications", "Edit inputs and recompute", "Formula library and calculator", "Equations in this project"])
    with t1:
        _verification_tab(ctx)
    with t2:
        _inputs_tab(ctx)
    with t3:
        _calculator_tab(ctx)
    with t4:
        for eq in ctx.project.equations:
            with st.expander(f"{eq.id}: {eq.name}"):
                st.code(f"{eq.output_symbol} = {eq.expression}   [{eq.output_unit}]", language=None)
                show_table(pd.DataFrame([{"Symbol": s.symbol, "Unit": s.unit, "Role": s.role, "Meaning": s.meaning} for s in eq.symbols]))
                st.markdown("Assumptions: " + ("; ".join(eq.assumptions) or "none recorded"))
                st.markdown(f"Validity: {eq.validity_note or 'not stated'}  \nValid boundary conditions: {', '.join(eq.valid_bc_types) or 'not restricted'}")


# --------------------------------------------------------------------------- Data Explorer

def _source_note(ctx: Context, ds_id: str) -> str:
    ds = ctx.project.dataset(ds_id)
    info = next((r for r in ctx.audit.file_info if r["dataset_id"] == ds_id), {})
    if ds is None:
        return ""
    sha = (info.get("actual_sha256") or "")[:12]
    return f"{ds.path}, hash {info.get('hash_status', '-')}" + (f", sha256 {sha}..." if sha else "")


def _provenance(ctx: Context, ds_id: str) -> None:
    ds = ctx.project.dataset(ds_id)
    info = next((r for r in ctx.audit.file_info if r["dataset_id"] == ds_id), {})
    bc = ctx.project.bc(ds.bc_id) if ds.bc_id else None
    rows = [
        ("Dataset", f"{ds.id}: {ds.name}"), ("File", ds.path), ("Source", ds.source or "not recorded"),
        ("Pinned SHA-256", info.get("declared_sha256") or "none"), ("Actual SHA-256", info.get("actual_sha256") or "file not found"),
        ("Hash status", info.get("hash_status", "-")), ("Boundary condition", f"{bc.id} ({bc.bc_type})" if bc else "none"),
        ("Column units", ", ".join(f"{c} [{u}]" for c, u in ds.columns.items())),
    ]
    show_table(pd.DataFrame(rows, columns=["Field", "Value"]))


def _download_buttons(df: pd.DataFrame, fig, stem: str) -> None:
    c1, c2 = st.columns(2)
    c1.download_button("Download plotted data (CSV)", df.to_csv(index=False).encode("utf-8"), f"{stem}.csv", "text/csv")
    c2.download_button("Download figure (interactive HTML)", fig.to_html(include_plotlyjs="cdn").encode("utf-8"), f"{stem}.html", "text/html")


def _explore_project_dataset(ctx: Context) -> None:
    fig_opts = ["(none)"] + [f.id for f in ctx.project.figures]
    fig_id = st.selectbox("Registered figure (optional)", fig_opts,
                          help="Regenerates the figure from its source dataset. Figures without a source dataset cannot be regenerated.")
    ds_ids = [d.id for d in ctx.project.datasets]
    default_ds = ds_ids[0] if ds_ids else None
    xdef = ydef = None
    overlay_default = "(none)"
    if fig_id != "(none)":
        fig_rec = ctx.project.get("figures", fig_id)
        f_findings = [f for f in ctx.audit.for_object(fig_id) if f.status != Status.PASS]
        if f_findings:
            st.error(f"Figure {fig_id} cannot be regenerated: {f_findings[0].message}")
            return
        default_ds, xdef, ydef = fig_rec.dataset_id, fig_rec.x_column, fig_rec.y_column
        vr = next((v for v in ctx.audit.verifications if v.dataset_id == fig_rec.dataset_id and v.type == "model_vs_data"
                   and v.equation_id == fig_rec.equation_id), None)
        if vr and fig_rec.equation_id:
            overlay_default = vr.id
        st.caption(f"Figure source note: {fig_rec.source or 'none'}")
    if default_ds is None:
        st.info("The project has no datasets.")
        return
    ds_id = st.selectbox("Dataset", ds_ids, index=ds_ids.index(default_ds), key=f"ds_{fig_id}")
    table = ctx.audit.tables.get(ds_id)
    if table is None:
        reasons = [f for f in ctx.audit.for_object(ds_id) if f.status == Status.FAIL]
        st.error("This dataset cannot be plotted: " + (reasons[0].message if reasons else "unknown reason"))
        _provenance(ctx, ds_id)
        return
    cols = list(table.df.columns)
    ds = ctx.project.dataset(ds_id)
    hash_status = next((r.get("hash_status") for r in ctx.audit.file_info if r["dataset_id"] == ds_id), "-")
    untrusted = hash_status in ("MISMATCH", "NOT_PINNED")
    if untrusted:  # the data are shown, but it is said on the plot that they are not (or no longer) the pinned evidence
        st.warning(
            (f"SHA-256 MISMATCH. The file of {ds_id} changed after its hash was pinned, so these points are not the data that was reviewed. "
             if hash_status == "MISMATCH" else
             f"NO PINNED SHA-256. The file of {ds_id} has no pinned hash, so a change to it would go unnoticed. ")
            + "Its points are drawn in orange; the hover text of each point repeats the hash status.")
    data_color = plots.UNTRUSTED if untrusted else plots.ACCENT
    xi = cols.index(xdef) if xdef in cols else 0
    yi = cols.index(ydef) if ydef in cols else min(1, len(cols) - 1)
    c1, c2 = st.columns(2)
    xc = c1.selectbox("x column", cols, index=xi, key=f"x_{fig_id}_{ds_id}")
    yc = c2.selectbox("y column", cols, index=yi, key=f"y_{fig_id}_{ds_id}")
    overlays = [v for v in ctx.audit.verifications if v.dataset_id == ds_id and v.series]
    labels = ["(none)"] + [v.id for v in overlays]
    ov_sel = st.selectbox("Overlay a prediction or fit from a verification", labels,
                          index=labels.index(overlay_default) if overlay_default in labels else 0, key=f"ov_{fig_id}_{ds_id}")
    xu, yu = ds.columns.get(xc, ""), ds.columns.get(yc, "")
    export_df = table.df.copy()
    if ov_sel != "(none)":
        vr = next(v for v in overlays if v.id == ov_sel)
        series = vr.series
        ok_axes = (series["x_label"] == xc and series["y_label"] == yc) or vr.type == "linear_fit"
        if ok_axes and len(series["y_pred"]) == len(export_df):
            name = "Linear fit" if vr.type == "linear_fit" else "Theory"
            fig = plots.data_vs_model(series, f"{ds_id}: {yc} vs {xc} with {name.lower()}", name, _source_note(ctx, ds_id), data_color)
            export_df[f"{yc}_prediction"] = series["y_pred"]
            export_df[f"{yc}_residual"] = series["residual"]
            st.plotly_chart(fig, width="stretch")
            st.plotly_chart(plots.residuals(series), width="stretch")
        else:
            st.warning("The selected overlay was computed for other columns. Showing raw data only.")
            fig = plots.raw_curve(table.df[xc], table.df[yc], xc, xu, yc, yu, f"{ds_id}: {yc} vs {xc}", _source_note(ctx, ds_id), data_color)
            st.plotly_chart(fig, width="stretch")
    else:
        fig = plots.raw_curve(table.df[xc], table.df[yc], xc, xu, yc, yu, f"{ds_id}: {yc} vs {xc}", _source_note(ctx, ds_id), data_color)
        st.plotly_chart(fig, width="stretch")
    if table.has_invalid:
        st.warning(f"{len(table.invalid_cells)} invalid cell(s) are shown as gaps: " +
                   "; ".join(f"row {i['row']} {i['column']}={i['raw']!r} ({i.get('reason', 'invalid')})" for i in table.invalid_cells[:5]))
    st.subheader("Provenance")
    _provenance(ctx, ds_id)
    with st.expander("Data table"):
        show_table(table.df)
    _download_buttons(export_df, fig, f"{ds_id}_{xc}_{yc}")


def _explore_upload() -> None:
    st.caption("Upload any CSV with a header row and numeric columns (limit 5 MB). It is analysed in memory and is not added to the project.")
    up = st.file_uploader("CSV file", type=["csv"], key="explore_upload")
    if up is None:
        return
    raw = up.getvalue()
    try:
        table = read_csv_table(raw)
    except CSVImportError as exc:
        st.error(f"CSV import failed: {exc}")
        return
    if table.has_invalid:
        st.warning(f"{len(table.invalid_cells)} missing or non-numeric cell(s), for example: " +
                   "; ".join(f"row {i['row']} {i['column']}={i['raw']!r} ({i.get('reason', 'invalid')})" for i in table.invalid_cells[:5]))
    if table.text_columns:
        st.caption("Ignored non-numeric columns: " + ", ".join(table.text_columns))
    cols = list(table.df.columns)
    if len(cols) < 2:
        st.error("The CSV needs at least two numeric columns to plot.")
        return
    c1, c2, c3, c4 = st.columns(4)
    xc = c1.selectbox("x column", cols, key="up_x")
    yc = c2.selectbox("y column", cols, index=1, key="up_y")
    xu = c3.text_input("x unit", value="", key="up_xu")
    yu = c4.text_input("y unit", value="", key="up_yu")
    complete = table.df[[xc, yc]].notna().all(axis=1).to_numpy()
    clean = table.df[[xc, yc]].dropna()
    data_rows = (np.flatnonzero(complete) + 1).tolist()  # data rows of the plotted points, rows with an invalid cell skipped
    export_df = clean.copy()
    source_note = f"uploaded {up.name}, sha256 {sha256_bytes(raw)[:12]}..."  # every plot of this file names its source
    fit_on = st.checkbox("Add linear fit and residuals", value=True)
    fig = plots.raw_curve(clean[xc], clean[yc], xc, xu, yc, yu, f"{up.name}: {yc} vs {xc}", source_note, rows=data_rows)
    if fit_on:
        try:
            fit = numerics.linear_fit(clean[xc], clean[yc])
            series = {"x": clean[xc].tolist(), "x_label": xc, "x_unit": xu, "y_obs": clean[yc].tolist(), "y_pred": fit.fitted.tolist(),
                      "y_label": yc, "y_unit": yu, "residual": fit.residuals.tolist(), "rows": data_rows}
            fig = plots.data_vs_model(series, f"{up.name}: {yc} vs {xc} with linear fit", "Linear fit", source_note)
            st.plotly_chart(fig, width="stretch")
            st.plotly_chart(plots.residuals(series), width="stretch")
            export_df[f"{yc}_fit"], export_df[f"{yc}_residual"] = fit.fitted, fit.residuals
            st.markdown(f"slope = {fit.slope:.6g} ± {fit.slope_stderr:.2g} [{yu or '?'}/{xu or '?'}], intercept = {fit.intercept:.6g}, "
                        f"R² = {fit.r2:.6f}, RMSE = {fit.rmse:.4g}, n = {fit.n}")
        except numerics.NumericsError as exc:
            st.warning(f"Fit not possible: {exc}")
            st.plotly_chart(fig, width="stretch")
    else:
        st.plotly_chart(fig, width="stretch")
    st.subheader("Provenance")
    show_table(pd.DataFrame([("File name", up.name), ("Size (bytes)", str(len(raw))), ("SHA-256", sha256_bytes(raw)),
                             ("Status", "uploaded in this session, not part of the project"),
                             ("Units", f"x [{xu or 'not given'}], y [{yu or 'not given'}]")], columns=["Field", "Value"]))
    _download_buttons(export_df, fig, f"upload_{xc}_{yc}")


def data_explorer(ctx: Context) -> None:
    st.header("Data Explorer")
    st.caption("Every plot is generated from the data when you open the page. Zoom with the mouse, hover for exact values.")
    modes = ["Project dataset", "Upload a CSV"] if ctx.project is not None else ["Upload a CSV"]
    mode = st.radio("Source", modes, horizontal=True)
    if mode == "Project dataset":
        synthetic_banner(ctx)
        _explore_project_dataset(ctx)
    else:
        _explore_upload()


# --------------------------------------------------------------------------- Consistency Audit

def _apply(fn, *args, message: str, **kwargs) -> None:
    try:
        new = fn(st.session_state.project, *args, **kwargs)
    except fixes.FixError as exc:
        st.error(f"Could not apply: {exc}")
        return
    set_project(new)
    flash(message)
    st.rerun()


def _guided_panel(ctx: Context) -> None:
    done = st.session_state.guided_done
    st.markdown("These nine corrections fix the planted defects that can be fixed without new files. "
                "Each is a function in `researchforge/fixes.py`. After each step the audit is recomputed.")
    for i, (label, _) in enumerate(GUIDED_FIXES):
        st.markdown(f"{'done' if i < done else 'next' if i == done else 'to do'} &nbsp; {i + 1}. {label}")
    c1, c2, c3 = st.columns(3)
    enabled = ctx.project.project_id == "DEMO_CONFLICT" and done < len(GUIDED_FIXES)
    if c1.button("Apply next correction", disabled=not enabled, type="primary"):
        label, fn = GUIDED_FIXES[done]
        try:
            set_project(fn(ctx.project))
            st.session_state.guided_done = done + 1
            flash(f"Applied: {label}")
            st.rerun()
        except fixes.FixError as exc:
            st.error(f"Could not apply: {exc}")
    if c2.button("Apply all remaining", disabled=not enabled):
        proj = ctx.project
        try:
            for label, fn in GUIDED_FIXES[done:]:
                proj = fn(proj)
            set_project(proj)
            st.session_state.guided_done = len(GUIDED_FIXES)
            flash("Applied all guided corrections.")
            st.rerun()
        except fixes.FixError as exc:
            st.error(f"Could not apply: {exc}")
    c3.button("Reset project", on_click=state.reset_project)
    if ctx.project.project_id != "DEMO_CONFLICT":
        st.caption("Guided corrections exist only for DEMO_CONFLICT.")
    else:
        st.caption("Defects that need new files (DS_GONE, DS_BADVAL) stay open on purpose. The software cannot invent data.")


def _manual_panel(ctx: Context) -> None:
    p = ctx.project
    t1, t2, t3, t4 = st.tabs(["Boundary condition link", "Evidence", "Pinned hash", "Figure source"])
    with t1:
        ds = st.selectbox("Dataset", [d.id for d in p.datasets], key="mf_ds") if p.datasets else None
        bcs = [b.id for b in p.boundary_conditions]
        if ds and bcs:
            cur = p.dataset(ds).bc_id
            bc = st.selectbox("Boundary condition of the experiment", bcs, index=bcs.index(cur) if cur in bcs else 0, key="mf_bc")
            if st.button("Apply link"):
                _apply(fixes.set_dataset_bc, ds, bc, message=f"Dataset {ds} linked to {bc}.")
    with t2:
        if p.claims:
            claim = st.selectbox("Claim", [c.id for c in p.claims], key="mf_claim")
            mode = st.radio("Evidence", ["Existing record", "New record"], horizontal=True, key="mf_evmode")
            if mode == "Existing record" and p.evidence:
                ev = st.selectbox("Evidence record", sorted({e.id for e in p.evidence}), key="mf_ev")
                if st.button("Attach evidence"):
                    _apply(fixes.add_evidence, claim, ev, message=f"Evidence {ev} attached to {claim}.")
            elif mode == "New record":
                ev_id = st.text_input("New evidence ID", value="EV_NEW", key="mf_newid")
                kind = st.selectbox("Kind", ["dataset", "equation", "figure", "parameter"], key="mf_kind")
                pool = {"dataset": p.datasets, "equation": p.equations, "figure": p.figures, "parameter": p.parameters}[kind]
                ref = st.selectbox("Refers to", [o.id for o in pool], key="mf_ref") if pool else ""
                if st.button("Create and attach") and ev_id.strip():
                    _apply(fixes.add_evidence, claim, ev_id.strip(), kind=kind, ref_id=ref, description="added in the UI",
                           message=f"Evidence {ev_id} created and attached to {claim}.")
    with t3:
        st.caption("Re-pinning accepts the current file as the reviewed version. Only do this after you inspected the change.")
        mism = [r["dataset_id"] for r in ctx.audit.file_info if r["hash_status"] in ("MISMATCH", "NOT_PINNED")]
        if mism:
            ds = st.selectbox("Dataset with a changed or missing pin", mism, key="mf_pin")
            if st.checkbox("I reviewed the change to this file", key="mf_pin_ok") and st.button("Re-pin SHA-256"):
                _apply(fixes.repin_hash, ds, message=f"SHA-256 of {ds} re-pinned.")
        else:
            st.write("No dataset has a changed or missing pin.")
    with t4:
        if p.figures and p.datasets:
            fig_id = st.selectbox("Figure", [f.id for f in p.figures], key="mf_fig")
            ds = st.selectbox("Source dataset", [d.id for d in p.datasets], key="mf_figds")
            cols = list(p.dataset(ds).columns)
            if len(cols) >= 2:
                xc = st.selectbox("x column", cols, key="mf_figx")
                yc = st.selectbox("y column", cols, index=1, key="mf_figy")
                if st.button("Link figure"):
                    _apply(fixes.set_figure_source, fig_id, ds, xc, yc, message=f"Figure {fig_id} linked to {ds}.")


def _trace_panel(ctx: Context) -> None:
    issues = ctx.audit.issues()
    if not issues:
        st.success("No open issues to trace.")
        return
    labels = [f"[{f.status.value}] {f.check_id} {f.object_id}: {f.message[:70]}" for f in issues]
    repeated = {label for label in labels if labels.count(label) > 1}  # two findings can start with the same words
    idx = st.selectbox("Select an issue to trace", range(len(issues)),
                       format_func=lambda i: labels[i] + (f"  (issue {i + 1})" if labels[i] in repeated else ""))
    f = issues[idx]
    st.session_state.viewed_trace = True
    st.markdown(f"{badge(f.status.value)} &nbsp; **{f.check_id} {f.code}** on `{f.object_id}` ({f.object_kind})", unsafe_allow_html=True)
    st.write(f.message)
    if f.remediation:
        st.markdown(f"**Suggested action:** {f.remediation}")
    if f.related_ids:
        st.markdown("**Related records:** " + ", ".join(f.related_ids))
    if f.object_id in ctx.graph:
        claims = [n for n in nx.ancestors(ctx.graph, f.object_id) if ctx.graph.nodes[n]["kind"] == "Claim"]
        if ctx.graph.nodes[f.object_id]["kind"] == "Claim":
            claims.append(f.object_id)
        if claims:
            st.markdown("**Claims affected and the chain that leads to this record**")
            for cid in sorted(set(claims)):
                try:
                    path = nx.shortest_path(ctx.graph, cid, f.object_id)
                except nx.NetworkXNoPath:
                    continue
                st.code(" -> ".join(path), language=None)
        else:
            st.caption("No claim depends on this record.")
    if f.details:
        with st.expander("Technical details"):
            st.json(json.loads(json.dumps(f.details, default=str)))


def consistency_audit(ctx: Context) -> None:
    st.header("Consistency Audit")
    if not need_project(ctx):
        return
    synthetic_banner(ctx)
    disclaimer()
    base = st.session_state.baseline
    cols = st.columns(5)
    cols[0].markdown(f"Overall<br>{badge(ctx.audit.overall.value)}", unsafe_allow_html=True)
    for col, s in zip(cols[1:], STATUS_ORDER):
        delta = None
        if base is not None:
            diff = ctx.audit.counts.get(s, 0) - base["counts"].get(s, 0)
            delta = f"{diff:+d} since load" if diff else None
        col.metric(s, ctx.audit.counts.get(s, 0), delta=delta, delta_color="off")
    st.caption(f"Audit fingerprint {ctx.audit.fingerprint[:16]}..., {len(ctx.audit.findings)} checks in {ctx.audit.duration_s * 1000:.0f} ms. "
               "The audit runs again whenever an input changes.")
    if st.button("Re-run audit now"):
        flash(f"Audit re-run. Fingerprint {ctx.audit.fingerprint[:16]}... (identical inputs give an identical fingerprint).", "info")
        st.rerun()
    st.subheader("Claims")
    show_table(claim_status_rows(ctx), status_cols=("Claim status", "Numerical check"), column_config=CLAIM_COLUMNS)
    st.subheader("Findings")
    f1, f2 = st.columns(2)
    statuses = f1.multiselect("Status", STATUS_ORDER, default=["FAIL", "NOT_VERIFIED", "WARNING"])
    kinds = sorted({f.object_kind for f in ctx.audit.findings})
    kind_sel = f2.multiselect("Object kind", kinds, default=kinds)
    df = findings_df(ctx)
    df = df[df["Status"].isin(statuses) & df["Kind"].isin(kind_sel)]
    df = df.sort_values("Status", key=lambda s: s.map({k: i for i, k in enumerate(STATUS_ORDER)}), kind="stable")
    show_table(df.drop(columns=["Kind"]), status_cols=("Status",), height=min(480, 38 * (len(df) + 1) + 4),
               column_config={"Status": st.column_config.TextColumn(width="small"), "Category": st.column_config.TextColumn(width="medium"),
                              "Check": st.column_config.TextColumn(width="medium"), "Object": st.column_config.TextColumn(width="small"),
                              "Message": st.column_config.TextColumn(width="large"),
                              "Suggested action": st.column_config.TextColumn(width="large")})
    st.caption("Long messages are cut off in the table. The trace panel below shows one issue in full.")
    st.subheader("Trace an issue to its source")
    _trace_panel(ctx)
    st.subheader("Correct the inputs")
    tg, tm = st.tabs(["Guided corrections", "Manual corrections"])
    with tg:
        _guided_panel(ctx)
    with tm:
        _manual_panel(ctx)
        st.caption("Parameter values and units are edited on the Numerical Verification page.")


# --------------------------------------------------------------------------- Export

def _mark_exported() -> None:
    st.session_state.exported = True


def export_report(ctx: Context) -> None:
    st.header("Export Report")
    if not need_project(ctx):
        return
    synthetic_banner(ctx)
    report = build_report(ctx.project, ctx.audit)
    md, js, htm = to_markdown(report), to_json(report), to_html(report)
    stem = f"researchforge_{ctx.project.project_id}_{ctx.audit.fingerprint[:8]}"
    st.markdown(f"Overall status {badge(report['summary']['overall_status'])} &nbsp; Fingerprint `{ctx.audit.fingerprint[:16]}...`", unsafe_allow_html=True)
    st.caption("The report records inputs, file hashes, theory, parameters, computations, all checks, issues, unfinished verifications, "
               "input edits and software versions. It is built from the audit that is currently on screen.")
    c1, c2, c3 = st.columns(3)
    c1.download_button("Download Markdown", md.encode("utf-8"), f"{stem}.md", "text/markdown", on_click=_mark_exported, width="stretch")
    c2.download_button("Download JSON", js.encode("utf-8"), f"{stem}.json", "application/json", on_click=_mark_exported, width="stretch")
    c3.download_button("Download HTML", htm.encode("utf-8"), f"{stem}.html", "text/html", on_click=_mark_exported, width="stretch")
    t1, t2 = st.tabs(["Markdown preview", "JSON preview"])
    with t1:
        st.caption("Preview shortens file hashes to 16 characters so the table fits. The downloads contain the full SHA-256 values.")
        st.markdown(to_markdown(report, preview=True))
    with t2:
        st.code(js[:20000] + ("\n... (truncated in preview)" if len(js) > 20000 else ""), language="json")


PAGE_FUNCS = {
    "Overview": overview,
    "Evidence Graph": evidence_graph,
    "Numerical Verification": numerical_verification,
    "Data Explorer": data_explorer,
    "Consistency Audit": consistency_audit,
    "Export Report": export_report,
}
