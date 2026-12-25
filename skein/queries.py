"""Read-side graph queries: find, callers, callees, outline, impact, path, file."""

from __future__ import annotations

from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .errors import QueryError
from .model import KINDS, SYMBOL_KINDS
from .storage import load_graph

IMPACT_EDGE_KINDS = ("calls", "imports", "inherits", "references")
PATH_EDGE_KINDS = ("calls", "imports")
KIND_RANK = {kind: index for index, kind in enumerate(KINDS)}
SYMBOL_RANK = {kind: index for index, kind in enumerate(SYMBOL_KINDS)}


def _node_brief(node: Dict[str, Any]) -> str:
    return f"{node['qualified_name']} [{node['kind']}]"


def _subsequence_score(needle: str, haystack: str) -> int:
    """Score how well needle is a subsequence of haystack (0 if not)."""
    if not needle:
        return 0
    pos = 0
    gaps = 0
    first = -1
    last = -1
    for char in needle:
        found = haystack.find(char, pos)
        if found < 0:
            return 0
        if first < 0:
            first = found
        if last >= 0:
            gaps += found - last - 1
        last = found
        pos = found + 1
    return max(1, 300 - gaps * 3 - first * 2 + int(80 * len(needle) / max(1, len(haystack))))


class Graph:
    """In-memory query view over the SQLite graph."""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        data = load_graph(self.db_path)
        self.meta: Dict[str, Any] = data["meta"]
        self.stats: Dict[str, Any] = data["stats"]
        self.files: List[Dict[str, Any]] = data["files"]
        self.nodes: List[Dict[str, Any]] = data["nodes"]
        self.edges: List[Dict[str, Any]] = data["edges"]

        self.nodes_by_id: Dict[str, Dict[str, Any]] = {node["id"]: node for node in self.nodes}
        self.files_by_path: Dict[str, Dict[str, Any]] = {row["path"]: row for row in self.files}
        self.file_nodes: Dict[str, Dict[str, Any]] = {
            node["file"]: node for node in self.nodes if node["kind"] == "file"
        }
        self._out: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        self._in: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for edge in self.edges:
            self._out[edge["src"]].append(edge)
            if edge.get("dst") is not None:
                self._in[edge["dst"]].append(edge)

        self.nodes_by_qn: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        self.symbols_by_name: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        self.any_by_name: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        self.nodes_by_file: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for node in self.nodes:
            self.nodes_by_qn[node["qualified_name"]].append(node)
            self.any_by_name[node["name"]].append(node)
            if node["kind"] in SYMBOL_KINDS:
                self.symbols_by_name[node["name"]].append(node)
            self.nodes_by_file[node["file"]].append(node)

    # ------------------------------------------------------------------ selection
    def resolve_selector(self, selector: str) -> Dict[str, Any]:
        """Resolve an id, qualified name, (unique) name, or suffix to a node."""
        query = (selector or "").strip()
        if not query:
            raise QueryError("Empty symbol selector.")
        if query in self.nodes_by_id:
            return self.nodes_by_id[query]

        def choose(candidates: List[Dict[str, Any]], label: str) -> Optional[Dict[str, Any]]:
            if not candidates:
                return None
            symbols = [node for node in candidates if node["kind"] in SYMBOL_KINDS]
            pool = symbols if symbols else candidates
            if not symbols:
                # Prefer module, then file, then doc for non-symbol qualified names.
                for kind in ("module", "file", "doc"):
                    typed = [node for node in pool if node["kind"] == kind]
                    if typed:
                        pool = typed
                        break
            pool = sorted(
                pool,
                key=lambda node: (
                    SYMBOL_RANK.get(node["kind"], 99),
                    node["file"],
                    node["line_start"],
                    node["id"],
                ),
            )
            # Collapse nodes with the same qualified_name/kind/file (should not happen).
            if len(pool) == 1:
                return pool[0]
            labels = ", ".join(_node_brief(node) for node in pool[:8])
            raise QueryError(
                f"{label} '{query}' is ambiguous ({len(pool)} matches): {labels}. "
                "Use a qualified name or node id."
            )

        exact_qn = self.nodes_by_qn.get(query, [])
        chosen = choose(exact_qn, "Qualified name")
        if chosen is not None:
            return chosen

        exact_name = self.symbols_by_name.get(query, [])
        chosen = choose(exact_name, "Symbol")
        if chosen is not None:
            return chosen
        chosen = choose(self.any_by_name.get(query, []), "Node")
        if chosen is not None:
            return chosen

        lower = query.lower()
        insensitive = [
            node
            for node in self.nodes
            if node["name"].lower() == lower or node["qualified_name"].lower() == lower
        ]
        if insensitive:
            symbols = [node for node in insensitive if node["kind"] in SYMBOL_KINDS] or insensitive
            return choose(symbols, "Symbol")

        suffixes = [
            node
            for node in self.nodes
            if node["kind"] in SYMBOL_KINDS
            and (
                node["qualified_name"].endswith("." + query)
                or node["qualified_name"].endswith("::" + query)
            )
        ]
        if suffixes:
            chosen = choose(suffixes, "Symbol suffix")
            if chosen is not None:
                return chosen
        raise QueryError(f"No symbol or node matches '{query}'. Try `skein find {query}`.")

    def resolve_file(self, selector: str) -> str:
        sel = (selector or "").strip().replace("\\", "/")
        while sel.startswith("./"):
            sel = sel[2:]
        if sel in self.files_by_path:
            return sel
        matches = sorted(
            path
            for path in self.files_by_path
            if path == sel
            or path.endswith("/" + sel)
            or path.rsplit("/", 1)[-1] == sel
        )
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise QueryError(
                f"File '{selector}' is ambiguous: {', '.join(matches[:8])}. Use the full path."
            )
        raise QueryError(f"File '{selector}' is not in the index. Try `skein find {selector}`.")

    # ------------------------------------------------------------------ find
    def _find_score(self, pattern: str, node: Dict[str, Any]) -> int:
        name = node["name"].lower()
        qn = node["qualified_name"].lower()
        file = node["file"].lower()
        score = 0
        if qn == pattern:
            score = max(score, 1200)
        elif qn.endswith("." + pattern) or qn.endswith("::" + pattern):
            score = max(score, 980)
        if name == pattern:
            score = max(score, 1000)
        elif name.startswith(pattern):
            score = max(score, 860 - min(80, len(name) - len(pattern)))
        elif pattern in name:
            score = max(score, 720 - name.index(pattern) * 3)
        else:
            score = max(score, _subsequence_score(pattern, name))

        tokens = [token for token in pattern.split() if token]
        haystack = f"{name} {qn} {file}"
        if tokens and all(token in haystack for token in tokens):
            score += 120
            if all(token in name for token in tokens):
                score += 80
        if pattern in qn:
            score = max(score, 560 - min(200, qn.index(pattern) * 2))
        elif score < 200:
            score = max(score, _subsequence_score(pattern, qn) - 40)
        return score

    def find(self, pattern: str, limit: int = 20) -> Dict[str, Any]:
        query = (pattern or "").strip()
        if not query:
            raise QueryError("find requires a non-empty pattern.")
        pattern = query.lower()
        limit = max(1, int(limit))
        scored: List[Tuple[int, int, str, Dict[str, Any]]] = []
        for node in self.nodes:
            score = self._find_score(pattern, node)
            if score <= 0:
                continue
            kind_rank = 0 if node["kind"] in ("function", "method") else (
                1 if node["kind"] in ("class", "struct", "trait") else (
                    2 if node["kind"] == "module" else (3 if node["kind"] == "file" else 4)
                )
            )
            scored.append((score, kind_rank, node["qualified_name"], node))
        scored.sort(
            key=lambda item: (
                -item[0],
                item[1],
                len(item[2]),
                item[2],
                item[3]["file"],
                item[3]["line_start"],
                item[3]["id"],
            )
        )
        results: List[Dict[str, Any]] = []
        for score, _, _, node in scored[:limit]:
            entry = dict(node)
            entry["score"] = score
            results.append(entry)
        return {"pattern": query, "count": len(results), "results": results}

    # ------------------------------------------------------------------ callers / callees
    def callers(self, symbol: str) -> Dict[str, Any]:
        node = self.resolve_selector(symbol)
        entries: List[Dict[str, Any]] = []
        seen = set()
        for edge in self._in.get(node["id"], []):
            if edge["kind"] != "calls" or edge.get("dst") != node["id"]:
                continue
            src = self.nodes_by_id.get(edge["src"])
            if src is None:
                continue
            key = (src["id"], edge["file"], edge["line"], edge["resolution"])
            if key in seen:
                continue
            seen.add(key)
            entries.append({"node": src, "edge": edge})
        entries.sort(
            key=lambda item: (
                item["edge"]["file"],
                item["edge"]["line"],
                item["node"]["qualified_name"],
                item["node"]["id"],
            )
        )
        return {"symbol": node, "count": len(entries), "callers": entries}

    def callees(self, symbol: str) -> Dict[str, Any]:
        node = self.resolve_selector(symbol)
        entries: List[Dict[str, Any]] = []
        seen = set()
        for edge in self._out.get(node["id"], []):
            if edge["kind"] != "calls" or edge.get("dst") is None:
                continue
            dst = self.nodes_by_id.get(edge["dst"])
            if dst is None:
                continue
            key = (dst["id"], edge["file"], edge["line"], edge["resolution"])
            if key in seen:
                continue
            seen.add(key)
            entries.append({"node": dst, "edge": edge})
        entries.sort(
            key=lambda item: (
                item["edge"]["line"],
                item["edge"]["file"],
                item["node"]["qualified_name"],
                item["node"]["id"],
            )
        )
        return {"symbol": node, "count": len(entries), "callees": entries}

    # ------------------------------------------------------------------ outline
    def _file_info_row(self, path: str) -> Dict[str, Any]:
        row = self.files_by_path.get(path)
        if row is not None:
            return row
        file_node = self.file_nodes.get(path)
        if file_node is None:
            raise QueryError(f"File '{path}' is not in the index.")
        return {
            "path": path,
            "hash": "",
            "lang": file_node["lang"],
            "size": 0,
            "mtime": 0.0,
            "line_count": file_node["line_end"],
            "node_count": len(self.nodes_by_file.get(path, [])),
            "edge_count": 0,
            "indexed_at": None,
            "error": None,
        }

    def outline(self, file_selector: str) -> Dict[str, Any]:
        path = self.resolve_file(file_selector)
        nodes = [node for node in self.nodes_by_file.get(path, []) if node["kind"] != "file"]
        nodes.sort(
            key=lambda node: (
                node["line_start"],
                -node["line_end"],
                KIND_RANK.get(node["kind"], 99),
                node["qualified_name"],
                node["id"],
            )
        )
        return {"file": self._file_info_row(path), "count": len(nodes), "nodes": nodes}

    def outline_tree_lines(self, path: str) -> List[str]:
        """Render the contained outline as an indented tree."""
        nodes = self.nodes_by_file.get(path, [])
        by_id = {node["id"]: node for node in nodes}
        children: Dict[str, List[Tuple[Dict[str, Any], Dict[str, Any]]]] = defaultdict(list)
        for edge in self.edges:
            if edge["file"] != path or edge["kind"] not in ("contains", "defines"):
                continue
            parent = by_id.get(edge["src"])
            child = by_id.get(edge.get("dst"))
            if parent is not None and child is not None:
                children[parent["id"]].append((child, edge))
        for key in children:
            children[key].sort(
                key=lambda pair: (
                    pair[0]["line_start"],
                    -pair[0]["line_end"],
                    KIND_RANK.get(pair[0]["kind"], 99),
                    pair[0]["qualified_name"],
                )
            )
        lines: List[str] = []
        file_node = self.file_nodes.get(path)
        roots = children.get(file_node["id"], []) if file_node else []
        printed = set()

        def render(node: Dict[str, Any], depth: int) -> None:
            if node["id"] in printed:
                return
            printed.add(node["id"])
            indent = "  " * depth
            span = (
                f"{node['line_start']}"
                if node["line_start"] == node["line_end"]
                else f"{node['line_start']}-{node['line_end']}"
            )
            lines.append(
                f"{indent}{node['kind']:<8} {node['name']}  [{node['qualified_name']}]  L{span}"
            )
            for child, _ in children.get(node["id"], []):
                render(child, depth + 1)

        for node, _ in roots:
            render(node, 0)
        # Defensive: include any nodes not reachable through containment edges.
        leftovers = [
            node
            for node in nodes
            if node["kind"] != "file" and node["id"] not in printed
        ]
        leftovers.sort(key=lambda node: (node["line_start"], node["qualified_name"], node["id"]))
        for node in leftovers:
            render(node, 0)
        return lines

    # ------------------------------------------------------------------ impact
    def impact(self, symbol: str, depth: int = 3) -> Dict[str, Any]:
        if depth < 0:
            raise QueryError("--depth must be zero or greater.")
        start = self.resolve_selector(symbol)
        max_depth = depth
        distances: Dict[str, int] = {start["id"]: 0}
        reached: Dict[str, Dict[str, Any]] = {}
        queue: deque = deque([start["id"]])
        while queue:
            current_id = queue.popleft()
            current_distance = distances[current_id]
            if current_distance >= max_depth:
                continue
            incoming = [
                edge
                for edge in self._in.get(current_id, [])
                if edge["kind"] in IMPACT_EDGE_KINDS
                and edge.get("dst") == current_id
                and edge["src"] in self.nodes_by_id
            ]
            incoming.sort(
                key=lambda edge: (
                    IMPACT_EDGE_KINDS.index(edge["kind"]),
                    self.nodes_by_id[edge["src"]]["file"],
                    self.nodes_by_id[edge["src"]]["qualified_name"],
                    edge["line"],
                    edge["src"],
                )
            )
            for edge in incoming:
                src_id = edge["src"]
                if src_id in distances:
                    continue
                next_distance = current_distance + 1
                distances[src_id] = next_distance
                reached[src_id] = {
                    "node": self.nodes_by_id[src_id],
                    "distance": next_distance,
                    "via": edge,
                    "via_node": self.nodes_by_id[current_id],
                }
                queue.append(src_id)

        ordered = sorted(
            reached.values(),
            key=lambda item: (
                item["distance"],
                item["node"]["file"],
                item["node"]["line_start"],
                item["node"]["qualified_name"],
                item["node"]["id"],
            ),
        )
        by_distance: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for item in ordered:
            by_distance[str(item["distance"])].append(
                {"node": item["node"], "via": item["via"], "via_node": item["via_node"]}
            )
        return {
            "symbol": start,
            "depth": max_depth,
            "count": len(ordered),
            "impacted": ordered,
            "by_distance": dict(sorted(by_distance.items(), key=lambda pair: int(pair[0]))),
        }

    # ------------------------------------------------------------------ path
    def path(self, from_symbol: str, to_symbol: str) -> Dict[str, Any]:
        start = self.resolve_selector(from_symbol)
        goal = self.resolve_selector(to_symbol)
        base = {"from": start, "to": goal, "found": False, "hops": 0, "nodes": [], "edges": [], "steps": []}
        if start["id"] == goal["id"]:
            base.update({"found": True, "hops": 0, "nodes": [start]})
            return base

        parents: Dict[str, Tuple[str, Dict[str, Any]]] = {}
        visited = {start["id"]}
        queue: deque = deque([start["id"]])
        while queue and goal["id"] not in visited:
            current_id = queue.popleft()
            outgoing = [
                edge
                for edge in self._out.get(current_id, [])
                if edge["kind"] in PATH_EDGE_KINDS
                and edge.get("dst") in self.nodes_by_id
            ]
            outgoing.sort(
                key=lambda edge: (
                    PATH_EDGE_KINDS.index(edge["kind"]),
                    self.nodes_by_id[edge["dst"]]["file"],
                    self.nodes_by_id[edge["dst"]]["qualified_name"],
                    edge["line"],
                    edge["dst"],
                )
            )
            for edge in outgoing:
                nxt = edge["dst"]
                if nxt in visited:
                    continue
                visited.add(nxt)
                parents[nxt] = (current_id, edge)
                if nxt == goal["id"]:
                    break
                queue.append(nxt)

        if goal["id"] not in visited:
            return base

        node_chain: List[str] = [goal["id"]]
        edge_chain: List[Dict[str, Any]] = []
        cursor = goal["id"]
        while cursor != start["id"]:
            previous, edge = parents[cursor]
            edge_chain.append(edge)
            node_chain.append(previous)
            cursor = previous
        node_chain.reverse()
        edge_chain.reverse()
        nodes = [self.nodes_by_id[node_id] for node_id in node_chain]
        steps = []
        for index, edge in enumerate(edge_chain):
            steps.append({"from": nodes[index], "to": nodes[index + 1], "edge": edge})
        return {
            "from": start,
            "to": goal,
            "found": True,
            "hops": len(edge_chain),
            "nodes": nodes,
            "edges": edge_chain,
            "steps": steps,
        }

    # ------------------------------------------------------------------ file
    def file_info(self, file_selector: str) -> Dict[str, Any]:
        path = self.resolve_file(file_selector)
        symbols = [node for node in self.nodes_by_file.get(path, []) if node["kind"] != "file"]
        symbols.sort(
            key=lambda node: (
                node["line_start"],
                -node["line_end"],
                KIND_RANK.get(node["kind"], 99),
                node["qualified_name"],
                node["id"],
            )
        )
        module_ids = {
            node["id"]
            for node in self.nodes_by_file.get(path, [])
            if node["kind"] == "module"
        }
        imports: List[Dict[str, Any]] = []
        for edge in self.edges:
            if edge["file"] != path or edge["kind"] != "imports":
                continue
            dst = self.nodes_by_id.get(edge.get("dst")) if edge.get("dst") else None
            imports.append(
                {
                    "edge": edge,
                    "target": dst,
                    "target_name": dst["qualified_name"] if dst else edge.get("target", "?"),
                }
            )
        imports.sort(key=lambda item: (item["edge"]["line"], item["edge"]["kind"], item["target_name"]))
        imported_by: List[Dict[str, Any]] = []
        for node_id in sorted(module_ids):
            for edge in self._in.get(node_id, []):
                if edge["kind"] != "imports":
                    continue
                src = self.nodes_by_id.get(edge["src"])
                if src is None or src["file"] == path:
                    continue
                imported_by.append({"node": src, "edge": edge})
        imported_by.sort(
            key=lambda item: (
                item["node"]["qualified_name"],
                item["edge"]["line"],
                item["node"]["id"],
            )
        )
        return {
            "file": self._file_info_row(path),
            "count": len(symbols),
            "symbols": symbols,
            "imports": imports,
            "imported_by": imported_by,
        }


