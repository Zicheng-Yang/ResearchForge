"""Reproducibility report: Markdown, JSON and HTML."""
from __future__ import annotations

import dataclasses
import html
import json
import platform
import sys
from datetime import datetime, timezone
from importlib import metadata

from . import APP_NAME, PASS_DISCLAIMER, SYNTHETIC_LABEL, __version__
from .auditor import AuditResult
from .graph import build_graph
from .labels import category
from .models import Project, Status

_PACKAGES = ("streamlit", "pandas", "numpy", "scipy", "pint", "plotly", "networkx")


def _versions() -> dict[str, str]:
    out = {"python": sys.version.split()[0], "platform": platform.platform(), "researchforge": __version__}
    for name in _PACKAGES:
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = "not installed"
    return out


def build_report(project: Project, audit: AuditResult) -> dict:
    graph = build_graph(project, audit)
    claims = []
    for cl in project.claims:
        vr = audit.verification_for(cl.id)
        claims.append({
            "id": cl.id,
            "text": cl.text,
            "status": graph.nodes[cl.id]["status"].value if cl.id in graph else "NOT_VERIFIED",
            "evidence_ids": [str(e) for e in cl.evidence_ids],
            "verification": vr.to_dict() if vr else None,
        })
    def as_dict(f):
        d = f.to_dict()
        d["category"] = category(f.code)
        return d

    issues = [as_dict(f) for f in audit.issues()]
    not_verified = [as_dict(f) for f in audit.findings if f.status == Status.NOT_VERIFIED]
    claim_status = {c["id"]: c["status"] for c in claims}
    # The status of a computation is the numerical check only. The status of its claim is stored next to it.
    computations = [{**v.to_dict(), "claim_status": claim_status.get(v.claim_id, "NOT_VERIFIED")} for v in audit.verifications]
    return {
        "report_format": "researchforge-report/1",
        "tool": {"name": APP_NAME, "version": __version__},
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "audit_started_utc": audit.started_utc,
        "audit_duration_s": round(audit.duration_s, 4),
        "software": _versions(),
        "project": {
            "id": project.project_id,
            "title": project.title,
            "description": project.description,
            "synthetic": project.synthetic,
            "label": SYNTHETIC_LABEL if project.synthetic else "",
            "manifest_content_sha256": audit.input_hash,
        },
        "summary": {"overall_status": audit.overall.value, "counts": audit.counts, "fingerprint": audit.fingerprint},
        "disclaimer": PASS_DISCLAIMER,
        "inputs": {
            "files": audit.file_info,
            "datasets": [dataclasses.asdict(d) for d in project.datasets],
        },
        "theory": [dataclasses.asdict(e) for e in project.equations],
        "parameters": [dataclasses.asdict(p) for p in project.parameters],
        "boundary_conditions": [dataclasses.asdict(b) for b in project.boundary_conditions],
        "computations": computations,
        "claims": claims,
        "checks": [as_dict(f) for f in audit.findings],
        "issues": issues,
        "unfinished_verifications": not_verified,
        "input_edit_log": list(project.change_log),
    }


def to_json(report: dict) -> str:
    return json.dumps(report, indent=2, ensure_ascii=False, default=str) + "\n"


def _cell(text) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:.6g}"
    return str(v)


