"""Evidence graph built with NetworkX. Edges point from a record to the records it depends on."""
from __future__ import annotations

import networkx as nx

from .auditor import AuditResult
from .models import Project, Status, worst_status
from .verification import vr_id

LAYER = {
    "Claim": 0,
    "Evidence": 1,
    "Verification Result": 1,
    "Figure": 2,
    "Equation": 2,
    "Dataset": 3,
    "Parameter": 3,
    "Boundary Condition": 4,
    "Missing": 4,
}

_EVIDENCE_COLLECTION = {"dataset": "datasets", "equation": "equations", "figure": "figures", "parameter": "parameters"}


def _label(obj) -> str:
    return getattr(obj, "text", None) or getattr(obj, "title", None) or getattr(obj, "name", None) or getattr(obj, "description", "") or ""


def build_graph(project: Project, audit: AuditResult) -> nx.DiGraph:
    g = nx.DiGraph()
    own: dict[str, Status] = {}
    for f in audit.findings:
        own[f.object_id] = worst_status([own[f.object_id], f.status]) if f.object_id in own else f.status

    def add_node(node_id: str, kind: str, label: str, source: str = "", status: Status | None = None):
        if node_id in g:
            return
        g.add_node(node_id, kind=kind, label=label, source=source, own_status=status or own.get(node_id, Status.NOT_VERIFIED))

    for kind, obj_id, obj in project.all_objects():
        add_node(obj_id, kind, _label(obj), getattr(obj, "source", ""))
    for vr in audit.verifications:
        add_node(vr.id, "Verification Result", vr.message, "computed by ResearchForge", vr.status)

    def add_edge(src: str, dst: str, relation: str, dst_kind: str = "Missing"):
        if dst not in g:
            add_node(f"MISSING:{dst}", "Missing", f"'{dst}' does not exist", "", Status.FAIL)
            dst = f"MISSING:{dst}"
        if src in g:
            g.add_edge(src, dst, relation=relation)

    for cl in project.claims:
        for e in cl.evidence_ids:
            add_edge(cl.id, e, "supported_by")
        if cl.verification is not None and audit.verification_for(cl.id) is not None:
            g.add_edge(cl.id, vr_id(cl.id), relation="verified_by")
            v = cl.verification
            for eq_id in (v.equation_id, v.expected_equation_id):
                if eq_id:
                    add_edge(vr_id(cl.id), eq_id, "uses_equation")
            if v.dataset_id:
                add_edge(vr_id(cl.id), v.dataset_id, "uses_data")
    for ev in project.evidence:
        coll = _EVIDENCE_COLLECTION.get(ev.kind)
        if coll and ev.ref_id:
            add_edge(ev.id, ev.ref_id, "cites")
    for eq in project.equations:
        for s in eq.symbols:
            if s.role == "variable":
                continue
            for p in project.parameter_by_symbol(s.symbol):
                add_edge(eq.id, p.id, "uses_parameter")
    for ds in project.datasets:
        if ds.bc_id:
            add_edge(ds.id, ds.bc_id, "acquired_under")
    for fig in project.figures:
        if fig.dataset_id:
            add_edge(fig.id, fig.dataset_id, "plots")
        if fig.equation_id:
            add_edge(fig.id, fig.equation_id, "overlays")

    # effective status: own status, plus for claims the worst status of everything they depend on
    for n, data in g.nodes(data=True):
        status = data["own_status"]
        if data["kind"] == "Claim":
            deps = [g.nodes[d]["own_status"] for d in nx.descendants(g, n)]
            status = worst_status([status, *deps])
        data["status"] = status
    return g


def missing_evidence_claims(project: Project) -> list[str]:
    return [c.id for c in project.claims if not c.evidence_ids]


def broken_chains(graph: nx.DiGraph) -> list[dict]:
    """Missing targets and the claims that rely on them."""
    out = []
    for n, data in graph.nodes(data=True):
        if data["kind"] != "Missing":
            continue
        dependents = sorted(nx.ancestors(graph, n))
        out.append({
            "missing": n.replace("MISSING:", "", 1),
            "referenced_by": sorted(graph.predecessors(n)),
            "claims_affected": [d for d in dependents if graph.nodes[d]["kind"] == "Claim"],
        })
    return out


def trace_paths(graph: nx.DiGraph, claim_id: str) -> list[list[str]]:
    """All dependency paths from a claim to its leaf records."""
    if claim_id not in graph:
        return []
    leaves = [n for n in nx.descendants(graph, claim_id) if graph.out_degree(n) == 0]
    paths: list[list[str]] = []
    for leaf in sorted(leaves):
        paths.extend(nx.all_simple_paths(graph, claim_id, leaf))
    if not paths:
        paths = [[claim_id]]
    return paths


def layout(graph: nx.DiGraph) -> dict[str, tuple[float, float]]:
    """Layered left-to-right positions: claims left, supporting records right."""
    layers: dict[int, list[str]] = {}
    for n, data in graph.nodes(data=True):
        layer = LAYER.get(data["kind"], 3)
        layers.setdefault(layer, []).append(n)
    pos: dict[str, tuple[float, float]] = {}
    for layer, nodes in layers.items():
        nodes = sorted(nodes)
        count = len(nodes)
        for i, n in enumerate(nodes):
            y = 0.0 if count == 1 else 1.0 - 2.0 * i / (count - 1)
            pos[n] = (float(layer), y)
    return pos


def status_counts(graph: nx.DiGraph) -> dict[str, int]:
    counts = {s.value: 0 for s in Status}
    for _, data in graph.nodes(data=True):
        counts[data["status"].value] += 1
    return counts