# Text renderers used by the CLI and MCP server --------------------------------


def render_find(data: Dict[str, Any]) -> str:
    results = data["results"]
    if not results:
        return f"No matches for '{data['pattern']}'."
    lines = [f"Matches for '{data['pattern']}' ({len(results)}):"]
    for item in results:
        lines.append(
            f"  {item['score']:>4}  {item['qualified_name']}  [{item['kind']}]  "
            f"{item['file']}:{item['line_start']}"
        )
    return "\n".join(lines)


def render_callers(data: Dict[str, Any]) -> str:
    symbol = data["symbol"]
    lines = [f"Callers of {_node_brief(symbol)} — {data['count']}"]
    for item in data["callers"]:
        node, edge = item["node"], item["edge"]
        lines.append(
            f"  {node['qualified_name']}  [{node['kind']}]  {edge['file']}:{edge['line']}  "
            f"({edge['resolution']})"
        )
    if not data["callers"]:
        lines.append("  (none)")
    return "\n".join(lines)


def render_callees(data: Dict[str, Any]) -> str:
    symbol = data["symbol"]
    lines = [f"Callees of {_node_brief(symbol)} — {data['count']}"]
    for item in data["callees"]:
        node, edge = item["node"], item["edge"]
        lines.append(
            f"  {node['qualified_name']}  [{node['kind']}]  {edge['file']}:{edge['line']}  "
            f"({edge['resolution']})"
        )
    if not data["callees"]:
        lines.append("  (none)")
    return "\n".join(lines)