def to_markdown(report: dict, preview: bool = False) -> str:
    """Markdown report. With preview=True the 64-character hashes in the file table are shortened so the table fits on screen.
    Downloads always use the full hashes (preview=False)."""
    def h(value) -> str:
        text = str(value)
        return text[:16] + "..." if preview and len(text) == 64 else text

    L: list[str] = []
    p, s, sw = report["project"], report["summary"], report["software"]
    L.append(f"# {report['tool']['name']} reproducibility report: {p['id']}")
    L.append("")
    if p["synthetic"]:
        L.append(f"**{SYNTHETIC_LABEL}.** This project contains no real measurements.")
        L.append("")
    L.append(f"> {report['disclaimer']}")
    L.append("")
    L.append(f"**Overall status: {s['overall_status']}**  ")
    L.append("Counts: " + ", ".join(f"{k} {v}" for k, v in s["counts"].items()) + "  ")
    L.append(f"Audit fingerprint (SHA-256 of findings and metrics): `{s['fingerprint']}`")
    L.append("")
    L.append("## 1. Run information")
    L.append("")
    L.append(f"- Report generated (UTC): {report['generated_utc']}")
    L.append(f"- Audit started (UTC): {report['audit_started_utc']}, duration {report['audit_duration_s']} s")
    L.append(f"- Software: {report['tool']['name']} {report['tool']['version']}, Python {sw['python']} on {sw['platform']}")
    L.append("- Packages: " + ", ".join(f"{k} {v}" for k, v in sw.items() if k not in ("python", "platform", "researchforge")))
    L.append(f"- Project: {p['title']}")
    L.append(f"- Manifest content SHA-256 (canonical JSON): `{p['manifest_content_sha256']}`")
    L.append("")
    L.append("## 2. Input sources and file identity")
    L.append("")
    L.append("| Dataset | Path | Exists | Size (bytes) | Pinned SHA-256 | Actual SHA-256 | Hash status |")
    L.append("|---|---|---|---|---|---|---|")
    for f in report["inputs"]["files"]:
        L.append(f"| {_cell(f['dataset_id'])} | {_cell(f['path'])} | {f['exists']} | {_fmt(f['size_bytes'])} | "
                 f"`{_cell(h(f['declared_sha256'] or '-'))}` | `{_cell(h(f['actual_sha256'] or '-'))}` | {f['hash_status']} |")
    L.append("")
    L.append("## 3. Theory and parameters used")
    L.append("")
    for e in report["theory"]:
        L.append(f"### {e['id']}: {e['name']}")
        L.append(f"- Expression: `{e['output_symbol']} = {e['expression']}` ({e['output_unit']})")
        L.append("- Symbols: " + "; ".join(f"{x['symbol']} [{x['unit']}] ({x['role']}) {x['meaning']}" for x in e["symbols"]))
        L.append("- Assumptions: " + ("; ".join(e["assumptions"]) or "none recorded"))
        L.append(f"- Validity: {e['validity_note'] or 'not stated'}")
        L.append("- Valid boundary condition types: " + (", ".join(e["valid_bc_types"]) or "not restricted"))
        L.append("")
    L.append("| Parameter | Symbol | Value | Unit | Expected dimension of | Source |")
    L.append("|---|---|---|---|---|---|")
    for q in report["parameters"]:
        L.append(f"| {_cell(q['id'])} | {_cell(q['symbol'])} | {_fmt(q['value'])} | {_cell(q['unit'])} | {_cell(q['expected_unit'] or '-')} | {_cell(q['source'])} |")
    L.append("")
    L.append("| Boundary condition | Type | Description |")
    L.append("|---|---|---|")
    for b in report["boundary_conditions"]:
        L.append(f"| {_cell(b['id'])} | {_cell(b['bc_type'])} | {_cell(b['description'])} |")
    L.append("")
    L.append("## 4. Computations executed")
    L.append("")
    L.append("The status of a computation is its numerical check only (do the recomputed numbers meet the tolerance). "
             "The status of its claim also depends on the evidence, data files, parameters and boundary conditions; it is given next to it and in section 5.")
    L.append("")
    if not report["computations"]:
        L.append("No computation was executed.")
    for c in report["computations"]:
        claim_status = c.get("claim_status") or next((x["status"] for x in report["claims"] if x["id"] == c["claim_id"]), "NOT_VERIFIED")
        L.append(f"### {c['id']} ({c['type']}), claim {c['claim_id']}: numerical check {c['status']}, claim status {claim_status}")
        L.append(f"- {c['message']}")
        m = c["metrics"]
        keys = [k for k in m if not isinstance(m[k], dict)]
        L.append("- Metrics: " + ", ".join(f"{k} = {_fmt(m[k])}" for k in keys))
        L.append(f"- Metric tested: {c['metric']}, tolerance {c['tolerance']}")
        if c["status"] == "PASS" and claim_status != "PASS":
            L.append(f"- The numerical check passed, but the claim is {claim_status}: other checks on its evidence, data files, "
                     "parameters or boundary conditions are open (sections 5 and 6).")
        L.append("")
    L.append("## 5. Claims")
    L.append("")
    L.append("| Claim | Claim status | Evidence | Text |")
    L.append("|---|---|---|---|")
    for c in report["claims"]:
        L.append(f"| {c['id']} | {c['status']} | {_cell(', '.join(c['evidence_ids']) or 'NONE')} | {_cell(c['text'])} |")
    L.append("")
    L.append("## 6. Issues found")
    L.append("")
    if not report["issues"]:
        L.append("No issues. All executed checks passed.")
    else:
        L.append("| Status | Category | Check | Object | Finding | Suggested action |")
        L.append("|---|---|---|---|---|---|")
        for f in report["issues"]:
            L.append(f"| {f['status']} | {_cell(f['category'])} | {f['check_id']} {f['code']} | {_cell(f['object_id'])} | {_cell(f['message'])} | {_cell(f['remediation'])} |")
    L.append("")
    L.append("## 7. Verification not completed")
    L.append("")
    if not report["unfinished_verifications"]:
        L.append("None. Every claim had an executable verification. This does not mean the underlying science is complete.")
    else:
        for f in report["unfinished_verifications"]:
            L.append(f"- {f['object_id']}: {f['message']}")
    L.append("")
    L.append("## 8. All checks executed")
    L.append("")
    L.append("| Status | Check | Object | Message |")
    L.append("|---|---|---|---|")
    for f in report["checks"]:
        L.append(f"| {f['status']} | {f['check_id']} | {_cell(f['object_id'])} | {_cell(f['message'])} |")
    L.append("")
    L.append("## 9. Input edit log")
    L.append("")
    if report["input_edit_log"]:
        L.extend(f"{i}. {entry}" for i, entry in enumerate(report["input_edit_log"], 1))
    else:
        L.append("No inputs were edited in this session.")
    L.append("")
    L.append("---")
    L.append(f"{report['disclaimer']}")
    return "\n".join(L) + "\n"


