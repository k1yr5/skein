"""Graph export formats: JSON, Mermaid flowchart, and Graphviz DOT."""

from __future__ import annotations

import json
from collections import Counter
from typing import Any, Dict, List, Optional, Sequence, Set

from .errors import QueryError
from .model import EDGE_COLORS, KIND_COLORS, KINDS

EXPORT_KIND_PRIORITY = {
    "class": 0,
    "function": 0,
    "method": 0,
    "struct": 0,
    "trait": 0,
    "module": 1,
    "doc": 2,
    "file": 3,
}


def pick_nodes(
    nodes: Sequence[Dict[str, Any]],
    edges: Sequence[Dict[str, Any]],
    limit: Optional[int],
) -> List[Dict[str, Any]]:
    """Select up to ``limit`` nodes, preferring connected symbols over containers."""
    ordered = sorted(
        nodes,
        key=lambda node: (
            EXPORT_KIND_PRIORITY.get(node["kind"], 9),
            node["file"],
            node["line_start"],
            node["qualified_name"],
            node["id"],
        ),
    )
    if not limit or limit <= 0 or len(ordered) <= limit:
        return list(ordered)
    resolved_degree: Counter = Counter()
    for edge in edges:
        if edge.get("dst") is not None:
            resolved_degree[edge["src"]] += 1
            resolved_degree[edge["dst"]] += 1
    ordered_for_limit = sorted(
        ordered,
        key=lambda node: (
            EXPORT_KIND_PRIORITY.get(node["kind"], 9),
            -resolved_degree.get(node["id"], 0),
            node["file"],
            node["line_start"],
            node["qualified_name"],
            node["id"],
        ),
    )
    return ordered_for_limit[:limit]


def export_json(graph) -> str:
    """Full deterministic JSON export."""
    payload = {
        "format": "skein-graph",
        "schema_version": graph.meta.get("schema_version"),
        "skein_version": graph.meta.get("skein_version"),
        "last_indexed_at": graph.meta.get("last_indexed_at"),
        "stats": {
            "files": len(graph.files),
            "nodes": len(graph.nodes),
            "edges": len(graph.edges),
            "nodes_by_kind": graph.stats.get("nodes_by_kind", {}),
            "edges_by_kind": graph.stats.get("edges_by_kind", {}),
            "edges_by_resolution": graph.stats.get("edges_by_resolution", {}),
        },
        "files": [
            {
                "path": row["path"],
                "lang": row["lang"],
                "line_count": row["line_count"],
                "hash": row["hash"],
                "node_count": row["node_count"],
                "edge_count": row["edge_count"],
                "error": row.get("error"),
            }
            for row in graph.files
        ],
        "nodes": graph.nodes,
        "edges": graph.edges,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _selected_graph(graph, limit: Optional[int]):
    chosen = pick_nodes(graph.nodes, graph.edges, limit)
    chosen_ids: Set[str] = {node["id"] for node in chosen}
    # Display/export nodes sorted by file, line, kind, qualified name for readability.
    chosen.sort(
        key=lambda node: (
            node["file"],
            node["line_start"],
            KINDS.index(node["kind"]) if node["kind"] in KINDS else 99,
            node["qualified_name"],
            node["id"],
        )
    )
    edges = [
        edge
        for edge in graph.edges
        if edge.get("dst") is not None
        and edge["src"] in chosen_ids
        and edge["dst"] in chosen_ids
    ]
    truncated = len(chosen_ids) < len(graph.nodes)
    return chosen, chosen_ids, edges, truncated


def export_mermaid(graph, limit: Optional[int] = None) -> str:
    nodes, chosen_ids, edges, truncated = _selected_graph(graph, limit)
    nodes_by_id = {node["id"]: node for node in nodes}
    lines: List[str] = []
    header = (
        f"%% skein graph: {len(nodes)} nodes, {len(edges)} edges"
        + (f" (limited to {limit} nodes; graph has {len(graph.nodes)})" if truncated else "")
    )
    lines.append(header)
    lines.append("flowchart LR")

    def esc(text: str) -> str:
        return (
            str(text)
            .replace("&", "&amp;")
            .replace('"', "&quot;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )

    for node in nodes:
        label = (
            f"<b>{esc(node['name'])}</b><br/>"
            f"{esc(node['qualified_name'])}<br/>"
            f"{esc(node['kind'])} · {esc(node['file'])}:{node['line_start']}"
        )
        lines.append(f'  {node["id"]}["{label}"]:::{node["kind"]}')
    for edge in edges:
        src = nodes_by_id.get(edge["src"])
        dst = nodes_by_id.get(edge["dst"])
        if src is None or dst is None:
            continue
        label = edge["kind"]
        if edge["resolution"] == "name_match":
            label += " (name_match)"
        lines.append(f'  {src["id"]} -->|{label}| {dst["id"]}')
    for kind in KINDS:
        color = KIND_COLORS[kind]
        lines.append(
            f"  classDef {kind} fill:{color},stroke:#0f172a,stroke-width:1px,color:#0f172a;"
        )
    return "\n".join(lines) + "\n"


def export_dot(graph, limit: Optional[int] = None) -> str:
    nodes, chosen_ids, edges, truncated = _selected_graph(graph, limit)
    nodes_by_id = {node["id"]: node for node in nodes}

    def esc(text: str) -> str:
        return (
            str(text)
            .replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("\n", "\\n")
        )

    lines: List[str] = ["digraph skein {"]
    if truncated:
        lines.append(f"  // limited to {limit} nodes; graph has {len(graph.nodes)} nodes")
    lines.extend(
        [
            '  graph [rankdir=LR, bgcolor="#0f172a", fontname="Helvetica", pad="0.35"];',
            '  node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=10, '
            'color="#334155", fontcolor="#e2e8f0", penwidth=1.2];',
            '  edge [fontname="Helvetica", fontsize=8, color="#64748b", fontcolor="#94a3b8", arrowsize=0.7];',
        ]
    )
    for node in nodes:
        label = (
            esc(node["name"])
            + "\\n"
            + esc(node["qualified_name"])
            + "\\n"
            + esc(f"{node['kind']} · {node['file']}:{node['line_start']}")
        )
        lines.append(
            f'  "{node["id"]}" [label="{label}", fillcolor="{KIND_COLORS.get(node["kind"], "#64748b")}"];'
        )
    for edge in edges:
        if edge["src"] not in nodes_by_id or edge["dst"] not in nodes_by_id:
            continue
        label = edge["kind"]
        if edge["resolution"] == "name_match":
            label += " (name_match)"
        color = EDGE_COLORS.get(edge["kind"], "#64748b")
        lines.append(
            f'  "{edge["src"]}" -> "{edge["dst"]}" [label="{esc(label)}", color="{color}", fontcolor="{color}"];'
        )
    lines.append("}")
    return "\n".join(lines) + "\n"


def export_graph(graph, fmt: str, limit: Optional[int] = None) -> str:
    normalized = (fmt or "json").lower()
    if normalized == "json":
        return export_json(graph)
    if normalized == "mermaid":
        return export_mermaid(graph, limit)
    if normalized == "dot":
        return export_dot(graph, limit)
    raise QueryError(f"Unsupported export format '{fmt}'. Choose json, mermaid, or dot.")
