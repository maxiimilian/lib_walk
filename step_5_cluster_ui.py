"""Step 5: Interactive clustering UI. Pick a facet, tune the distance threshold live, and save the clusters.

Papers are clustered hierarchically in step 4's 15-D UMAP space and drawn on its 2-D UMAP.
Run it, then open http://localhost:8050 (from another machine: ssh -L 8050:localhost:8050 <host>,
or set CLUSTER_UI_HOST to the Tailscale address).
"""

import base64
from collections import Counter
from functools import lru_cache
import io
import json
import math
import os
from pathlib import Path
import textwrap

from dash import Dash, Input, Output, Patch, State, ctx, dash_table, dcc, html
import numpy as np
from PIL import Image
import plotly.express as px
from plotly.colors import hex_to_rgb
import plotly.graph_objects as go
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.ndimage import gaussian_filter

from step_4_embed import FACETS as ALL_FACETS, OUTPUT_DIR as EMBED_DIR, PAPERS_PATH, facet_text

OUTPUT_DIR = Path("data/6_clusters")
# e.g. CLUSTER_UI_HOST=$(tailscale ip -4) to reach the UI over Tailscale
HOST = os.environ.get("CLUSTER_UI_HOST", "127.0.0.1")
PORT = int(os.environ.get("CLUSTER_UI_PORT", "8050"))

FACET_NAMES = {
    "goal": "Goal", "method": "Method", "datasets": "Datasets", "data_and_regime": "Data & regime",
    "findings": "Findings",
}
# Vocabulary facets from step 2 that label the clusters of each summary facet.
FACET_TERMS = {
    "goal": ("goals",),
    "method": ("methods",),
    "datasets": ("data_regimes",),
    "data_and_regime": ("data_regimes",),
    "findings": ("goals", "methods", "data_regimes"),
}
LINKAGES = ("ward", "average", "complete", "single")
DEFAULT_CLUSTERS = 20  # Initial threshold, and the reset point after switching linkage
DEFAULT_MIN_SIZE = 5   # Clusters with fewer papers are drawn grey as unclustered
TOP_TERMS = 6
NOISE_COLOR = "#c8c8c8"
PALETTE = px.colors.qualitative.Dark24 + px.colors.qualitative.Light24
# Cluster shading behind the points: smoothed point density per cluster on a grid.
SHADE_GRID = 300      # Pixels per side
SHADE_SIGMA = 0.015   # Smoothing radius as a fraction of the plot width
SHADE_LEVEL = 0.25    # Shade where density exceeds this fraction of a lone point's peak
SHADE_ALPHA = 0.3

papers = json.loads(PAPERS_PATH.read_text(encoding="utf-8"))
# Step 4 skips facets that too few papers have.
FACETS = [f for f in ALL_FACETS if (EMBED_DIR / f"{f}.npz").exists()]
DATA = {}
for facet in FACETS:
    npz = np.load(EMBED_DIR / f"{facet}.npz")
    DATA[facet] = {"ids": npz["ids"].tolist(), "cluster_space": npz["cluster_space"], "plot_space": npz["plot_space"]}

# Canonical vocabulary terms per paper and their document frequency, for cluster labels.
TERMS = {
    facet: [{t for vf in FACET_TERMS[facet] for t in papers[i]["terms"][vf]} for i in DATA[facet]["ids"]]
    for facet in FACETS
}
DOC_FREQ = {facet: Counter(t for s in TERMS[facet] for t in s) for facet in FACETS}


@lru_cache
def get_linkage(facet: str, method: str) -> np.ndarray:
    return linkage(DATA[facet]["cluster_space"], method=method)


