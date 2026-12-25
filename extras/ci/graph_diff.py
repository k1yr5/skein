#!/usr/bin/env python3
"""Diff two skein graph snapshots and fail CI when new cycles appear.

Usage:
    python graph_diff.py BASE.json HEAD.json [--allow-new-cycles]
                          [--report REPORT.json] [--max-list N]

Snapshot format: any JSON document that exposes symbols (or nodes) as a list,
optionally edges (or calls / links) and cycles. Example:

    {
      "symbols": [{"name": "parse_file", "kind": "function"}],
      "edges": [["main", "parse_file"]],
      "cycles": [["a", "b", "a"]]
    }

Cycle sources, in order of preference:
    1. an explicit "cycles" list in both snapshots;
    2. strongly connected components computed from "edges"/"calls" when both
       snapshots carry edge data.
If neither snapshot has cycle information the cycle gate is skipped and the
script falls back to a plain symbol and edge diff.

Exit codes:
    0  no new cycles (or the cycle gate is disabled or not comparable)
    1  at least one cycle exists in HEAD that did not exist in BASE
    2  bad usage or an unreadable/invalid snapshot
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict


def load_snapshot(path: str):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except OSError as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not valid JSON: {exc}") from exc


def extract_symbols(doc):
    """Return {key: {"name": str, "kind": str}} or None if no symbol list."""
    raw = None
    if isinstance(doc, list):
        raw = doc
    elif isinstance(doc, dict):
        for field in ("symbols", "nodes", "definitions"):
            value = doc.get(field)
            if isinstance(value, list):
                raw = value
                break
            if isinstance(value, dict):
                # Mapping keyed by symbol id.
                raw = []
                for key, val in value.items():
                    item = dict(val) if isinstance(val, dict) else {}
                    item.setdefault("id", key)
                    item.setdefault("name", key)
                    raw.append(item)
                break
    if raw is None:
        return None
    out = {}
    for item in raw:
        if isinstance(item, str):
            name, key, kind = item, item, "unknown"
        elif isinstance(item, dict):
            name = item.get("qualname") or item.get("qualified_name") or item.get("name")
            key = item.get("id") if item.get("id") is not None else name
            kind = item.get("kind") or item.get("type") or item.get("symbol_type") or "unknown"
            if name is None:
                continue
            name, key, kind = str(name), str(key), str(kind)
        else:
            continue
        if not name:
            continue
        out[key] = {"name": name, "kind": kind}
    return out


def extract_edges(doc):
    """Return a set of (source, target) string pairs, or None if absent."""
    if not isinstance(doc, dict):
        return None
    raw = None
    for field in ("edges", "calls", "links"):
        value = doc.get(field)
        if isinstance(value, list):
            raw = value
            break
        if isinstance(value, dict):
            # Adjacency mapping: {"caller": ["callee", ...]}.
            edges = set()
            for src, targets in value.items():
                if isinstance(targets, dict):
                    targets = list(targets.keys())
                elif isinstance(targets, (str, int)) or targets is None:
                    targets = [targets]
                for dst in targets or ():
                    if dst is not None:
                        edges.add((str(src), str(dst)))
            return edges
    if raw is None:
        return None
    edges = set()
    for edge in raw:
        if isinstance(edge, dict):
            src = edge.get("source", edge.get("src", edge.get("from", edge.get("caller"))))
            dst = edge.get("target", edge.get("dst", edge.get("to", edge.get("callee"))))
        elif isinstance(edge, (list, tuple)) and len(edge) >= 2:
            src, dst = edge[0], edge[1]
        else:
            continue
        if src is None or dst is None:
            continue
        edges.add((str(src), str(dst)))
    return edges


def strongly_connected_components(nodes, edges):
    """Iterative Kosaraju, safe for large graphs. Returns list of components."""
    graph = defaultdict(list)
    reverse = defaultdict(list)
    for src, dst in edges:
        graph[src].append(dst)
        reverse[dst].append(src)
    for node in nodes or ():
        graph.setdefault(node, [])
        reverse.setdefault(node, [])

    visited = set()
    order = []
    for start in sorted(graph):
        if start in visited:
            continue
        visited.add(start)
        stack = [(start, 0)]
        while stack:
            node, idx = stack[-1]
            neighbours = graph[node]
            if idx < len(neighbours):
                stack[-1] = (node, idx + 1)
                nxt = neighbours[idx]
                if nxt not in visited:
                    visited.add(nxt)
                    stack.append((nxt, 0))
            else:
                order.append(node)
                stack.pop()

    visited.clear()
    components = []
    for start in reversed(order):
        if start in visited:
            continue
        visited.add(start)
        stack = [start]
        comp = []
        while stack:
            node = stack.pop()
            comp.append(node)
            for nxt in reverse[node]:
                if nxt not in visited:
                    visited.add(nxt)
                    stack.append(nxt)
        components.append(comp)
    return components


def extract_cycles(doc):
    """Return (cycles, source) where cycles is set[tuple[str, ...]] or None."""
    if isinstance(doc, dict) and isinstance(doc.get("cycles"), list):
        cycles = set()
        for entry in doc["cycles"]:
            if isinstance(entry, dict):
                names = (
                    entry.get("nodes")
                    or entry.get("path")
                    or entry.get("symbols")
                    or entry.get("cycle")
                )
            else:
                names = entry
            if not isinstance(names, (list, tuple)):
                continue
            names = [str(n) for n in names]
            if len(names) > 1 and names[0] == names[-1]:
                names = names[:-1]
            if not names:
                continue
            cycles.add(tuple(sorted(set(names))))
        return cycles, "explicit"

    edges = extract_edges(doc)
    if edges is None:
        return None, None
    nodes = list(extract_symbols(doc) or {})
    cycles = set()
    for comp in strongly_connected_components(nodes, edges):
        if len(comp) > 1:
            cycles.add(tuple(sorted(comp)))
        elif comp and (comp[0], comp[0]) in edges:
            cycles.add((comp[0],))
    return cycles, "derived"


def format_cycle(cycle):
    if len(cycle) == 1:
        return f"{cycle[0]} -> {cycle[0]}"
    if len(cycle) <= 8:
        return "{" + ", ".join(cycle) + "}"
    return "{" + ", ".join(cycle[:8]) + ", ... +%d more}" % (len(cycle) - 8)


def print_list(title, items, limit):
    if not items:
        print(f"{title}: none")
        return
    print(f"{title} ({len(items)}):")
    shown = sorted(items)[:limit]
    for item in shown:
        print(f"  + {item}")
    if len(items) > limit:
        print(f"  ... and {len(items) - limit} more (raise --max-list or write a JSON report)")


def print_removed(title, items, limit):
    if not items:
        return
    print(f"{title} ({len(items)}):")
    for item in sorted(items)[:limit]:
        print(f"  - {item}")
    if len(items) > limit:
        print(f"  ... and {len(items) - limit} more")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Diff two skein graph snapshots and gate CI on new cycles."
    )
    parser.add_argument("base", help="JSON snapshot from the base branch")
    parser.add_argument("head", help="JSON snapshot from the pull request head")
    parser.add_argument(
        "--allow-new-cycles",
        action="store_true",
        help="report new cycles but exit 0 (shadow mode)",
    )
    parser.add_argument("--report", metavar="PATH", help="write a JSON report to PATH")
    parser.add_argument(
        "--max-list",
        type=int,
        default=40,
        help="maximum items to print per list on the console (default 40)",
    )
    args = parser.parse_args(argv)

    try:
        base_doc = load_snapshot(args.base)
        head_doc = load_snapshot(args.head)
    except ValueError as exc:
        print(f"graph_diff: {exc}", file=sys.stderr)
        return 2

    base_symbols = extract_symbols(base_doc)
    head_symbols = extract_symbols(head_doc)
    if base_symbols is None or head_symbols is None:
        print(
            "graph_diff: both snapshots need a top-level list under "
            "'symbols', 'nodes', or 'definitions' (or be a bare list of symbols)",
            file=sys.stderr,
        )
        return 2

    base_keys, head_keys = set(base_symbols), set(head_symbols)
    added = {head_symbols[k]["name"] for k in head_keys - base_keys}
    removed = {base_symbols[k]["name"] for k in base_keys - head_keys}

    base_kinds = Counter(s["kind"] for s in base_symbols.values())
    head_kinds = Counter(s["kind"] for s in head_symbols.values())
    kinds = sorted(set(base_kinds) | set(head_kinds))

    base_edges = extract_edges(base_doc)
    head_edges = extract_edges(head_doc)
    edges_comparable = base_edges is not None and head_edges is not None
    edges_added = sorted(head_edges - base_edges) if edges_comparable else []
    edges_removed = sorted(base_edges - head_edges) if edges_comparable else []

    base_cycles, base_cycle_src = extract_cycles(base_doc)
    head_cycles, head_cycle_src = extract_cycles(head_doc)
    cycles_comparable = base_cycles is not None and head_cycles is not None
    new_cycles = sorted(head_cycles - base_cycles) if cycles_comparable else []
    resolved_cycles = sorted(base_cycles - head_cycles) if cycles_comparable else []

    print(f"=== skein graph diff ===\nbase: {args.base}\nhead: {args.head}\n")
    print(f"Symbols: base {len(base_symbols)} -> head {len(head_symbols)} ({len(head_symbols) - len(base_symbols):+d})")
    for kind in kinds:
        before, after = base_kinds.get(kind, 0), head_kinds.get(kind, 0)
        marker = "" if before == after else f"  ({after - before:+d})"
        print(f"  {kind:<12} {before:>6} -> {after:>6}{marker}")

    print()
    print_list("Added symbols", added, args.max_list)
    print_removed("Removed symbols", removed, args.max_list)

    print()
    if edges_comparable:
        print(
            f"Edges: base {len(base_edges)} -> head {len(head_edges)} "
            f"({len(head_edges) - len(base_edges):+d}); "
            f"added {len(edges_added)}, removed {len(edges_removed)}"
        )
    else:
        print("Edges: not present in both snapshots (skipping edge diff)")

    print()
    failed = False
    if cycles_comparable:
        print(
            f"Cycles ({head_cycle_src}): base {len(base_cycles)} -> head {len(head_cycles)}; "
            f"new {len(new_cycles)}, resolved {len(resolved_cycles)}"
        )
        if new_cycles:
            print("New cycles introduced:")
            for cycle in new_cycles[: args.max_list]:
                print(f"  ! {format_cycle(cycle)}")
            if len(new_cycles) > args.max_list:
                print(f"  ... and {len(new_cycles) - args.max_list} more")
            failed = not args.allow_new_cycles
        else:
            print("No new cycles introduced.")
    else:
        reason = (
            "snapshots expose no edges or cycles"
            if base_cycles is None and head_cycles is None
            else "only one snapshot exposes cycles/edges"
        )
        print(f"Cycles: not comparable ({reason}); cycle gate skipped")

    if args.report:
        report = {
            "base": args.base,
            "head": args.head,
            "symbols": {
                "base": len(base_symbols),
                "head": len(head_symbols),
                "delta": len(head_symbols) - len(base_symbols),
                "by_kind": {
                    k: {"base": base_kinds.get(k, 0), "head": head_kinds.get(k, 0)}
                    for k in kinds
                },
                "added": sorted(added),
                "removed": sorted(removed),
            },
            "edges": {
                "comparable": edges_comparable,
                "base": len(base_edges) if base_edges is not None else None,
                "head": len(head_edges) if head_edges is not None else None,
                "added": [list(e) for e in edges_added],
                "removed": [list(e) for e in edges_removed],
            },
            "cycles": {
                "comparable": cycles_comparable,
                "source": head_cycle_src or base_cycle_src,
                "base": len(base_cycles) if base_cycles is not None else None,
                "head": len(head_cycles) if head_cycles is not None else None,
                "new": [list(c) for c in new_cycles],
                "resolved": [list(c) for c in resolved_cycles],
            },
            "failed": failed,
        }
        try:
            with open(args.report, "w", encoding="utf-8") as fh:
                json.dump(report, fh, indent=2, sort_keys=True)
                fh.write("\n")
        except OSError as exc:
            print(f"graph_diff: cannot write report {args.report}: {exc}", file=sys.stderr)
            return 2

    if failed:
        print("\nFAIL: new cycles introduced. Break them or pass --allow-new-cycles to report only.")
        return 1
    print("\nOK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