def render_outline(graph: Graph, data: Dict[str, Any]) -> str:
    row = data["file"]
    header = (
        f"{row['path']}  [{row['lang']}]  {row.get('line_count', 0)} lines, "
        f"{data['count']} symbols"
    )
    lines = [header]
    if row.get("error"):
        lines.append(f"  parse note: {row['error']}")
    tree = graph.outline_tree_lines(row["path"])
    lines.extend("  " + line for line in tree)
    if not tree:
        lines.append("  (no symbols)")
    return "\n".join(lines)


def render_impact(data: Dict[str, Any]) -> str:
    symbol = data["symbol"]
    lines = [
        f"Impact of {_node_brief(symbol)} (depth {data['depth']}) — {data['count']} impacted"
    ]
    if not data["impacted"]:
        lines.append("  (nothing depends on it within this depth)")
        return "\n".join(lines)
    for item in data["impacted"]:
        node = item["node"]
        edge = item["via"]
        via_node = item["via_node"]
        lines.append(
            f"  d{item['distance']}  {node['qualified_name']}  [{node['kind']}]  "
            f"{node['file']}:{node['line_start']}"
        )
        lines.append(
            f"      via {edge['kind']} ({edge['resolution']}) from {via_node['qualified_name']} "
            f"— {edge['file']}:{edge['line']}"
        )
    return "\n".join(lines)


