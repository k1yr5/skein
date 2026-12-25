"""Core data model shared by parsers, the resolver, storage, and exports."""

from __future__ import annotations

import hashlib
from typing import Any, Dict, Iterable, List, Optional

KINDS = ("file", "module", "class", "function", "method", "struct", "trait", "doc")
SYMBOL_KINDS = ("class", "function", "method", "struct", "trait")
EDGE_KINDS = ("contains", "defines", "imports", "calls", "inherits", "references")
RESOLUTIONS = ("exact", "name_match", "unresolved")

KIND_COLORS = {
    "file": "#64748b",
    "module": "#38bdf8",
    "class": "#f59e0b",
    "function": "#34d399",
    "method": "#a78bfa",
    "struct": "#fb7185",
    "trait": "#f472b6",
    "doc": "#94a3b8",
}

EDGE_COLORS = {
    "contains": "#475569",
    "defines": "#475569",
    "imports": "#38bdf8",
    "calls": "#34d399",
    "inherits": "#f59e0b",
    "references": "#c084fc",
}

LANG_BY_EXT = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".go": "go",
    ".rs": "rust",
    ".c": "c",
    ".h": "c",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".hh": "cpp",
    ".hxx": "cpp",
    ".md": "markdown",
    ".markdown": "markdown",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
}

PYTHON_LANGS = ("python",)
JS_LANGS = ("javascript", "typescript")
DOC_LANGS = ("markdown", "json", "yaml")


def detect_language(path: str) -> Optional[str]:
    """Return the language id for a POSIX-style relative path, or None."""
    lower = path.lower()
    dot = lower.rfind(".")
    if dot < 0:
        return None
    return LANG_BY_EXT.get(lower[dot:])


def node_id(path: str, kind: str, qualified_name: str) -> str:
    """Stable node id: a hash of (path, kind, qualified name)."""
    raw = f"{path}\x00{kind}\x00{qualified_name}".encode("utf-8")
    return "n_" + hashlib.sha1(raw).hexdigest()[:16]


def make_node(
    path: str,
    lang: str,
    kind: str,
    name: str,
    qualified_name: str,
    line_start: int,
    line_end: int,
) -> Dict[str, Any]:
    """Create a node dict with the canonical field order."""
    start = max(1, int(line_start or 1))
    end = max(start, int(line_end or start))
    return {
        "id": node_id(path, kind, qualified_name),
        "kind": kind,
        "name": name,
        "qualified_name": qualified_name,
        "file": path,
        "line_start": start,
        "line_end": end,
        "lang": lang,
    }


def make_edge(
    src: str,
    dst: Optional[str],
    kind: str,
    file: str,
    line: int,
    resolution: str,
    target: Optional[str] = None,
) -> Dict[str, Any]:
    """Create an edge dict with the canonical field order."""
    edge: Dict[str, Any] = {
        "src": src,
        "dst": dst,
        "kind": kind,
        "file": file,
        "line": max(1, int(line or 1)),
        "resolution": resolution,
    }
    if dst is None and target is not None:
        edge["target"] = target
    return edge


def base_fact(path: str, lang: str, line_count: int) -> Dict[str, Any]:
    """Create the common skeleton for a per-file parse fact."""
    end = max(1, line_count)
    file_node = make_node(path, lang, "file", path.rsplit("/", 1)[-1], path, 1, end)
    return {
        "path": path,
        "lang": lang,
        "line_count": line_count,
        "module_qn": None,
        "module_id": None,
        "package": None,
        "package_dir": None,
        "default_export": None,
        "nodes": [file_node],
        "local_edges": [],
        "imports": [],
        "calls": [],
        "inherits": [],
        "refs": [],
        "error": None,
    }


def dedupe_edges(edges: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Remove exact duplicate edges and return a deterministically sorted list."""
    seen = set()
    unique: List[Dict[str, Any]] = []
    for edge in edges:
        key = (
            edge.get("src"),
            edge.get("dst"),
            edge.get("kind"),
            edge.get("file"),
            int(edge.get("line") or 0),
            edge.get("resolution"),
            edge.get("target"),
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(edge)
    unique.sort(key=edge_sort_key)
    return unique


def edge_sort_key(edge: Dict[str, Any]):
    return (
        EDGE_KINDS.index(edge["kind"]) if edge.get("kind") in EDGE_KINDS else 99,
        edge.get("file") or "",
        int(edge.get("line") or 0),
        edge.get("src") or "",
        edge.get("dst") or "",
        edge.get("target") or "",
        edge.get("resolution") or "",
    )


def node_sort_key(node: Dict[str, Any]):
    return (
        node.get("file") or "",
        int(node.get("line_start") or 0),
        KINDS.index(node["kind"]) if node.get("kind") in KINDS else 99,
        node.get("qualified_name") or "",
        node.get("id") or "",
    )
