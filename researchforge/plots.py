"""Plotly figure builders. All figures are generated from the arrays passed in."""
from __future__ import annotations

import networkx as nx
import numpy as np
import plotly.graph_objects as go

from .graph import layout
from .models import Status

STATUS_COLORS = {
    "PASS": "#2E7D32",
    "WARNING": "#B26A00",
    "FAIL": "#C62828",
    "NOT_VERIFIED": "#546E7A",
}
INK = "#1B2733"
ACCENT = "#0B5C8E"
GRID = "#DDE3E9"
UNTRUSTED = "#B26A00"  # data of a file whose pinned SHA-256 does not match (or is missing)

KIND_SYMBOL = {
    "Claim": "square",
    "Evidence": "circle",
    "Verification Result": "cross",
    "Dataset": "diamond",
    "Equation": "triangle-up",
    "Parameter": "hexagon",
    "Boundary Condition": "pentagon",
    "Figure": "star",
    "Missing": "x",
}


def _axis(label: str, unit: str) -> str:
    return f"{label} [{unit}]" if unit else label


def _base_layout(fig: go.Figure, title: str, x_title: str, y_title: str, height: int = 420) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, font=dict(size=15, color=INK)),
        template="plotly_white",
        height=height,
        margin=dict(l=60, r=20, t=50, b=50),
        font=dict(family="Segoe UI, Arial, sans-serif", size=12, color=INK),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        hovermode="closest",
    )
    fig.update_xaxes(title_text=x_title, gridcolor=GRID, zeroline=False, showline=True, linecolor=INK, mirror=True)
    fig.update_yaxes(title_text=y_title, gridcolor=GRID, zeroline=False, showline=True, linecolor=INK, mirror=True)
    return fig


def _note(source_note: str) -> str:
    safe = str(source_note).replace("<", "(").replace(">", ")").replace("%", "pct")
    return f"<br>source: {safe}" if safe else ""


def raw_curve(x, y, x_label: str, x_unit: str, y_label: str, y_unit: str, title: str = "Raw data", source_note: str = "",
              data_color: str = ACCENT, rows=None) -> go.Figure:
    """Raw data curve. Each point's hover text names its data row and the source note (file, hash status).
    `rows` gives the data row of every point; by default the points are the data rows in order."""
    fig = go.Figure()
    row_numbers = np.arange(1, len(x) + 1) if rows is None else np.asarray(rows)
    fig.add_trace(go.Scatter(
        x=x, y=y, mode="lines+markers", name=f"{y_label} (data)", marker=dict(size=7, color=data_color),
        line=dict(color=data_color, width=1), customdata=row_numbers,
        hovertemplate=f"{x_label}=%{{x:.5g}} {x_unit}<br>{y_label}=%{{y:.5g}} {y_unit}<br>data row %{{customdata}}{_note(source_note)}<extra>data</extra>"))
    return _base_layout(fig, title, _axis(x_label, x_unit), _axis(y_label, y_unit))


def data_vs_model(series: dict, title: str, pred_name: str = "Theory", source_note: str = "", data_color: str = ACCENT) -> go.Figure:
    """Observed points and a predicted curve from a VerificationResult.series dict.
    `series["rows"]` (optional) gives the data row of every point when rows were dropped before plotting."""
    x = np.asarray(series["x"], dtype=float)
    order = np.argsort(x)
    rows = np.asarray(series["rows"], dtype=int) if series.get("rows") else np.arange(1, x.size + 1)
    xu, yu = series.get("x_unit", ""), series.get("y_unit", "")
    xl, yl = series.get("x_label", "x"), series.get("y_label", "y")
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=x[order], y=np.asarray(series["y_obs"], dtype=float)[order], mode="markers", name="Data",
        marker=dict(size=8, color=data_color), customdata=rows[order],
        hovertemplate=f"{xl}=%{{x:.5g}} {xu}<br>{yl}=%{{y:.5g}} {yu}<br>data row %{{customdata}}{_note(source_note)}<extra>data</extra>"))
    fig.add_trace(go.Scatter(
        x=x[order], y=np.asarray(series["y_pred"], dtype=float)[order], mode="lines", name=pred_name,
        line=dict(color="#C2410C", width=2),
        hovertemplate=f"{xl}=%{{x:.5g}} {xu}<br>{pred_name}=%{{y:.5g}} {yu}<extra>{pred_name}</extra>"))
    return _base_layout(fig, title, _axis(xl, xu), _axis(yl, yu))