def render_path(data: Dict[str, Any]) -> str:
    if not data["found"]:
        return (
            f"No call/import path from {_node_brief(data['from'])} to {_node_brief(data['to'])}."
        )
    if data["hops"] == 0:
        return f"{_node_brief(data['from'])} is the same node (0 hops)."
    lines = [
        f"Shortest call/import path: {data['from']['qualified_name']} -> "
        f"{data['to']['qualified_name']} ({data['hops']} hops)"
    ]
    for index, step in enumerate(data["steps"], 1):
        edge = step["edge"]
        src, dst = step["from"], step["to"]
        lines.append(
            f"  {index}. {src['qualified_name']} [{src['kind']}] "
            f"--{edge['kind']} ({edge['resolution']})--> {dst['qualified_name']} [{dst['kind']}]"
        )
        lines.append(
            f"     explained by {edge['file']}:{edge['line']}  ({src['file']}:{src['line_start']})"
        )
    return "\n".join(lines)


def render_file(data: Dict[str, Any], graph: Optional[Graph] = None) -> str:
    row = data["file"]
    lines = [
        f"{row['path']}  [{row['lang']}]  {row.get('line_count', 0)} lines, "
        f"{len(data['symbols'])} symbols",
    ]
    if row.get("error"):
        lines.append(f"  parse note: {row['error']}")
    lines.append("Symbols:")
    if graph is not None:
        tree = graph.outline_tree_lines(row["path"])
        lines.extend("  " + line for line in tree)
        if not tree:
            lines.append("  (none)")
    else:
        for node in data["symbols"]:
            lines.append(
                f"  {node['kind']:<8} {node['qualified_name']}  L{node['line_start']}-{node['line_end']}"
            )
    lines.append(f"Imports ({len(data['imports'])}):")
    for item in data["imports"]:
        edge = item["edge"]
        target = item["target"]
        resolution = edge["resolution"]
        lines.append(
            f"  {edge['file']}:{edge['line']}  {resolution:<10} -> {item['target_name']}"
            + (f"  [{target['kind']}]" if target else "  (external/unresolved)")
        )
    if not data["imports"]:
        lines.append("  (none)")
    lines.append(f"Imported by ({len(data['imported_by'])}):")
    for item in data["imported_by"]:
        edge = item["edge"]
        lines.append(
            f"  {item['node']['qualified_name']}  {edge['file']}:{edge['line']}  ({edge['resolution']})"
        )
    if not data["imported_by"]:
        lines.append("  (none)")
    return "\n".join(lines)