def default_threshold(facet: str, method: str) -> float:
    """Threshold that cuts the tree into about DEFAULT_CLUSTERS clusters, fewer for small libraries."""
    heights = np.sort(get_linkage(facet, method)[:, 2])
    n_clusters = max(2, min(DEFAULT_CLUSTERS, (len(heights) + 1) // 10))
    return float(heights[max(len(heights) - n_clusters, 0)])


def cluster(facet: str, method: str, threshold: float, min_size: int) -> np.ndarray:
    """Labels 0, 1, ... by decreasing size; papers in clusters smaller than min_size get -1."""
    raw = fcluster(get_linkage(facet, method), t=threshold, criterion="distance")
    rank = {c: i for i, (c, n) in enumerate(Counter(raw).most_common()) if n >= min_size}
    return np.array([rank.get(c, -1) for c in raw])


def top_terms(facet: str, members: np.ndarray) -> str:
    """Terms frequent in the cluster but rare overall (count x inverse document frequency)."""
    counts = Counter(t for i in members for t in TERMS[facet][i])
    n = len(TERMS[facet])
    best = sorted(counts, key=lambda t: -counts[t] * math.log(n / DOC_FREQ[facet][t]))[:TOP_TERMS]
    return ", ".join(f"{t} ({counts[t]})" for t in best)


def colors(labels: np.ndarray) -> list[str]:
    return [PALETTE[k % len(PALETTE)] if k >= 0 else NOISE_COLOR for k in labels]


def wrap(text: str) -> str:
    return "<br>".join(textwrap.wrap(text, 90))


def byline(p: dict) -> str:
    """'Smith, Jones et al. (2021)' from the Zotero metadata."""
    authors = p.get("authors") or []
    names = ", ".join(authors[:2]) + (" et al." if len(authors) > 2 else "")
    year = f" ({p['year']})" if p.get("year") else ""
    return (names + year).strip() or p.get("item_type", "")


@lru_cache
def hover_text(facet: str) -> tuple[str, ...]:
    return tuple(
        f"<b>{wrap(papers[i]['title'])}</b><br>{byline(papers[i])}<br><br>{wrap(facet_text(papers[i], facet))}"
        for i in DATA[facet]["ids"]
    )


def label_trace(facet: str, labels: np.ndarray) -> go.Scatter:
    """Cluster numbers at the cluster centers, matching the table."""
    xy = DATA[facet]["plot_space"]
    ks = sorted(set(labels.tolist()) - {-1})
    centers = np.array([xy[labels == k].mean(axis=0) for k in ks]).reshape(-1, 2)
    return go.Scatter(
        x=centers[:, 0], y=centers[:, 1], text=[str(k) for k in ks], mode="text",
        textfont={"size": 14, "color": "black"}, hoverinfo="skip",
    )


@lru_cache
def plot_extent(facet: str) -> tuple[float, float, float, float]:
    """Bounds of the 2-D layout with a margin, so the shading around edge points is not cut off."""
    xy = DATA[facet]["plot_space"]
    lo, hi = xy.min(axis=0), xy.max(axis=0)
    pad = 0.05 * (hi - lo)
    return lo[0] - pad[0], hi[0] + pad[0], lo[1] - pad[1], hi[1] + pad[1]


def shading_image(facet: str, labels: np.ndarray) -> list[dict]:
    """Translucent region per cluster, as a layout image behind the points.

    Each grid cell takes the color of the cluster with the highest smoothed point density there,
    so neighboring clusters split the space between them instead of overlapping.
    """
    ks = sorted(set(labels.tolist()) - {-1})
    if not ks:
        return []
    xy = DATA[facet]["plot_space"]
    x0, x1, y0, y1 = plot_extent(facet)
    sigma = SHADE_SIGMA * SHADE_GRID
    density = np.empty((len(ks), SHADE_GRID, SHADE_GRID), dtype=np.float32)
    for j, k in enumerate(ks):
        pts = xy[labels == k]
        counts, _, _ = np.histogram2d(pts[:, 1], pts[:, 0], bins=SHADE_GRID, range=[[y0, y1], [x0, x1]])
        density[j] = gaussian_filter(counts, sigma)
    # A lone point smoothed with a normalized Gaussian peaks at 1 / (2 pi sigma^2).
    shaded = density.max(axis=0) > SHADE_LEVEL / (2 * np.pi * sigma**2)
    rgb = np.array([hex_to_rgb(PALETTE[k % len(PALETTE)]) for k in ks], dtype=np.uint8)
    rgba = np.zeros((SHADE_GRID, SHADE_GRID, 4), dtype=np.uint8)
    rgba[..., :3] = rgb[density.argmax(axis=0)]
    rgba[..., 3] = shaded * round(255 * SHADE_ALPHA)
    png = io.BytesIO()
    Image.fromarray(np.flipud(rgba)).save(png, format="PNG")  # image rows run top to bottom
    return [{
        "source": "data:image/png;base64," + base64.b64encode(png.getvalue()).decode(),
        "xref": "x", "yref": "y", "x": x0, "y": y1, "sizex": x1 - x0, "sizey": y1 - y0,
        "xanchor": "left", "yanchor": "top", "sizing": "stretch", "layer": "below",
    }]


def scatter_figure(facet: str, labels: np.ndarray) -> go.Figure:
    xy = DATA[facet]["plot_space"]
    fig = go.Figure([
        go.Scattergl(
            x=xy[:, 0], y=xy[:, 1], mode="markers",
            marker={"color": colors(labels), "size": 7, "line": {"width": 0.6, "color": "white"}},
            customdata=DATA[facet]["ids"], hovertext=hover_text(facet), hoverinfo="text",
        ),
        label_trace(facet, labels),
    ])
    fig.update_layout(
        margin={"l": 0, "r": 0, "t": 0, "b": 0}, showlegend=False, plot_bgcolor="white",
        xaxis={"visible": False}, yaxis={"visible": False, "scaleanchor": "x"},
        hoverlabel={"align": "left"}, uirevision=facet, images=shading_image(facet, labels),
    )
    return fig


def threshold_range(facet: str, method: str) -> tuple[float, float]:
    """Span of the log-scaled slider: from about n/2 clusters (below, mostly singletons) to one cluster."""
    heights = get_linkage(facet, method)[:, 2]
    hi = float(heights.max())
    return max(float(np.median(heights)), hi / 1e4), hi


def threshold_marks(lo: float, hi: float) -> dict[float, str]:
    """Slider marks at 1, 2, 5 x 10^k, placed on the log scale."""
    marks = {}
    for k in range(math.floor(math.log10(lo)), math.ceil(math.log10(hi)) + 1):
        for m in (1, 2, 5):
            if lo <= (v := m * 10**k) <= hi:
                marks[math.log10(v)] = f"{v:g}"
    return marks


def curve_figure(facet: str, method: str, threshold: float) -> go.Figure:
    """Number of clusters per threshold: the cut points of the dendrogram."""
    heights = np.sort(get_linkage(facet, method)[:, 2])
    n_clusters = len(heights) - np.arange(len(heights))  # just above each merge distance
    keep = heights > 0  # log axis
    fig = go.Figure(go.Scatter(
        x=heights[keep], y=n_clusters[keep], mode="lines", line_shape="hv",
        hovertemplate="threshold %{x:.3g}: %{y} clusters<extra></extra>",
    ))
    fig.add_vline(threshold, line_color="red")
    fig.update_layout(
        height=200, margin={"l": 45, "r": 10, "t": 10, "b": 35}, plot_bgcolor="white",
        xaxis={"title": "distance threshold (click to set)", "type": "log", "gridcolor": "#eee",
               "range": [math.log10(v) for v in threshold_range(facet, method)]},
        yaxis={"title": "clusters", "type": "log", "gridcolor": "#eee"},
    )
    return fig


LABEL = {"fontWeight": 600, "marginTop": "14px", "display": "block"}
app = Dash(__name__, title="Paper clusters")
app.layout = html.Div(
    style={"display": "flex", "fontFamily": "system-ui, sans-serif", "fontSize": "14px", "height": "100vh"},
    children=[
        html.Div(
            style={"width": "380px", "padding": "12px 16px", "overflowY": "auto", "borderRight": "1px solid #ddd"},
            children=[
                html.Label("Facet", style=LABEL),
                dcc.RadioItems(
                    id="facet", value=FACETS[0], inline=True, inputStyle={"marginRight": "4px"},
                    labelStyle={"marginRight": "12px"},
                    options=[{"label": FACET_NAMES[f], "value": f} for f in FACETS],
                ),
                html.Label("Linkage", style=LABEL),
                dcc.Dropdown(id="linkage", value="ward", clearable=False, options=list(LINKAGES)),
                html.Label("Distance threshold", id="threshold-label", style=LABEL),
                # Log scale: merge distances span orders of magnitude, most of the action is at the low end.
                dcc.Slider(
                    id="log-threshold", min=0, max=1, step=0.001, value=None, marks=None, updatemode="drag",
                    allow_direct_input=False,
                ),
                html.Label("Minimum cluster size", style=LABEL),
                dcc.Slider(
                    id="min-size", min=1, max=30, step=1, value=DEFAULT_MIN_SIZE, marks=None, updatemode="drag"
                ),
                dcc.Store(id="drawn-facet"),
                html.Div(id="summary", style={"marginTop": "14px"}),
                dcc.Graph(id="curve", config={"displayModeBar": False}),
                html.Button("Save clusters", id="save", style={"marginTop": "8px"}),
                html.Div(id="save-status", style={"marginTop": "6px", "color": "#555"}),
                html.Div(id="details", style={"marginTop": "16px", "borderTop": "1px solid #ddd", "paddingTop": "8px"}),
            ],
        ),
        html.Div(
            style={"flex": 1, "display": "flex", "flexDirection": "column", "minWidth": 0},
            children=[
                dcc.Graph(id="scatter", style={"height": "62vh"}, config={"scrollZoom": True}),
                html.Div(
                    style={"flex": 1, "overflowY": "auto", "padding": "0 12px 12px"},
                    children=dash_table.DataTable(
                        id="table",
                        columns=[{"name": c, "id": c} for c in ("Cluster", "Papers", "Distinctive terms")],
                        sort_action="native",
                        style_cell={"textAlign": "left", "fontFamily": "system-ui, sans-serif", "fontSize": "13px",
                                    "whiteSpace": "normal", "padding": "4px 8px"},
                        style_header={"fontWeight": 600},
                    ),
                ),
            ],
        ),
    ],
)


@app.callback(
    Output("log-threshold", "min"),
    Output("log-threshold", "max"),
    Output("log-threshold", "marks"),
    Output("log-threshold", "value"),
    Input("facet", "value"),
    Input("linkage", "value"),
    Input("curve", "clickData"),
    State("log-threshold", "value"),
)
def update_slider(facet, method, curve_click, log_threshold):
    lo, hi = threshold_range(facet, method)
    if ctx.triggered_id == "curve" and curve_click:
        threshold = curve_click["points"][0]["x"]
    # Thresholds of different linkages are not comparable, so a new linkage starts over.
    elif log_threshold is None or ctx.triggered_id == "linkage":
        threshold = default_threshold(facet, method)
    else:
        threshold = 10**log_threshold
    log_lo, log_hi = math.log10(lo), math.log10(hi)
    return log_lo, log_hi, threshold_marks(lo, hi), min(max(math.log10(threshold), log_lo), log_hi)


@app.callback(
    Output("scatter", "figure"),
    Output("curve", "figure"),
    Output("table", "data"),
    Output("table", "style_data_conditional"),
    Output("summary", "children"),
    Output("threshold-label", "children"),
    Output("drawn-facet", "data"),
    Input("facet", "value"),
    Input("linkage", "value"),
    Input("log-threshold", "value"),
    Input("min-size", "value"),
    State("drawn-facet", "data"),
)
def update_view(facet, method, log_threshold, min_size, drawn_facet):
    threshold = default_threshold(facet, method) if log_threshold is None else 10**log_threshold
    labels = cluster(facet, method, threshold, min_size)

    # While the points stay the same, only recolor them; resending all hover texts would lag.
    if facet == drawn_facet:
        scatter = Patch()
        scatter["data"][0]["marker"]["color"] = colors(labels)
        scatter["data"][1] = label_trace(facet, labels).to_plotly_json()
        scatter["layout"]["images"] = shading_image(facet, labels)
    else:
        scatter = scatter_figure(facet, labels)

    ks = sorted(set(labels.tolist()) - {-1})
    rows = [
        {"Cluster": k, "Papers": int((labels == k).sum()), "Distinctive terms": top_terms(facet, np.flatnonzero(labels == k))}
        for k in ks
    ]
    styles = [
        {"if": {"filter_query": f"{{Cluster}} = {k}", "column_id": "Cluster"},
         "backgroundColor": PALETTE[k % len(PALETTE)], "color": "white", "fontWeight": 600}
        for k in ks
    ]
    n_noise = int((labels == -1).sum())
    summary = (
        f"{len(ks)} clusters with at least {min_size} papers, "
        f"{len(labels) - n_noise} of {len(labels)} papers clustered, {n_noise} unclustered (grey)."
    )
    label = f"Distance threshold: {threshold:.3g}"
    return scatter, curve_figure(facet, method, threshold), rows, styles, summary, label, facet


@app.callback(Output("details", "children"), Input("scatter", "clickData"), Input("facet", "value"))
def show_details(click, facet):
    if not click or "customdata" not in click["points"][0]:
        return html.I("Click a point to see its summary.")
    paper_id = click["points"][0]["customdata"]
    p = papers[paper_id]
    sections = []
    for f in ALL_FACETS:
        style = {"fontWeight": 600} if f == facet else {}
        text = facet_text(p, f) or "—"
        sections += [html.Div(FACET_NAMES[f], style={**LABEL, "marginTop": "8px"}), html.Div(text, style=style)]
    terms = "; ".join(t for vf in ("goals", "methods", "data_regimes") for t in p["terms"][vf])
    links = [html.A("Open in Zotero", href=f"zotero://select/library/items/{p['zotero_key']}")]
    if p.get("doi"):
        links += [" · ", html.A("DOI", href=f"https://doi.org/{p['doi']}", target="_blank")]
    return [
        html.Div(p["title"], style={"fontWeight": 700, "fontSize": "15px"}),
        html.Div(" · ".join(filter(None, [byline(p), p.get("venue"), p.get("item_type")])), style={"color": "#555"}),
        html.Div(links),
        *sections,
        html.Div("Vocabulary terms", style={**LABEL, "marginTop": "8px"}),
        html.Div(terms, style={"color": "#555"}),
    ]


@app.callback(
    Output("save-status", "children"),
    Input("save", "n_clicks"),
    State("facet", "value"),
    State("linkage", "value"),
    State("log-threshold", "value"),
    State("min-size", "value"),
    prevent_initial_call=True,
)
def save_clusters(_, facet, method, log_threshold, min_size):
    threshold = 10**log_threshold
    labels = cluster(facet, method, threshold, min_size)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / f"{facet}.json"
    record = {
        "facet": facet, "linkage": method, "threshold": threshold, "min_size": min_size,
        "clusters": dict(zip(DATA[facet]["ids"], labels.tolist())),
    }
    path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return f"Saved {len(set(labels.tolist()) - {-1})} clusters to {path}"


if __name__ == "__main__":
    app.run(host=HOST, port=PORT, debug=False)