def residuals(series: dict, title: str = "Residuals (data minus prediction)") -> go.Figure:
    x = np.asarray(series["x"], dtype=float)
    order = np.argsort(x)
    r = np.asarray(series["residual"], dtype=float)[order]
    xu, yu = series.get("x_unit", ""), series.get("y_unit", "")
    xl, yl = series.get("x_label", "x"), series.get("y_label", "y")
    fig = go.Figure()
    fig.add_trace(go.Bar(x=x[order], y=r, name="Residual", marker_color=ACCENT,
                         hovertemplate=f"{xl}=%{{x:.5g}} {xu}<br>residual=%{{y:.4g}} {yu}<extra>residual</extra>"))
    fig.add_hline(y=0, line_color=INK, line_width=1)
    return _base_layout(fig, title, _axis(xl, xu), _axis("residual of " + yl, yu), height=320)


def status_graph(graph: nx.DiGraph, highlight: str | None = None) -> go.Figure:
    pos = layout(graph)
    ex, ey = [], []
    for a, b in graph.edges():
        ex += [pos[a][0], pos[b][0], None]
        ey += [pos[a][1], pos[b][1], None]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=ex, y=ey, mode="lines", line=dict(color="#9AA7B4", width=1), hoverinfo="skip", showlegend=False))
    for status in Status:
        nodes = [n for n, d in graph.nodes(data=True) if d["status"] == status]
        if not nodes:
            continue
        hover = []
        for n in nodes:
            d = graph.nodes[n]
            deps = ", ".join(graph.successors(n)) or "none"
            # the status of a verification result is the numerical check only; it is not the status of the claim
            what = "Numerical check" if d["kind"] == "Verification Result" else "Status"
            hover.append(f"<b>{n}</b> ({d['kind']})<br>{what}: {status.value}<br>{str(d['label'])[:90]}<br>Depends on: {deps}")
        fig.add_trace(go.Scatter(
            x=[pos[n][0] for n in nodes], y=[pos[n][1] for n in nodes], mode="markers+text", name=status.value,
            text=[n if len(n) <= 14 else n[:13] + "..." for n in nodes], textposition="middle right", textfont=dict(size=10),
            marker=dict(size=[24 if n == highlight else 16 for n in nodes], color=STATUS_COLORS[status.value],
                        symbol=[KIND_SYMBOL.get(graph.nodes[n]["kind"], "circle") for n in nodes],
                        line=dict(color=INK, width=[3 if n == highlight else 1 for n in nodes])),
            hovertext=hover, hoverinfo="text"))
    fig.update_layout(
        template="plotly_white", height=560, margin=dict(l=10, r=10, t=30, b=10), font=dict(family="Segoe UI, Arial", size=12, color=INK),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="right", x=1, title_text="Status"),
        xaxis=dict(visible=False, range=[-0.2, 5.0]), yaxis=dict(visible=False, range=[-1.15, 1.15]), hovermode="closest")
    layer_names = {0: "Claims", 1: "Evidence / Results", 2: "Figures / Equations", 3: "Datasets / Parameters", 4: "Boundary conditions"}
    for layer, name in layer_names.items():
        fig.add_annotation(x=layer, y=1.12, text=f"<b>{name}</b>", showarrow=False, font=dict(size=11, color="#546E7A"), xanchor="left")
    return fig