def to_html(report: dict) -> str:
    md = to_markdown(report)
    body = []
    in_table = False
    for line in md.splitlines():
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if set("".join(cells)) <= set("-: "):
                continue
            if not in_table:
                body.append("<table>")
                in_table = True
                tag = "th"
            else:
                tag = "td"
            body.append("<tr>" + "".join(f"<{tag}>{html.escape(c)}</{tag}>" for c in cells) + "</tr>")
            continue
        if in_table:
            body.append("</table>")
            in_table = False
        if line.startswith("### "):
            body.append(f"<h3>{html.escape(line[4:])}</h3>")
        elif line.startswith("## "):
            body.append(f"<h2>{html.escape(line[3:])}</h2>")
        elif line.startswith("# "):
            body.append(f"<h1>{html.escape(line[2:])}</h1>")
        elif line.startswith("- "):
            body.append(f"<p>&bull; {html.escape(line[2:])}</p>")
        elif line.strip():
            body.append(f"<p>{html.escape(line)}</p>")
    if in_table:
        body.append("</table>")
    style = ("body{font-family:Segoe UI,Arial,sans-serif;max-width:1100px;margin:2em auto;color:#1B2733}"
             "table{border-collapse:collapse;width:100%;margin:1em 0;font-size:0.9em}"
             "th,td{border:1px solid #c8d1da;padding:4px 8px;text-align:left;vertical-align:top}"
             "th{background:#eef3f7}code{background:#eef3f7}")
    return f"<!doctype html><html><head><meta charset='utf-8'><title>ResearchForge report</title><style>{style}</style></head><body>{''.join(body)}</body></html>"
