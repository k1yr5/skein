"""Single-file interactive HTML graph viewer (no CDN, no dependencies)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Set

from . import __version__
from .export import pick_nodes
from .model import KINDS
from .queries import Graph


def build_viz_data(graph: Graph, limit: int = 1500) -> Dict[str, Any]:
    """Build the compact JSON payload embedded into the viewer HTML."""
    total_nodes = len(graph.nodes)
    total_edges = len(graph.edges)
    limited = pick_nodes(graph.nodes, graph.edges, limit) if limit and limit > 0 else list(graph.nodes)
    truncated = len(limited) < total_nodes
    limited.sort(
        key=lambda node: (
            node["file"],
            node["line_start"],
            KINDS.index(node["kind"]) if node["kind"] in KINDS else 99,
            node["qualified_name"],
            node["id"],
        )
    )
    chosen_ids: Set[str] = {node["id"] for node in limited}
    resolved_edges = [
        edge
        for edge in graph.edges
        if edge.get("dst") is not None
        and edge["src"] in chosen_ids
        and edge["dst"] in chosen_ids
    ]
    degree: Dict[str, int] = {node_id: 0 for node_id in chosen_ids}
    for edge in resolved_edges:
        degree[edge["src"]] += 1
        degree[edge["dst"]] += 1

    nodes_payload: List[Dict[str, Any]] = []
    for node in limited:
        entry = dict(node)
        entry["degree"] = degree.get(node["id"], 0)
        nodes_payload.append(entry)

    unresolved_payload = [
        {
            "src": edge["src"],
            "kind": edge["kind"],
            "target": edge.get("target") or "?",
            "file": edge["file"],
            "line": edge["line"],
            "resolution": edge["resolution"],
        }
        for edge in graph.edges
        if edge.get("dst") is None and edge["src"] in chosen_ids
    ]
    unresolved_payload.sort(
        key=lambda item: (item["file"], item["line"], item["kind"], item["target"], item["src"])
    )
    kinds_present = sorted(
        {node["kind"] for node in nodes_payload},
        key=lambda kind: KINDS.index(kind) if kind in KINDS else 99,
    )
    return {
        "nodes": nodes_payload,
        "edges": resolved_edges,
        "unresolved": unresolved_payload,
        "meta": {
            "total_nodes": total_nodes,
            "total_edges": total_edges,
            "shown_nodes": len(nodes_payload),
            "shown_edges": len(resolved_edges),
            "truncated": truncated,
            "limit": limit,
            "last_indexed_at": graph.meta.get("last_indexed_at"),
            "kinds": kinds_present,
        },
    }


def _embed_json(data: Dict[str, Any]) -> str:
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    # Prevent a literal </script> sequence or HTML-significant characters in embedded data.
    return (
        raw.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>skein · code graph viewer</title>
<style>
  :root {
    --bg: #070b14;
    --panel: #0d1424;
    --panel-2: #111a2e;
    --line: #1e293b;
    --line-2: #26344d;
    --text: #e2e8f0;
    --muted: #8fa3bf;
    --faint: #64748b;
    --accent: #34d399;
    --accent-2: #38bdf8;
    --warn: #fbbf24;
    --danger: #fb7185;
    --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;
    --sans: Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  }
  * { box-sizing: border-box; }
  html, body { height: 100%; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: var(--sans);
    font-size: 14px;
    overflow: hidden;
    -webkit-font-smoothing: antialiased;
  }
  button { font-family: inherit; color: inherit; }
  #app {
    display: grid;
    grid-template-rows: auto minmax(0, 1fr);
    grid-template-columns: minmax(0, 1fr) 390px;
    height: 100vh;
    width: 100vw;
  }
  /* ---------------------------------------------------------------- top bar */
  #topbar {
    grid-column: 1 / -1;
    display: flex;
    align-items: center;
    gap: 18px;
    padding: 12px 18px;
    background: linear-gradient(180deg, #0e1729 0%, #0b1220 100%);
    border-bottom: 1px solid var(--line);
    z-index: 20;
    min-height: 62px;
  }
  .brand { display: flex; align-items: center; gap: 11px; flex: 0 0 auto; }
  .brand svg { display: block; flex: 0 0 auto; }
  .brand-name { font-size: 20px; font-weight: 700; letter-spacing: -0.02em; line-height: 1; }
  .brand-name span { color: var(--accent); }
  .brand-tag { font-size: 11px; color: var(--muted); margin-top: 4px; white-space: nowrap; }
  .search-wrap { position: relative; flex: 1 1 320px; max-width: 620px; min-width: 200px; }
  #search {
    width: 100%;
    height: 38px;
    border: 1px solid var(--line-2);
    background: #080e1b;
    color: var(--text);
    border-radius: 10px;
    padding: 0 38px 0 36px;
    font-size: 14px;
    outline: none;
    transition: border-color .15s, box-shadow .15s;
  }
  #search::placeholder { color: var(--faint); }
  #search:focus { border-color: #3b82f6; box-shadow: 0 0 0 3px rgba(59, 130, 246, .18); }
  .search-icon {
    position: absolute; left: 12px; top: 50%; transform: translateY(-50%);
    color: var(--faint); pointer-events: none; display: flex;
  }
  .search-clear {
    position: absolute; right: 8px; top: 50%; transform: translateY(-50%);
    width: 24px; height: 24px; border: 0; border-radius: 6px; cursor: pointer;
    background: transparent; color: var(--muted); font-size: 16px; line-height: 1;
    display: none; align-items: center; justify-content: center;
  }
  .search-clear:hover { background: #1e293b; color: var(--text); }
  .search-clear.visible { display: flex; }
  #search-results {
    position: absolute; top: 44px; left: 0; right: 0; z-index: 50;
    background: #0c1526; border: 1px solid var(--line-2); border-radius: 12px;
    box-shadow: 0 18px 50px rgba(0, 0, 0, .55); overflow: hidden;
  }
  #search-results[hidden] { display: none; }
  .search-head {
    padding: 8px 12px; font-size: 11px; text-transform: uppercase; letter-spacing: .08em;
    color: var(--faint); border-bottom: 1px solid var(--line);
    display: flex; justify-content: space-between; gap: 10px;
  }
  .search-item {
    display: flex; align-items: center; gap: 9px; width: 100%; text-align: left;
    padding: 8px 12px; border: 0; background: transparent; cursor: pointer; border-bottom: 1px solid #131d31;
  }
  .search-item:last-child { border-bottom: 0; }
  .search-item:hover, .search-item.active { background: #142038; }
  .search-item .si-main { min-width: 0; flex: 1; }
  .search-item .si-name { font-weight: 600; font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .search-item .si-qn { font-family: var(--mono); font-size: 11px; color: var(--muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .search-item .si-kind { font-size: 10px; color: var(--faint); text-transform: uppercase; letter-spacing: .06em; flex: 0 0 auto; }
  .search-empty { padding: 14px 12px; color: var(--muted); font-size: 13px; }
  .top-stats { font-size: 12px; color: var(--muted); white-space: nowrap; flex: 0 0 auto; font-variant-numeric: tabular-nums; }
  .top-stats b { color: var(--text); font-weight: 600; }
  .top-actions { display: flex; gap: 8px; flex: 0 0 auto; }
  .btn {
    height: 34px; padding: 0 12px; border-radius: 9px; border: 1px solid var(--line-2);
    background: #101b31; color: var(--text); font-size: 12px; font-weight: 600; cursor: pointer;
    display: inline-flex; align-items: center; gap: 6px; white-space: nowrap;
    transition: background .15s, border-color .15s, transform .05s;
  }
  .btn:hover { background: #172542; border-color: #3a4c6f; }
  .btn:active { transform: translateY(1px); }
  .btn.primary { background: rgba(52, 211, 153, .12); border-color: rgba(52, 211, 153, .4); color: #6ee7b7; }
  .btn.primary:hover { background: rgba(52, 211, 153, .2); }
  /* ---------------------------------------------------------------- stage */
  #stage { grid-column: 1; grid-row: 2; position: relative; overflow: hidden; min-height: 0; min-width: 0; }
  #canvas { position: absolute; inset: 0; width: 100%; height: 100%; display: block; cursor: grab; touch-action: none; }
  #canvas.grabbing { cursor: grabbing; }
  #canvas.pointer { cursor: pointer; }
  #hint {
    position: absolute; left: 14px; bottom: 12px; pointer-events: none;
    background: rgba(8, 13, 25, .82); border: 1px solid var(--line); color: var(--muted);
    padding: 6px 10px; border-radius: 8px; font-size: 11px; letter-spacing: .01em;
    backdrop-filter: blur(6px);
  }
  #trunc-banner {
    position: absolute; left: 14px; top: 12px; right: 14px; pointer-events: none;
    display: none; justify-content: center;
  }
  #trunc-banner.visible { display: flex; }
  #trunc-banner span {
    background: rgba(120, 73, 15, .82); border: 1px solid rgba(251, 191, 36, .45); color: #fde68a;
    font-size: 12px; padding: 6px 12px; border-radius: 999px; backdrop-filter: blur(6px);
  }
  #tooltip {
    position: absolute; z-index: 30; pointer-events: none; max-width: 320px;
    background: rgba(8, 13, 25, .96); border: 1px solid var(--line-2); border-radius: 10px;
    padding: 9px 11px; box-shadow: 0 12px 36px rgba(0, 0, 0, .5); display: none;
  }
  #tooltip.visible { display: block; }
  #tooltip .tt-title { font-weight: 650; font-size: 13px; margin-bottom: 2px; }
  #tooltip .tt-qn { font-family: var(--mono); font-size: 11px; color: var(--muted); word-break: break-all; }
  #tooltip .tt-meta { margin-top: 5px; font-size: 11px; color: var(--faint); display: flex; gap: 7px; align-items: center; flex-wrap: wrap; }
  /* ---------------------------------------------------------------- side panel */
  #panel {
    grid-column: 2; grid-row: 2; background: var(--panel); border-left: 1px solid var(--line);
    overflow-y: auto; min-height: 0; padding: 16px 16px 28px;
    scrollbar-width: thin; scrollbar-color: #2a3b57 transparent;
  }
  #panel::-webkit-scrollbar { width: 8px; }
  #panel::-webkit-scrollbar-thumb { background: #26364f; border-radius: 8px; }
  .panel-section { margin-bottom: 18px; }
  .section-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 9px; }
  .section-head h2 {
    margin: 0; font-size: 11px; text-transform: uppercase; letter-spacing: .1em;
    color: var(--faint); font-weight: 700;
  }
  .link-btn { border: 0; background: transparent; color: var(--muted); cursor: pointer; font-size: 11px; padding: 2px 5px; border-radius: 5px; }
  .link-btn:hover { color: var(--text); background: #17233b; }
  #legend { display: flex; flex-wrap: wrap; gap: 7px; }
  .legend-item {
    display: inline-flex; align-items: center; gap: 7px; height: 30px; padding: 0 10px;
    background: #111b30; border: 1px solid var(--line-2); border-radius: 8px; cursor: pointer;
    font-size: 12px; font-weight: 550; transition: opacity .12s, border-color .12s, background .12s;
  }
  .legend-item:hover { border-color: #40557a; background: #15213a; }
  .legend-item .dot { width: 9px; height: 9px; border-radius: 50%; flex: 0 0 auto; box-shadow: 0 0 0 2px rgba(255,255,255,.06); }
  .legend-item .count { color: var(--faint); font-weight: 500; font-variant-numeric: tabular-nums; font-size: 11px; }
  .legend-item[aria-pressed="false"] { opacity: .36; border-style: dashed; }
  .legend-item[aria-pressed="false"] .dot { box-shadow: none; }
  .divider { height: 1px; background: var(--line); margin: 16px 0; }
  .chip {
    display: inline-flex; align-items: center; gap: 6px; height: 22px; padding: 0 8px;
    border-radius: 999px; font-size: 10.5px; font-weight: 650; letter-spacing: .02em;
    background: #16233c; border: 1px solid var(--line-2); color: var(--muted); white-space: nowrap;
  }
  .chip .dot { width: 7px; height: 7px; border-radius: 50%; }
  .chip.kind { color: var(--text); }
  .chip.res-exact { color: #6ee7b7; border-color: rgba(52, 211, 153, .35); background: rgba(52, 211, 153, .08); }
  .chip.res-name_match { color: #fcd34d; border-color: rgba(251, 191, 36, .38); background: rgba(251, 191, 36, .08); }
  .chip.res-unresolved { color: #fda4af; border-color: rgba(251, 113, 133, .35); background: rgba(251, 113, 133, .08); }
  .chip.k-calls { color: #6ee7b7; }
  .chip.k-imports { color: #7dd3fc; }
  .chip.k-inherits { color: #fcd34d; }
  .chip.k-references { color: #d8b4fe; }
  .chip.k-contains, .chip.k-defines { color: #94a3b8; }
  .node-title { display: flex; align-items: flex-start; gap: 9px; margin: 2px 0 4px; }
  .node-title h3 { margin: 0; font-size: 19px; line-height: 1.22; letter-spacing: -0.015em; word-break: break-word; }
  .node-qn { font-family: var(--mono); font-size: 12px; color: #a5b4fc; word-break: break-all; margin: 4px 0 10px; }
  .node-loc { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }
  .loc-text { font-family: var(--mono); font-size: 11.5px; color: var(--muted); background: #0a1120; border: 1px solid var(--line); border-radius: 7px; padding: 5px 8px; word-break: break-all; }
  .mini-btn { border: 1px solid var(--line-2); background: #101b31; color: var(--muted); border-radius: 7px; height: 26px; padding: 0 8px; font-size: 11px; cursor: pointer; font-weight: 600; }
  .mini-btn:hover { background: #172542; color: var(--text); }
  .meta-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-bottom: 14px; }
  .meta-cell { background: #0a1120; border: 1px solid var(--line); border-radius: 9px; padding: 8px 9px; min-width: 0; }
  .meta-cell .mc-label { font-size: 10px; color: var(--faint); text-transform: uppercase; letter-spacing: .07em; margin-bottom: 3px; }
  .meta-cell .mc-value { font-size: 12.5px; font-weight: 650; color: var(--text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .edge-group { margin-bottom: 12px; }
  .edge-group-title { display: flex; align-items: center; gap: 7px; font-size: 11px; font-weight: 700; color: var(--muted); margin: 11px 0 6px; text-transform: uppercase; letter-spacing: .07em; }
  .edge-group-title .line { flex: 1; height: 1px; background: var(--line); }
  .edge-list { display: flex; flex-direction: column; gap: 5px; }
  .edge-row {
    display: flex; flex-direction: column; gap: 4px; width: 100%; text-align: left;
    padding: 7px 9px; border-radius: 8px; border: 1px solid var(--line); background: #0a1120;
    cursor: pointer; transition: border-color .12s, background .12s;
  }
  .edge-row:hover:not(:disabled) { background: #111d33; border-color: #3a4e70; }
  .edge-row:disabled { cursor: default; opacity: .9; }
  .edge-row-top { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
  .edge-row-name { font-weight: 600; font-size: 12.5px; color: var(--text); overflow-wrap: anywhere; }
  .edge-row-meta { font-family: var(--mono); font-size: 10.5px; color: var(--faint); overflow-wrap: anywhere; }
  .empty-note { color: var(--faint); font-size: 12px; font-style: italic; padding: 2px 0 4px; }
  .intro p { color: var(--muted); font-size: 12.5px; line-height: 1.55; margin: 0 0 10px; }
  .intro kbd {
    display: inline-block; font-family: var(--mono); font-size: 10.5px; padding: 1px 5px;
    border: 1px solid var(--line-2); border-bottom-width: 2px; border-radius: 4px; background: #111b30; color: var(--text);
  }
  .top-list { display: flex; flex-direction: column; gap: 5px; }
  .top-row {
    display: flex; align-items: center; gap: 8px; width: 100%; padding: 6px 8px; border-radius: 8px;
    border: 1px solid transparent; background: transparent; cursor: pointer; text-align: left;
  }
  .top-row:hover { background: #111d33; border-color: var(--line); }
  .top-row .tr-name { flex: 1; min-width: 0; font-size: 12.5px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .top-row .tr-deg { font-size: 11px; color: var(--faint); font-variant-numeric: tabular-nums; }
  .about-note { font-size: 11.5px; color: var(--faint); line-height: 1.55; }
  .about-note code { font-family: var(--mono); color: var(--muted); }
  .edge-legend { display: flex; flex-wrap: wrap; gap: 10px 12px; margin-top: 8px; font-size: 11px; color: var(--muted); }
  .edge-legend span { display: inline-flex; align-items: center; gap: 6px; }
  .edge-legend i { display: inline-block; width: 18px; height: 0; border-top: 2px solid; }
  @media (max-width: 1120px) {
    #app { grid-template-columns: minmax(0, 1fr) 340px; }
    .brand-tag { display: none; }
  }
  @media (max-width: 900px) {
    #app { grid-template-columns: 1fr; grid-template-rows: auto minmax(240px, 1fr) 40vh; }
    #stage { grid-column: 1; grid-row: 2; }
    #panel { grid-column: 1; grid-row: 3; border-left: 0; border-top: 1px solid var(--line); }
    #topbar { flex-wrap: wrap; gap: 10px 12px; padding: 10px 12px; }
    .search-wrap { order: 3; flex-basis: 100%; max-width: none; }
    .top-stats { margin-left: auto; }
    #hint { display: none; }
  }
</style>
</head>
<body>
<div id="app">
  <header id="topbar">
    <div class="brand" aria-label="skein">
      <svg width="30" height="30" viewBox="0 0 32 32" fill="none" aria-hidden="true">
        <rect x="1" y="1" width="30" height="30" rx="9" fill="#0f1c33" stroke="#24344f"/>
        <path d="M9 21c4.5 0 4.5-10 9-10s4.5 10 9 10" stroke="#34d399" stroke-width="2.2" stroke-linecap="round"/>
        <path d="M9 11c4.5 0 4.5 10 9 10s4.5-10 9-10" stroke="#38bdf8" stroke-width="2.2" stroke-linecap="round" opacity=".9"/>
        <circle cx="9" cy="21" r="2.1" fill="#34d399"/>
        <circle cx="23" cy="21" r="2.1" fill="#34d399"/>
        <circle cx="9" cy="11" r="2.1" fill="#38bdf8"/>
        <circle cx="23" cy="11" r="2.1" fill="#38bdf8"/>
      </svg>
      <div>
        <div class="brand-name">ske<span>in</span></div>
        <div class="brand-tag">Stop grepping. Start asking who calls this.</div>
      </div>
    </div>
    <div class="search-wrap">
      <span class="search-icon" aria-hidden="true">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5" stroke-linecap="round"/></svg>
      </span>
      <input id="search" type="text" autocomplete="off" spellcheck="false" aria-label="Search symbols" placeholder="Search symbols, files, qualified names…">
      <button id="search-clear" class="search-clear" type="button" aria-label="Clear search">×</button>
      <div id="search-results" hidden></div>
    </div>
    <div class="top-stats" id="stats"></div>
    <div class="top-actions">
      <button class="btn" id="btn-fit" type="button" title="Fit visible nodes in view">Fit</button>
      <button class="btn" id="btn-pause" type="button" title="Pause or resume the force layout">Pause</button>
      <button class="btn primary" id="btn-relayout" type="button" title="Re-seed positions and run the layout again">Relayout</button>
    </div>
  </header>

  <main id="stage">
    <canvas id="canvas" aria-label="Interactive code graph"></canvas>
    <div id="trunc-banner"><span id="trunc-text"></span></div>
    <div id="tooltip"></div>
    <div id="hint">Drag canvas to pan · Scroll to zoom · Drag a node to move it · Click a node to inspect</div>
  </main>

  <aside id="panel">
    <section class="panel-section">
      <div class="section-head">
        <h2>Kinds</h2>
        <div>
          <button class="link-btn" id="kinds-all" type="button">All</button>
          <button class="link-btn" id="kinds-none" type="button">None</button>
        </div>
      </div>
      <div id="legend" role="group" aria-label="Filter nodes by kind"></div>
    </section>
    <div class="divider"></div>
    <section id="details"></section>
    <div class="divider"></div>
    <section class="panel-section">
      <div class="section-head"><h2>Edge legend</h2></div>
      <div class="edge-legend">
        <span><i style="border-color:#34d399"></i>calls</span>
        <span><i style="border-color:#38bdf8;border-top-style:dashed"></i>imports</span>
        <span><i style="border-color:#f59e0b;border-top-style:dashed"></i>inherits</span>
        <span><i style="border-color:#c084fc;border-top-style:dotted"></i>references</span>
        <span><i style="border-color:#475569"></i>contains / defines</span>
      </div>
      <div class="about-note" style="margin-top:10px;">
        Every edge carries <code>file:line</code> and a resolution: <b>exact</b> (import/scope-qualified),
        <b>name_match</b> (unique or receiver-name match), or <b>unresolved</b> (external/ambiguous, not drawn as a line).
        No embeddings, no guesses presented as facts.
      </div>
    </section>
    <section class="panel-section">
      <div class="about-note" id="about"></div>
    </section>
  </aside>
</div>

<script id="skein-data" type="application/json">__SKEIN_DATA_JSON__</script>
<script>
(function () {
  'use strict';

  var DATA = JSON.parse(document.getElementById('skein-data').textContent);
  var KIND_COLORS = {
    file: '#64748b', module: '#38bdf8', class: '#f59e0b', function: '#34d399',
    method: '#a78bfa', struct: '#fb7185', trait: '#f472b6', doc: '#94a3b8'
  };
  var EDGE_COLORS = {
    contains: '#475569', defines: '#475569', imports: '#38bdf8',
    calls: '#34d399', inherits: '#f59e0b', references: '#c084fc'
  };
  var EDGE_ORDER = ['calls', 'imports', 'inherits', 'references', 'defines', 'contains'];
  var RES_ORDER = { exact: 0, name_match: 1, unresolved: 2 };

  // ------------------------------------------------------------------ state
  var nodes = DATA.nodes.map(function (n) {
    return Object.assign({}, n, { x: 0, y: 0, vx: 0, vy: 0, dragging: false, _w: 0 });
  });
  var edges = DATA.edges;
  var unresolved = DATA.unresolved || [];
  var N = nodes.length;
  var byId = new Map();
  nodes.forEach(function (n) { byId.set(n.id, n); });

  var outAll = new Map();
  var inAll = new Map();
  var neighbors = new Map();
  var unresolvedBySrc = new Map();
  function pushMap(map, key, value) {
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(value);
  }
  edges.forEach(function (e) {
    pushMap(outAll, e.src, e);
    pushMap(inAll, e.dst, e);
    if (!neighbors.has(e.src)) neighbors.set(e.src, new Set());
    if (!neighbors.has(e.dst)) neighbors.set(e.dst, new Set());
    neighbors.get(e.src).add(e.dst);
    neighbors.get(e.dst).add(e.src);
  });
  unresolved.forEach(function (u) { pushMap(unresolvedBySrc, u.src, u); });

  var kindsPresent = DATA.meta.kinds && DATA.meta.kinds.length ? DATA.meta.kinds.slice() : [];
  if (!kindsPresent.length) {
    var seenKind = new Set();
    nodes.forEach(function (n) { if (!seenKind.has(n.kind)) { seenKind.add(n.kind); kindsPresent.push(n.kind); } });
  }
  var kindCounts = {};
  nodes.forEach(function (n) { kindCounts[n.kind] = (kindCounts[n.kind] || 0) + 1; });
  var visibleKinds = new Set(kindsPresent);

  var selectedId = null;
  var hoverId = null;
  var searchQuery = '';
  var searchActive = false;
  var searchMatches = new Set();
  var searchTop = [];
  var searchResultCount = 0;

  // ------------------------------------------------------------------ DOM refs
  var stage = document.getElementById('stage');
  var canvas = document.getElementById('canvas');
  var ctx = canvas.getContext('2d');
  var panelDetails = document.getElementById('details');
  var legendEl = document.getElementById('legend');
  var statsEl = document.getElementById('stats');
  var tooltipEl = document.getElementById('tooltip');
  var truncBanner = document.getElementById('trunc-banner');
  var truncText = document.getElementById('trunc-text');
  var aboutEl = document.getElementById('about');
  var searchInput = document.getElementById('search');
  var searchClear = document.getElementById('search-clear');
  var searchResultsEl = document.getElementById('search-results');
  var btnFit = document.getElementById('btn-fit');
  var btnPause = document.getElementById('btn-pause');
  var btnRelayout = document.getElementById('btn-relayout');

  function esc(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function fmt(n) { return Number(n || 0).toLocaleString('en-US'); }

  // ------------------------------------------------------------------ header / legend / about
  var meta = DATA.meta;
  statsEl.innerHTML = '<b>' + fmt(meta.shown_nodes) + '</b> of <b>' + fmt(meta.total_nodes) +
    '</b> nodes · <b>' + fmt(meta.shown_edges) + '</b> edges';
  if (meta.truncated) {
    truncBanner.classList.add('visible');
    truncText.textContent = 'Showing ' + fmt(meta.shown_nodes) + ' of ' + fmt(meta.total_nodes) +
      ' nodes (viewer limit ' + fmt(meta.limit) + '). Re-run `skein viz --limit N` for more.';
  }
  aboutEl.innerHTML = 'Generated by <code>skein ' + esc(__SKEIN_VERSION__) + '</code>' +
    (meta.last_indexed_at ? ' · index from <code>' + esc(meta.last_indexed_at) + '</code>' : '') +
    '.<br>Self-contained HTML: no network, no CDN, no telemetry. The graph data is embedded in this file.';

  function buildLegend() {
    legendEl.innerHTML = '';
    kindsPresent.forEach(function (kind) {
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'legend-item';
      btn.dataset.kind = kind;
      btn.setAttribute('aria-pressed', 'true');
      var color = KIND_COLORS[kind] || '#94a3b8';
      btn.innerHTML = '<span class="dot" style="background:' + color + '"></span><span>' + esc(kind) +
        '</span><span class="count">' + fmt(kindCounts[kind] || 0) + '</span>';
      btn.addEventListener('click', function () { toggleKind(kind); });
      legendEl.appendChild(btn);
    });
  }
  function syncLegend() {
    Array.prototype.forEach.call(legendEl.children, function (btn) {
      btn.setAttribute('aria-pressed', visibleKinds.has(btn.dataset.kind) ? 'true' : 'false');
    });
  }
  function toggleKind(kind) {
    if (visibleKinds.has(kind)) visibleKinds.delete(kind); else visibleKinds.add(kind);
    if (selectedId && !visibleKinds.has(byId.get(selectedId).kind)) selectedId = null;
    if (hoverId && !visibleKinds.has(byId.get(hoverId).kind)) hoverId = null;
    syncLegend();
    updateSearch(true);
    renderDetails();
    scheduleDraw();
  }
  document.getElementById('kinds-all').addEventListener('click', function () {
    visibleKinds = new Set(kindsPresent);
    syncLegend(); updateSearch(true); scheduleDraw();
  });
  document.getElementById('kinds-none').addEventListener('click', function () {
    visibleKinds = new Set();
    selectedId = null; hoverId = null;
    syncLegend(); updateSearch(true); renderDetails(); scheduleDraw();
  });

  // ------------------------------------------------------------------ view transform
  var W = 0, H = 0, dpr = 1;
  var panX = 0, panY = 0, zoom = 1;
  var viewInitialized = false;

  function clamp(value, lo, hi) { return Math.max(lo, Math.min(hi, value)); }
  function screenPos(n) { return [n.x * zoom + W / 2 + panX, n.y * zoom + H / 2 + panY]; }
  function screenToWorld(sx, sy) { return [(sx - W / 2 - panX) / zoom, (sy - H / 2 - panY) / zoom]; }
  function baseRadius(n) {
    var structural = (n.kind === 'module' || n.kind === 'file' || n.kind === 'doc') ? -1.0 : 0;
    return Math.max(4.2, 5.2 + Math.min(8.5, Math.sqrt(n.degree || 0) * 2.05) + structural);
  }
  function screenRadius(n) { return baseRadius(n) * clamp(Math.sqrt(zoom), 0.78, 1.38); }

  function resize() {
    var rect = stage.getBoundingClientRect();
    W = Math.max(10, rect.width);
    H = Math.max(10, rect.height);
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
    canvas.style.width = W + 'px';
    canvas.style.height = H + 'px';
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (!viewInitialized) {
      viewInitialized = true;
      fitView(false);
    }
    scheduleDraw();
  }
  if (window.ResizeObserver) {
    new ResizeObserver(function () { resize(); }).observe(stage);
  } else {
    window.addEventListener('resize', resize);
  }

  function visibleNodes() {
    return nodes.filter(function (n) { return visibleKinds.has(n.kind); });
  }
  function fitView(animate) {
    var list = visibleNodes();
    if (!list.length) { zoom = 1; panX = 0; panY = 0; scheduleDraw(); return; }
    var minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    list.forEach(function (n) {
      if (n.x < minX) minX = n.x; if (n.x > maxX) maxX = n.x;
      if (n.y < minY) minY = n.y; if (n.y > maxY) maxY = n.y;
    });
    var bw = Math.max(40, maxX - minX), bh = Math.max(40, maxY - minY);
    var pad = W < 600 ? 34 : 76;
    var target = clamp(Math.min((W - pad * 2) / bw, (H - pad * 2) / bh), 0.1, 1.75);
    var cx = (minX + maxX) / 2, cy = (minY + maxY) / 2;
    zoom = target;
    panX = -cx * zoom;
    panY = -cy * zoom;
    scheduleDraw();
  }
  function focusNode(node) {
    needsAutoFit = false;
    zoom = clamp(Math.max(zoom, 1.05), 0.35, 2.4);
    panX = -node.x * zoom;
    panY = -node.y * zoom;
    scheduleDraw();
  }

  // ------------------------------------------------------------------ layout simulation
  var alpha = 1;
  var simTicks = 0;
  var simRunning = N > 0;
  var paused = false;
  var needsAutoFit = true;
  var simTicksMax = 270;
  var alphaMin = 0.004;
  var alphaDecay = 0.976;
  var REPULSION = 30000;
  var SPRING = 0.034;
  var GRAVITY = 0.0042;
  var DAMPING = 0.74;
  var THETA2 = 0.85 * 0.85;

  function seedPositions() {
    var groups = new Map();
    nodes.forEach(function (n) { pushMap(groups, n.kind, n); });
    var seed = 0x5eed1234;
    function rand() {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      return seed / 4294967296;
    }
    var kinds = Array.from(groups.keys()).sort();
    kinds.forEach(function (kind, ki) {
      var group = groups.get(kind);
      var baseAngle = (ki / Math.max(1, kinds.length)) * Math.PI * 2;
      group.forEach(function (n, i) {
        var ring = Math.sqrt((i + 0.5) / Math.max(1, group.length)) * (95 + Math.min(520, group.length * 8));
        var angle = baseAngle + i * 2.399963229728653;
        n.x = Math.cos(angle) * ring + (rand() - 0.5) * 14;
        n.y = Math.sin(angle) * ring + (rand() - 0.5) * 14;
        n.vx = 0; n.vy = 0;
      });
    });
  }

  function quadIndex(q, p) { return (p.y >= q.cy ? 2 : 0) + (p.x >= q.cx ? 1 : 0); }
  function makeQuad(cx, cy, size, depth) {
    return { cx: cx, cy: cy, size: size, depth: depth, mass: 0, comx: 0, comy: 0, point: null, bucket: null, children: null };
  }
  function quadInsert(q, p) {
    var m = q.mass + 1;
    q.comx = (q.comx * q.mass + p.x) / m;
    q.comy = (q.comy * q.mass + p.y) / m;
    q.mass = m;
    if (q.children) { quadInsert(q.children[quadIndex(q, p)], p); return; }
    if (!q.point) { q.point = p; return; }
    if (q.depth >= 18 || q.size < 0.02) {
      if (!q.bucket) q.bucket = [q.point];
      q.bucket.push(p);
      q.point = null;
      return;
    }
    var half = q.size / 2, qtr = half / 2;
    q.children = [
      makeQuad(q.cx - qtr, q.cy - qtr, half, q.depth + 1),
      makeQuad(q.cx + qtr, q.cy - qtr, half, q.depth + 1),
      makeQuad(q.cx - qtr, q.cy + qtr, half, q.depth + 1),
      makeQuad(q.cx + qtr, q.cy + qtr, half, q.depth + 1)
    ];
    var old = q.point; q.point = null;
    quadInsert(q.children[quadIndex(q, old)], old);
    quadInsert(q.children[quadIndex(q, p)], p);
  }
  function buildTree() {
    if (!N) return null;
    var minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (var i = 0; i < N; i++) {
      var n = nodes[i];
      if (n.x < minX) minX = n.x; if (n.x > maxX) maxX = n.x;
      if (n.y < minY) minY = n.y; if (n.y > maxY) maxY = n.y;
    }
    var size = Math.max(maxX - minX, maxY - minY, 1) * 1.02;
    var root = makeQuad((minX + maxX) / 2, (minY + maxY) / 2, size, 0);
    for (var j = 0; j < N; j++) quadInsert(root, nodes[j]);
    return root;
  }
  function addRepulsion(px, py, qx, qy, mass, fx, fy, idx) {
    var dx = px - qx, dy = py - qy;
    var d2 = dx * dx + dy * dy;
    if (d2 < 4) {
      var a = (idx + 1) * 2.399963229728653;
      dx += Math.cos(a) * 1.4; dy += Math.sin(a) * 1.4;
      d2 = dx * dx + dy * dy;
    }
    var inv = 1 / Math.sqrt(d2);
    var f = REPULSION * mass / d2;
    fx[idx] += dx * inv * f;
    fy[idx] += dy * inv * f;
  }
  function solveRepulsion(p, q, fx, fy, idx) {
    if (!q.mass) return;
    if (!q.children) {
      if (q.point && q.point !== p) addRepulsion(p.x, p.y, q.point.x, q.point.y, 1, fx, fy, idx);
      if (q.bucket) {
        for (var b = 0; b < q.bucket.length; b++) {
          if (q.bucket[b] !== p) addRepulsion(p.x, p.y, q.bucket[b].x, q.bucket[b].y, 1, fx, fy, idx);
        }
      }
      return;
    }
    var dx = p.x - q.comx, dy = p.y - q.comy;
    var d2 = dx * dx + dy * dy;
    if (q.size * q.size < THETA2 * d2) {
      addRepulsion(p.x, p.y, q.comx, q.comy, q.mass, fx, fy, idx);
      return;
    }
    for (var c = 0; c < 4; c++) solveRepulsion(p, q.children[c], fx, fy, idx);
  }

  var fxArr = new Float64Array(N);
  var fyArr = new Float64Array(N);
  var nodeIndex = new Map();
  nodes.forEach(function (n, idx) { nodeIndex.set(n.id, idx); });
  var edgeSprings = [];
  edges.forEach(function (e) {
    var ai = nodeIndex.get(e.src), bi = nodeIndex.get(e.dst);
    if (ai == null || bi == null) return;
    var rest = (e.kind === 'imports') ? 130 : ((e.kind === 'contains' || e.kind === 'defines') ? 66 : 98);
    var weight = (e.kind === 'contains' || e.kind === 'defines') ? 0.42 : 1.0;
    edgeSprings.push({ a: ai, b: bi, rest: rest, weight: weight });
  });

  function stepSim() {
    alpha *= alphaDecay;
    simTicks++;
    if (alpha < alphaMin || simTicks > simTicksMax || (!edgeSprings.length && N <= 1)) {
      alpha = 0;
      simRunning = false;
      if (needsAutoFit) { needsAutoFit = false; fitView(false); }
      return;
    }
    fxArr.fill(0); fyArr.fill(0);
    var tree = buildTree();
    for (var j = 0; j < N; j++) {
      var node = nodes[j];
      if (tree) solveRepulsion(node, tree, fxArr, fyArr, j);
    }
    for (var e = 0; e < edgeSprings.length; e++) {
      var sp = edgeSprings[e];
      var sa = nodes[sp.a], sb = nodes[sp.b];
      var dx = sb.x - sa.x, dy = sb.y - sa.y;
      var dist = Math.sqrt(dx * dx + dy * dy) || 0.01;
      var force = (dist - sp.rest) * SPRING * sp.weight;
      var ux = dx / dist, uy = dy / dist;
      fxArr[sp.a] += ux * force;
      fyArr[sp.a] += uy * force;
      fxArr[sp.b] -= ux * force;
      fyArr[sp.b] -= uy * force;
    }
    for (var m = 0; m < N; m++) {
      var n = nodes[m];
      if (n.dragging) { n.vx = 0; n.vy = 0; continue; }
      var fx = fxArr[m] - n.x * GRAVITY;
      var fy = fyArr[m] - n.y * GRAVITY;
      n.vx = (n.vx + fx * alpha) * DAMPING;
      n.vy = (n.vy + fy * alpha) * DAMPING;
      var speed = Math.sqrt(n.vx * n.vx + n.vy * n.vy);
      if (speed > 36) { n.vx = n.vx / speed * 36; n.vy = n.vy / speed * 36; }
      n.x += n.vx;
      n.y += n.vy;
    }
  }
  function reheat(level, resetTicks) {
    alpha = Math.max(alpha, level);
    if (resetTicks) simTicks = 0;
    else simTicks = Math.min(simTicks, 120);
    simRunning = true;
    if (!paused) scheduleFrame();
  }

  // ------------------------------------------------------------------ selection / details
  function findResolutionRank(r) { return RES_ORDER[r] != null ? RES_ORDER[r] : 9; }
  function edgeRowHtml(edge, other, isIncoming) {
    var otherNode = other ? byId.get(other.id) : null;
    var color = EDGE_COLORS[edge.kind] || '#94a3b8';
    var kindChip = '<span class="chip k-' + esc(edge.kind) + '">' + (isIncoming ? '← ' : '→ ') + esc(edge.kind) + '</span>';
    var resChip = '<span class="chip res-' + esc(edge.resolution) + '">' + esc(edge.resolution) + '</span>';
    var name;
    var kindName;
    if (otherNode) {
      name = esc(otherNode.name);
      kindName = esc(otherNode.kind);
    } else {
      name = esc(edge.target || '?');
      kindName = 'external';
    }
    var disabled = otherNode ? '' : ' disabled';
    var attrs = otherNode ? ' data-select="' + esc(otherNode.id) + '" data-focus="1"' : '';
    return '<button type="button" class="edge-row"' + attrs + disabled + '>' +
      '<span class="edge-row-top">' + kindChip + resChip +
      '<span class="edge-row-name">' + name + '</span>' +
      (otherNode ? '<span class="chip">' + kindName + '</span>' : '') + '</span>' +
      '<span class="edge-row-meta">' + esc(otherNode ? otherNode.qualified_name : (edge.target || '?')) +
      ' · ' + esc(edge.file) + ':' + esc(edge.line) + '</span></button>';
  }
  function groupEdges(edgeList, isIncoming) {
    var groups = new Map();
    edgeList.forEach(function (e) {
      var otherId = isIncoming ? e.src : e.dst;
      var other = otherId ? byId.get(otherId) : null;
      pushMap(groups, e.kind || 'other', { edge: e, other: other });
    });
    var keys = Array.from(groups.keys()).sort(function (a, b) {
      var ia = EDGE_ORDER.indexOf(a), ib = EDGE_ORDER.indexOf(b);
      return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || a.localeCompare(b);
    });
    var html = '';
    keys.forEach(function (kind) {
      var items = groups.get(kind).slice().sort(function (x, y) {
        var dx = (x.other ? x.other.name : (x.edge.target || '')).localeCompare(y.other ? y.other.name : (y.edge.target || ''));
        return dx || x.edge.file.localeCompare(y.edge.file) || x.edge.line - y.edge.line ||
          findResolutionRank(x.edge.resolution) - findResolutionRank(y.edge.resolution);
      });
      html += '<div class="edge-group"><div class="edge-group-title">' + esc(kind) +
        ' <span class="line"></span><span>' + items.length + '</span></div><div class="edge-list">';
      items.forEach(function (item) { html += edgeRowHtml(item.edge, item.other, isIncoming); });
      html += '</div></div>';
    });
    return html;
  }
  function renderDetails() {
    if (!selectedId || !byId.has(selectedId)) {
      var top = visibleNodes().filter(function (n) { return n.kind !== 'file' && n.kind !== 'doc'; })
        .sort(function (a, b) { return (b.degree || 0) - (a.degree || 0) || a.qualified_name.localeCompare(b.qualified_name); })
        .slice(0, 8);
      var html = '<div class="section-head"><h2>Inspector</h2></div>' +
        '<div class="intro"><p>Use <kbd>Scroll</kbd> to zoom, drag the background to pan, and drag nodes to pull them apart. ' +
        'Click any node to highlight its neighborhood and list its edges with <b>file:line</b> and resolution.</p>' +
        '<p>Click a kind above to filter the graph. Search by name, qualified name, or path; press <kbd>Enter</kbd> to jump to the top match.</p></div>';
      if (top.length) {
        html += '<div class="section-head" style="margin-top:14px;"><h2>Most connected</h2></div><div class="top-list">';
        top.forEach(function (n) {
          html += '<button type="button" class="top-row" data-select="' + esc(n.id) + '" data-focus="1">' +
            '<span class="dot" style="width:8px;height:8px;border-radius:50%;background:' + (KIND_COLORS[n.kind] || '#94a3b8') + ';flex:0 0 auto"></span>' +
            '<span class="tr-name">' + esc(n.name) + '</span><span class="tr-deg">' + (n.degree || 0) + ' edges</span></button>';
        });
        html += '</div>';
      }
      panelDetails.innerHTML = html;
      return;
    }
    var n = byId.get(selectedId);
    var outEdges = (outAll.get(n.id) || []).slice();
    var inEdges = (inAll.get(n.id) || []).slice();
    var unresolvedOut = (unresolvedBySrc.get(n.id) || []).slice().sort(function (a, b) {
      return a.file.localeCompare(b.file) || a.line - b.line || a.kind.localeCompare(b.kind) || a.target.localeCompare(b.target);
    });
    var color = KIND_COLORS[n.kind] || '#94a3b8';
    var span = n.line_start === n.line_end ? ('L' + n.line_start) : ('L' + n.line_start + '–' + n.line_end);
    var loc = n.file + ':' + n.line_start;
    var html2 = '<div class="section-head"><h2>Inspector</h2><button type="button" class="link-btn" id="clear-selection">Clear · Esc</button></div>';
    html2 += '<div class="node-title"><span class="dot" style="width:11px;height:11px;border-radius:50%;background:' + color +
      ';margin-top:6px;flex:0 0 auto;box-shadow:0 0 0 3px ' + color + '22"></span>' +
      '<div><span class="chip kind"><span class="dot" style="background:' + color + '"></span>' + esc(n.kind) + '</span>' +
      '<h3>' + esc(n.name) + '</h3></div></div>';
    html2 += '<div class="node-qn">' + esc(n.qualified_name) + '</div>';
    html2 += '<div class="node-loc"><span class="loc-text">' + esc(n.file) + ':' + esc(n.line_start) +
      (n.line_start === n.line_end ? '' : '–' + esc(n.line_end)) + '</span>' +
      '<button type="button" class="mini-btn" data-copy="' + esc(loc) + '">Copy file:line</button></div>';
    html2 += '<div class="meta-grid">' +
      '<div class="meta-cell"><div class="mc-label">Language</div><div class="mc-value">' + esc(n.lang) + '</div></div>' +
      '<div class="meta-cell"><div class="mc-label">Lines</div><div class="mc-value">' + esc(span) + '</div></div>' +
      '<div class="meta-cell"><div class="mc-label">Edges</div><div class="mc-value">' + outEdges.length + ' out · ' + inEdges.length + ' in</div></div>' +
      '</div>';
    if (outEdges.length + unresolvedOut.length) {
      html2 += '<div class="edge-group-title" style="margin-top:4px;">Outgoing <span class="line"></span><span>' +
        (outEdges.length + unresolvedOut.length) + '</span></div>';
      if (outEdges.length) html2 += groupEdges(outEdges, false);
      if (unresolvedOut.length) {
        html2 += '<div class="edge-list">';
        unresolvedOut.forEach(function (u) {
          var kindChip = '<span class="chip k-' + esc(u.kind) + '">→ ' + esc(u.kind) + '</span>';
          var resChip = '<span class="chip res-unresolved">unresolved</span>';
          html2 += '<button type="button" class="edge-row" disabled><span class="edge-row-top">' + kindChip + resChip +
            '<span class="edge-row-name">' + esc(u.target) + '</span><span class="chip">external</span></span>' +
            '<span class="edge-row-meta">' + esc(u.target) + ' · ' + esc(u.file) + ':' + esc(u.line) + '</span></button>';
        });
        html2 += '</div>';
      }
    } else {
      html2 += '<div class="empty-note">No outgoing edges recorded.</div>';
    }
    if (inEdges.length) {
      html2 += '<div class="edge-group-title">Incoming <span class="line"></span><span>' + inEdges.length + '</span></div>';
      html2 += groupEdges(inEdges, true);
    } else {
      html2 += '<div class="empty-note" style="margin-top:10px;">No incoming edges recorded.</div>';
    }
    panelDetails.innerHTML = html2;
  }
  panelDetails.addEventListener('click', function (event) {
    var clearBtn = event.target.closest('#clear-selection');
    if (clearBtn) { selectedId = null; renderDetails(); scheduleDraw(); return; }
    var copyBtn = event.target.closest('[data-copy]');
    if (copyBtn) { copyToClipboard(copyBtn.dataset.copy, copyBtn); return; }
    var row = event.target.closest('[data-select]');
    if (row) {
      var id = row.getAttribute('data-select');
      if (byId.has(id)) {
        selectedId = id;
        if (row.getAttribute('data-focus') === '1') focusNode(byId.get(id));
        renderDetails();
        scheduleDraw();
      }
    }
  });
  function copyToClipboard(text, btn) {
    function done() {
      var old = btn.textContent;
      btn.textContent = 'Copied';
      setTimeout(function () { btn.textContent = old; }, 1100);
    }
    function fallback() {
      var area = document.createElement('textarea');
      area.value = text; area.setAttribute('readonly', '');
      area.style.position = 'fixed'; area.style.left = '-9999px';
      document.body.appendChild(area); area.select();
      try { document.execCommand('copy'); } catch (err) { /* clipboard can be blocked */ }
      document.body.removeChild(area); done();
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done).catch(fallback);
    } else fallback();
  }

  // ------------------------------------------------------------------ search
  function scoreNode(query, n) {
    var name = n.name.toLowerCase(), qn = n.qualified_name.toLowerCase(), file = n.file.toLowerCase();
    var s = 0;
    if (name === query) s += 500; else if (name.indexOf(query) === 0) s += 340;
    else if (name.indexOf(query) >= 0) s += 250 - name.indexOf(query) * 2;
    else if (subseq(query, name)) s += 120;
    if (qn === query) s += 600; else if (qn.indexOf(query) >= 0) s += 170;
    else if (subseq(query, qn)) s += 60;
    if (file.indexOf(query) >= 0) s += 70;
    return s;
  }
  function subseq(needle, hay) {
    var i = 0;
    for (var j = 0; j < hay.length && i < needle.length; j++) { if (hay[j] === needle[i]) i++; }
    return i === needle.length;
  }
  function updateSearch(keepDropdown) {
    searchQuery = searchInput.value.trim().toLowerCase();
    searchClear.classList.toggle('visible', searchInput.value.length > 0);
    searchMatches = new Set();
    searchTop = [];
    searchResultCount = 0;
    if (!searchQuery) {
      searchActive = false;
      searchResultsEl.hidden = true; searchResultsEl.innerHTML = '';
      scheduleDraw();
      return;
    }
    searchActive = true;
    var pool = nodes.filter(function (n) { return visibleKinds.has(n.kind); });
    var scored = [];
    pool.forEach(function (n) {
      var s = scoreNode(searchQuery, n);
      if (s > 0) scored.push({ n: n, s: s });
    });
    scored.sort(function (a, b) {
      return b.s - a.s || a.n.name.length - b.n.name.length || a.n.qualified_name.localeCompare(b.n.qualified_name);
    });
    searchResultCount = scored.length;
    scored.slice(0, 40).forEach(function (item) { searchMatches.add(item.n.id); });
    searchTop = scored.slice(0, 8).map(function (item) { return item.n; });
    if (!keepDropdown) renderSearchDropdown();
    scheduleDraw();
  }
  function renderSearchDropdown() {
    if (!searchQuery) { searchResultsEl.hidden = true; return; }
    var html = '<div class="search-head"><span>' +
      (searchResultCount ? (fmt(searchResultCount) + ' match' + (searchResultCount === 1 ? '' : 'es')) : 'No matches') +
      '</span><span>Enter to jump</span></div>';
    if (!searchTop.length) {
      html += '<div class="search-empty">Nothing matches “' + esc(searchInput.value.trim()) + '” in the visible kinds.</div>';
    } else {
      searchTop.forEach(function (n, idx) {
        var color = KIND_COLORS[n.kind] || '#94a3b8';
        html += '<button type="button" class="search-item' + (idx === 0 ? ' active' : '') + '" data-search-id="' + esc(n.id) + '">' +
          '<span class="dot" style="width:9px;height:9px;border-radius:50%;background:' + color + ';flex:0 0 auto"></span>' +
          '<span class="si-main"><span class="si-name">' + esc(n.name) + '</span><br><span class="si-qn">' + esc(n.qualified_name) +
          ' · ' + esc(n.file) + ':' + esc(n.line_start) + '</span></span>' +
          '<span class="si-kind">' + esc(n.kind) + '</span></button>';
      });
    }
    searchResultsEl.innerHTML = html;
    searchResultsEl.hidden = false;
  }
  function chooseSearchNode(node) {
    if (!node) return;
    visibleKinds.add(node.kind); syncLegend();
    selectedId = node.id;
    focusNode(node);
    renderDetails();
    scheduleDraw();
  }
  searchInput.addEventListener('input', function () { updateSearch(false); });
  searchInput.addEventListener('focus', function () { if (searchQuery) renderSearchDropdown(); });
  searchInput.addEventListener('blur', function () { setTimeout(function () { searchResultsEl.hidden = true; }, 120); });
  searchInput.addEventListener('keydown', function (event) {
    if (event.key === 'Enter') {
      event.preventDefault();
      if (searchTop.length) { chooseSearchNode(searchTop[0]); searchResultsEl.hidden = true; }
    } else if (event.key === 'Escape') {
      searchInput.value = ''; updateSearch(false); searchInput.blur();
    }
  });
  searchClear.addEventListener('click', function () { searchInput.value = ''; updateSearch(false); searchInput.focus(); });
  searchResultsEl.addEventListener('mousedown', function (event) { event.preventDefault(); });
  searchResultsEl.addEventListener('click', function (event) {
    var item = event.target.closest('[data-search-id]');
    if (!item) return;
    var node = byId.get(item.getAttribute('data-search-id'));
    if (node) { chooseSearchNode(node); searchResultsEl.hidden = true; }
  });

  // ------------------------------------------------------------------ drawing
  function getSelectedSet() {
    if (!selectedId) return null;
    var set = new Set([selectedId]);
    var nb = neighbors.get(selectedId);
    if (nb) nb.forEach(function (id) { set.add(id); });
    return set;
  }
  function edgeDash(kind) {
    if (kind === 'imports') return [5, 4];
    if (kind === 'inherits') return [8, 4];
    if (kind === 'references') return [2, 4];
    return [];
  }
  function drawArrow(x1, y1, x2, y2, color, alpha, size) {
    var angle = Math.atan2(y2 - y1, x2 - x1);
    ctx.save();
    ctx.globalAlpha = alpha;
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.moveTo(x2, y2);
    ctx.lineTo(x2 - Math.cos(angle - 0.42) * size, y2 - Math.sin(angle - 0.42) * size);
    ctx.lineTo(x2 - Math.cos(angle + 0.42) * size, y2 - Math.sin(angle + 0.42) * size);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }
  function draw() {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    var bg = ctx.createRadialGradient(W * 0.5, H * 0.44, 20, W * 0.5, H * 0.5, Math.max(W, H) * 0.78);
    bg.addColorStop(0, '#101c33');
    bg.addColorStop(0.55, '#0a1222');
    bg.addColorStop(1, '#060a12');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);

    var vis = [];
    var visById = new Map();
    for (var i = 0; i < N; i++) {
      var n = nodes[i];
      if (!visibleKinds.has(n.kind)) continue;
      var pos = screenPos(n);
      var sp = { n: n, x: pos[0], y: pos[1], r: screenRadius(n) };
      vis.push(sp); visById.set(n.id, sp);
    }
    var selectedSet = getSelectedSet();
    var selectedNode = selectedId ? byId.get(selectedId) : null;
    var searchOn = searchActive && searchQuery.length > 0;
    var visibleEdgeList = [];
    for (var e = 0; e < edges.length; e++) {
      var edge = edges[e];
      var a = visById.get(edge.src), b = visById.get(edge.dst);
      if (a && b) visibleEdgeList.push({ edge: edge, a: a, b: b });
    }
    function edgeState(item) {
      var edge = item.edge;
      var structural = edge.kind === 'contains' || edge.kind === 'defines';
      var isSel = selectedId && (edge.src === selectedId || edge.dst === selectedId);
      var nearMatch = false;
      if (searchOn) nearMatch = searchMatches.has(edge.src) || searchMatches.has(edge.dst);
      var highlighted = false, dimmed = false;
      if (selectedSet) {
        if (isSel) highlighted = true; else dimmed = true;
      } else if (searchOn) {
        if (nearMatch) highlighted = true; else dimmed = true;
      } else if (hoverId) {
        if (edge.src === hoverId || edge.dst === hoverId) highlighted = true; else dimmed = true;
      }
      var alpha = 1;
      if (dimmed) alpha = selectedSet ? 0.055 : (searchOn ? 0.08 : 0.18);
      else if (highlighted) alpha = 1;
      else alpha = structural ? 0.42 : 0.62;
      if (structural && !highlighted && !dimmed) alpha = 0.32;
      return { highlighted: highlighted, dimmed: dimmed, alpha: alpha, structural: structural };
    }
    function strokeEdge(item, state) {
      var edge = item.edge, a = item.a, b = item.b;
      var dx = b.x - a.x, dy = b.y - a.y;
      var dist = Math.sqrt(dx * dx + dy * dy);
      if (dist < 1) return;
      var ux = dx / dist, uy = dy / dist;
      var x1 = a.x + ux * (a.r + 0.5), y1 = a.y + uy * (a.r + 0.5);
      var x2 = b.x - ux * (b.r + 2.0), y2 = b.y - uy * (b.r + 2.0);
      if ((x2 - x1) * ux + (y2 - y1) * uy < 0) return;
      var color = EDGE_COLORS[edge.kind] || '#64748b';
      ctx.save();
      ctx.globalAlpha = state.alpha;
      ctx.strokeStyle = color;
      ctx.lineWidth = state.highlighted ? 2.1 : (state.structural ? 0.9 : 1.15);
      var dash = edgeDash(edge.kind);
      if (dash.length) ctx.setLineDash(dash);
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
      ctx.restore();
      if (state.highlighted || zoom > 0.72) {
        if (dist > a.r + b.r + 14) {
          drawArrow(x1, y1, x2, y2, color, state.highlighted ? 0.95 : Math.min(0.6, state.alpha + 0.1), state.highlighted ? 7 : 5);
        }
      }
    }
    var highlightedEdges = [];
    for (var e2 = 0; e2 < visibleEdgeList.length; e2++) {
      var item = visibleEdgeList[e2];
      var st = edgeState(item);
      if (st.highlighted) highlightedEdges.push({ item: item, state: st });
      else strokeEdge(item, st);
    }
    for (var h = 0; h < highlightedEdges.length; h++) strokeEdge(highlightedEdges[h].item, highlightedEdges[h].state);

    // Nodes: determine which are dimmed/relevant.
    var labelAll = vis.length <= 95 && zoom >= 0.5;
    var labelDegreeCutoff = Math.max(4, 10 - Math.floor(Math.log(Math.max(2, vis.length)) / Math.LN2));
    for (var v = 0; v < vis.length; v++) {
      var sp = vis[v], node = sp.n;
      var dim = false, focal = false;
      if (selectedSet) dim = !selectedSet.has(node.id);
      else if (searchOn) dim = !searchMatches.has(node.id);
      else if (hoverId) { dim = !(node.id === hoverId || (neighbors.get(hoverId) && neighbors.get(hoverId).has(node.id))); }
      focal = node.id === selectedId || node.id === hoverId || (searchOn && searchMatches.has(node.id));
      var color = KIND_COLORS[node.kind] || '#94a3b8';
      ctx.save();
      ctx.globalAlpha = dim ? 0.2 : 1;
      var r = sp.r + (node.id === selectedId ? 2.4 : (node.id === hoverId ? 1.6 : 0));
      if (focal) {
        ctx.shadowColor = node.id === selectedId ? 'rgba(255,255,255,.55)' : color;
        ctx.shadowBlur = node.id === selectedId ? 18 : 12;
      }
      ctx.beginPath();
      ctx.arc(sp.x, sp.y, Math.max(2, r), 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
      ctx.shadowBlur = 0;
      ctx.lineWidth = node.id === selectedId ? 2.1 : 1.25;
      ctx.strokeStyle = node.id === selectedId ? '#f8fafc' : 'rgba(7,11,20,.92)';
      ctx.stroke();
      if (node.id === hoverId && node.id !== selectedId) {
        ctx.beginPath(); ctx.arc(sp.x, sp.y, r + 3.2, 0, Math.PI * 2);
        ctx.strokeStyle = 'rgba(248,250,252,.55)'; ctx.lineWidth = 1.2; ctx.stroke();
      }
      ctx.restore();
    }

    // Labels on top.
    for (var l = 0; l < vis.length; l++) {
      var sp2 = vis[l], nn = sp2.n;
      var isSel = nn.id === selectedId, isHover = nn.id === hoverId;
      var isMatch = searchOn && searchMatches.has(nn.id);
      var dimLabel = false;
      if (selectedSet) dimLabel = !selectedSet.has(nn.id);
      else if (searchOn) dimLabel = !isMatch;
      else if (hoverId) dimLabel = !(nn.id === hoverId || (neighbors.get(hoverId) && neighbors.get(hoverId).has(nn.id)));
      var show = isSel || isHover || isMatch || (!dimLabel && (labelAll || zoom > 1.18 || (nn.degree || 0) >= labelDegreeCutoff));
      if (!show) continue;
      var label = nn.name;
      if (label.length > 28) label = label.slice(0, 26) + '…';
      var bold = isSel || isHover || isMatch;
      ctx.save();
      ctx.globalAlpha = dimLabel ? 0.25 : 1;
      ctx.font = (bold ? '650 ' : '500 ') + (isSel ? 12.5 : 11.5) + 'px ' + 'Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif';
      ctx.textBaseline = 'middle';
      ctx.textAlign = 'center';
      var tw = ctx.measureText(label).width;
      var lx = sp2.x, ly = sp2.y + sp2.r + (isSel ? 15 : 12);
      ctx.fillStyle = isSel ? 'rgba(8,13,25,.94)' : 'rgba(8,13,25,.78)';
      var padX = isSel ? 7 : 5, hgt = isSel ? 19 : 16;
      roundRect(ctx, lx - tw / 2 - padX, ly - hgt / 2, tw + padX * 2, hgt, 5);
      ctx.fill();
      if (isSel) {
        ctx.strokeStyle = 'rgba(148,163,184,.45)'; ctx.lineWidth = 1; ctx.stroke();
      }
      ctx.fillStyle = isSel ? '#f8fafc' : (isMatch ? '#fde68a' : '#dbe7f5');
      ctx.fillText(label, lx, ly + 0.5);
      ctx.restore();
    }

    if (!N) {
      ctx.save();
      ctx.fillStyle = '#94a3b8'; ctx.font = '600 16px Inter, ui-sans-serif, system-ui, sans-serif'; ctx.textAlign = 'center';
      ctx.fillText('This graph is empty. Run `skein index` first.', W / 2, H / 2);
      ctx.restore();
    } else if (!vis.length) {
      ctx.save();
      ctx.fillStyle = '#94a3b8'; ctx.font = '600 15px Inter, ui-sans-serif, system-ui, sans-serif'; ctx.textAlign = 'center';
      ctx.fillText('All kinds are filtered out. Enable a kind in the Kinds panel.', W / 2, H / 2);
      ctx.restore();
    }
  }
  function roundRect(c, x, y, w, h, r) {
    c.beginPath();
    c.moveTo(x + r, y);
    c.arcTo(x + w, y, x + w, y + h, r);
    c.arcTo(x + w, y + h, x, y + h, r);
    c.arcTo(x, y + h, x, y, r);
    c.arcTo(x, y, x + w, y, r);
    c.closePath();
  }

  // ------------------------------------------------------------------ animation pump
  var rafId = null;
  function frame() {
    rafId = null;
    if (!paused && simRunning) {
      var steps = N > 650 ? 4 : (N > 220 ? 3 : 2);
      for (var s = 0; s < steps && simRunning; s++) stepSim();
      // Keep the growing layout framed during the initial automatic layout pass.
      if (needsAutoFit && simRunning) fitView(false);
    }
    draw();
    if (!paused && simRunning) scheduleFrame();
  }
  function scheduleFrame() {
    if (rafId === null) rafId = requestAnimationFrame(frame);
  }
  function scheduleDraw() {
    if (rafId === null) rafId = requestAnimationFrame(frame);
  }

  // ------------------------------------------------------------------ interaction
  var pointerState = { down: false, mode: null, node: null, startX: 0, startY: 0, lastX: 0, lastY: 0, moved: false, panStartX: 0, panStartY: 0 };
  function canvasPoint(event) {
    var rect = canvas.getBoundingClientRect();
    return [event.clientX - rect.left, event.clientY - rect.top];
  }
  function hitTest(sx, sy) {
    var best = null, bestSlack = Infinity;
    for (var i = 0; i < N; i++) {
      var n = nodes[i];
      if (!visibleKinds.has(n.kind)) continue;
      var pos = screenPos(n);
      var dx = sx - pos[0], dy = sy - pos[1];
      var d2 = dx * dx + dy * dy;
      var r = screenRadius(n) + 5;
      if (d2 <= r * r) {
        var slack = Math.sqrt(d2) - screenRadius(n);
        if (slack < bestSlack) { bestSlack = slack; best = n; }
      }
    }
    return best;
  }
  function showTooltip(node, event) {
    if (!node) { tooltipEl.classList.remove('visible'); return; }
    var color = KIND_COLORS[node.kind] || '#94a3b8';
    tooltipEl.innerHTML = '<div class="tt-title">' + esc(node.name) + '</div><div class="tt-qn">' + esc(node.qualified_name) +
      '</div><div class="tt-meta"><span class="chip"><span class="dot" style="background:' + color + '"></span>' + esc(node.kind) +
      '</span><span>' + esc(node.file) + ':' + esc(node.line_start) + '</span><span>' + (node.degree || 0) + ' edges</span></div>';
    tooltipEl.classList.add('visible');
    var rect = stage.getBoundingClientRect();
    var x = event.clientX - rect.left + 14, y = event.clientY - rect.top + 14;
    var tw = tooltipEl.offsetWidth || 240, th = tooltipEl.offsetHeight || 80;
    if (x + tw > W - 8) x = event.clientX - rect.left - tw - 12;
    if (y + th > H - 8) y = event.clientY - rect.top - th - 12;
    tooltipEl.style.left = Math.max(6, x) + 'px';
    tooltipEl.style.top = Math.max(6, y) + 'px';
  }
  canvas.addEventListener('pointerdown', function (event) {
    if (event.button !== 0 && event.pointerType === 'mouse') return;
    canvas.setPointerCapture(event.pointerId);
    var pt = canvasPoint(event);
    var hit = hitTest(pt[0], pt[1]);
    pointerState.down = true; pointerState.startX = pt[0]; pointerState.startY = pt[1];
    pointerState.lastX = pt[0]; pointerState.lastY = pt[1]; pointerState.moved = false;
    needsAutoFit = false;
    if (hit) {
      pointerState.mode = 'node'; pointerState.node = hit; hit.dragging = true; hit.vx = 0; hit.vy = 0;
    } else {
      pointerState.mode = 'pan';
      pointerState.panStartX = panX; pointerState.panStartY = panY;
      canvas.classList.add('grabbing');
    }
    tooltipEl.classList.remove('visible');
    searchResultsEl.hidden = true;
  });
  canvas.addEventListener('pointermove', function (event) {
    var pt = canvasPoint(event);
    if (pointerState.down) {
      var dx = pt[0] - pointerState.lastX, dy = pt[1] - pointerState.lastY;
      pointerState.lastX = pt[0]; pointerState.lastY = pt[1];
      if (Math.hypot(pt[0] - pointerState.startX, pt[1] - pointerState.startY) > 4) pointerState.moved = true;
      if (pointerState.mode === 'node' && pointerState.node) {
        if (pointerState.moved) {
          var wp = screenToWorld(pt[0], pt[1]);
          pointerState.node.x = wp[0]; pointerState.node.y = wp[1];
          if (!simRunning || paused) { reheat(0.22, false); }
          scheduleDraw();
        }
      } else if (pointerState.mode === 'pan') {
        panX = pointerState.panStartX + (pt[0] - pointerState.startX);
        panY = pointerState.panStartY + (pt[1] - pointerState.startY);
        scheduleDraw();
      }
      return;
    }
    var hit = hitTest(pt[0], pt[1]);
    var newHover = hit ? hit.id : null;
    if (newHover !== hoverId) { hoverId = newHover; scheduleDraw(); }
    canvas.classList.toggle('pointer', !!hit);
    showTooltip(hit, event);
  });
  function endPointer(event) {
    if (!pointerState.down) return;
    var pt = canvasPoint(event);
    var wasNode = pointerState.mode === 'node' ? pointerState.node : null;
    var moved = pointerState.moved;
    if (wasNode) wasNode.dragging = false;
    pointerState.down = false;
    canvas.classList.remove('grabbing');
    if (pointerState.mode === 'node' && wasNode) {
      if (!moved) {
        selectedId = wasNode.id;
        renderDetails();
      } else {
        reheat(0.2, false);
      }
      scheduleDraw();
    } else if (pointerState.mode === 'pan' && !moved) {
      if (selectedId) { selectedId = null; renderDetails(); scheduleDraw(); }
    }
    pointerState.mode = null; pointerState.node = null;
  }
  canvas.addEventListener('pointerup', endPointer);
  canvas.addEventListener('pointercancel', function (event) {
    if (pointerState.node) pointerState.node.dragging = false;
    pointerState.down = false; pointerState.mode = null; pointerState.node = null;
    canvas.classList.remove('grabbing');
  });
  canvas.addEventListener('pointerleave', function () {
    if (!pointerState.down) {
      hoverId = null; tooltipEl.classList.remove('visible'); canvas.classList.remove('pointer'); scheduleDraw();
    }
  });
  canvas.addEventListener('wheel', function (event) {
    event.preventDefault();
    var pt = canvasPoint(event);
    var wp = screenToWorld(pt[0], pt[1]);
    var factor = Math.exp(-event.deltaY * 0.0012);
    var next = clamp(zoom * factor, 0.08, 6);
    if (next === zoom) return;
    needsAutoFit = false;
    zoom = next;
    panX = pt[0] - W / 2 - wp[0] * zoom;
    panY = pt[1] - H / 2 - wp[1] * zoom;
    scheduleDraw();
  }, { passive: false });

  // ------------------------------------------------------------------ toolbar / keys
  btnFit.addEventListener('click', function () { needsAutoFit = false; fitView(); });
  btnPause.addEventListener('click', function () {
    paused = !paused;
    btnPause.textContent = paused ? 'Resume' : 'Pause';
    if (!paused) scheduleFrame();
    scheduleDraw();
  });
  btnRelayout.addEventListener('click', function () {
    seedPositions();
    alpha = 1; simTicks = 0; simRunning = N > 0; paused = false; needsAutoFit = true;
    btnPause.textContent = 'Pause';
    fitView(false);
    needsAutoFit = true;
    scheduleFrame();
  });
  document.addEventListener('keydown', function (event) {
    var tag = (event.target && event.target.tagName) || '';
    if (tag === 'INPUT' || tag === 'TEXTAREA') return;
    if (event.key === '/') { event.preventDefault(); searchInput.focus(); }
    else if (event.key === 'Escape') {
      if (selectedId) { selectedId = null; renderDetails(); scheduleDraw(); }
    } else if (event.key === 'f' || event.key === 'F') fitView();
  });

  // ------------------------------------------------------------------ boot
  buildLegend();
  syncLegend();
  seedPositions();
  renderDetails();
  resize();
  fitView(false);
  needsAutoFit = true;
  if (simRunning && !paused) scheduleFrame(); else scheduleDraw();
})();
</script>
</body>
</html>
"""


def render_html(data: Dict[str, Any]) -> str:
    """Render the full standalone HTML document for a viz payload."""
    html = HTML_TEMPLATE
    html = html.replace("__SKEIN_VERSION__", json.dumps(__version__))
    html = html.replace("__SKEIN_STATS_JSON__", json.dumps(data["meta"], ensure_ascii=False))
    html = html.replace("__SKEIN_DATA_JSON__", _embed_json(data))
    return html


def write_viewer(db_path: str | Path, out_path: str | Path, limit: int = 1500) -> Dict[str, Any]:
    """Generate a self-contained interactive HTML viewer from the SQLite index."""
    graph = Graph(db_path)
    data = build_viz_data(graph, limit)
    html = render_html(data)
    out = Path(out_path)
    if out.parent and str(out.parent) not in ("", "."):
        out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8", newline="\n")
    return {
        "out": str(out.resolve()),
        "bytes": len(html.encode("utf-8")),
        "shown_nodes": data["meta"]["shown_nodes"],
        "shown_edges": data["meta"]["shown_edges"],
        "total_nodes": data["meta"]["total_nodes"],
        "total_edges": data["meta"]["total_edges"],
        "truncated": data["meta"]["truncated"],
        "limit": limit,
    }
