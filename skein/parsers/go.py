"""Go extractor: functions, receiver methods, types, import blocks, package calls."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from ..model import base_fact, make_edge, make_node
from .common import (
    brace_pairs,
    count_lines,
    depth_before,
    line_at,
    line_index,
    mask_c_like,
    match_paren,
)

GO_RESERVED = {
    "break",
    "case",
    "chan",
    "const",
    "continue",
    "default",
    "defer",
    "else",
    "fallthrough",
    "for",
    "func",
    "go",
    "goto",
    "if",
    "import",
    "interface",
    "map",
    "package",
    "range",
    "return",
    "select",
    "struct",
    "switch",
    "type",
    "var",
}

_GO_IDENT = r"[^\W\d]\w*"
TYPE_STRUCT_RE = re.compile(
    rf"(?m)^[ \t]*type\s+({_GO_IDENT})\s*(?:\[[^\]\n]*\])?\s+struct\s*\{{"
)
TYPE_IFACE_RE = re.compile(
    rf"(?m)^[ \t]*type\s+({_GO_IDENT})\s*(?:\[[^\]\n]*\])?\s+interface\s*\{{"
)
FUNC_PLAIN_RE = re.compile(rf"(?m)^[ \t]*func\s+({_GO_IDENT})\s*(?:\[[^\]\n]*\])?\s*\(")
METHOD_DECL_RE = re.compile(
    rf"(?m)^[ \t]*func\s*\(\s*(?:{_GO_IDENT}\s+)?\*?\s*({_GO_IDENT})(?:\s*\[[^\]\n]*\])?\s*\)\s*"
    rf"({_GO_IDENT})\s*(?:\[[^\]\n]*\])?\s*\("
)
CALL_RE = re.compile(
    rf"(?<![\w])({_GO_IDENT}(?:\s*\.\s*{_GO_IDENT})*)\s*(?:\[[^\]\n]*\])?\s*\("
)
IMPORT_BLOCK_RE = re.compile(r"(?ms)^[ \t]*import\s*\((.*?)\)")
IMPORT_SPEC_RE = re.compile(rf"""(?m)^[ \t]*(?:({_GO_IDENT}|\.|_)\s+)?["`]([^"`]+)["`]""")
IMPORT_SINGLE_RE = re.compile(
    rf"""(?m)^[ \t]*import\s+(?:({_GO_IDENT}|\.|_)\s+)?["`]([^"`]+)["`]"""
)
PACKAGE_RE = re.compile(rf"(?m)^[ \t]*package\s+({_GO_IDENT})")


def parse_go(path: str, text: str) -> Dict[str, Any]:
    lang = "go"
    line_count = count_lines(text)
    fact = base_fact(path, lang, line_count)
    end_line = max(1, line_count)
    starts = line_index(text)
    file_node = fact["nodes"][0]

    code = mask_c_like(text, blank_strings=True, rust=False, backtick_strings=True)
    noc = mask_c_like(text, blank_strings=False, rust=False, backtick_strings=True)
    pairs = brace_pairs(code)
    depths = depth_before(code)

    package_match = PACKAGE_RE.search(code)
    package_name = package_match.group(1) if package_match else None
    package_dir = path.rsplit("/", 1)[0] if "/" in path else ""
    module_qn = path.rsplit(".", 1)[0].replace("/", ".")
    module_node = make_node(
        path, lang, "module", path.rsplit("/", 1)[-1].rsplit(".", 1)[0], module_qn, 1, end_line
    )
    fact["module_qn"] = module_qn
    fact["module_id"] = module_node["id"]
    fact["package"] = package_name
    fact["package_dir"] = package_dir
    fact["pending_contains"] = []
    fact["nodes"].append(module_node)
    fact["local_edges"].append(
        make_edge(file_node["id"], module_node["id"], "contains", path, 1, "exact")
    )

    nodes: List[Dict[str, Any]] = fact["nodes"]
    local_edges: List[Dict[str, Any]] = fact["local_edges"]
    imports: List[Dict[str, Any]] = fact["imports"]
    calls: List[Dict[str, Any]] = fact["calls"]
    seen_ids = {node["id"] for node in nodes}
    symbols: List[Dict[str, Any]] = []
    header_spans: List[Tuple[int, int]] = []
    body_spans: List[Tuple[int, int, str, Optional[str]]] = []
    types_by_name: Dict[str, Dict[str, Any]] = {}

    def add_node(node: Dict[str, Any]) -> bool:
        if node["id"] in seen_ids:
            return False
        seen_ids.add(node["id"])
        nodes.append(node)
        return True

    def close_of(open_brace: int) -> int:
        return pairs.get(open_brace, len(code) - 1)

    # ---- Types ---------------------------------------------------------------------
    for kind, pattern in (("struct", TYPE_STRUCT_RE), ("trait", TYPE_IFACE_RE)):
        for match in pattern.finditer(code):
            start = match.start()
            if depths[start] != 0:
                continue
            open_brace = match.end() - 1
            close_brace = close_of(open_brace)
            name = match.group(1)
            qn = f"{module_qn}.{name}"
            type_node = make_node(
                path,
                lang,
                kind,
                name,
                qn,
                line_at(starts, start),
                line_at(starts, max(start, close_brace)),
            )
            if not add_node(type_node):
                continue
            types_by_name[name] = type_node
            local_edges.append(
                make_edge(
                    module_node["id"],
                    type_node["id"],
                    "defines",
                    path,
                    type_node["line_start"],
                    "exact",
                )
            )
            header_spans.append((start, open_brace))
            symbols.append(
                {
                    "node": type_node,
                    "kind": kind,
                    "body": (open_brace + 1, close_brace),
                    "class_qn": None,
                }
            )

    # ---- Functions and methods -----------------------------------------------------
    def scan_functions(pattern: re.Pattern, is_method: bool) -> None:
        for match in pattern.finditer(code):
            start = match.start()
            if depths[start] != 0:
                continue
            open_paren = match.end() - 1
            close_paren = match_paren(code, open_paren)
            if close_paren < 0:
                continue
            scan = close_paren + 1
            open_brace = -1
            while scan < len(code):
                ch = code[scan]
                if ch == "{":
                    open_brace = scan
                    break
                if ch in ";\n":
                    break
                scan += 1
            if open_brace < 0:
                continue
            close_brace = close_of(open_brace)
            line_start = line_at(starts, start)
            line_end = line_at(starts, max(start, close_brace))
            if is_method:
                receiver = match.group(1)
                name = match.group(2)
                parent = types_by_name.get(receiver)
                if parent is not None:
                    type_qn = parent["qualified_name"]
                    parent_id = parent["id"]
                else:
                    type_qn = f"{module_qn}.{receiver}"
                    parent_id = None
                qn = f"{type_qn}.{name}"
                func_node = make_node(path, lang, "method", name, qn, line_start, line_end)
                if not add_node(func_node):
                    continue
                if parent_id is not None:
                    local_edges.append(
                        make_edge(parent_id, func_node["id"], "contains", path, line_start, "exact")
                    )
                else:
                    fact["pending_contains"].append(
                        {
                            "src_type": receiver,
                            "dst": func_node["id"],
                            "file": path,
                            "line": line_start,
                            "package_dir": package_dir,
                        }
                    )
                context_class = type_qn
                kind = "method"
            else:
                name = match.group(1)
                qn = f"{module_qn}.{name}"
                func_node = make_node(path, lang, "function", name, qn, line_start, line_end)
                if not add_node(func_node):
                    continue
                local_edges.append(
                    make_edge(
                        module_node["id"], func_node["id"], "defines", path, line_start, "exact"
                    )
                )
                context_class = None
                kind = "function"
            header_spans.append((start, open_brace))
            body_spans.append((open_brace + 1, close_brace, func_node["id"], context_class))
            symbols.append(
                {
                    "node": func_node,
                    "kind": kind,
                    "body": (open_brace + 1, close_brace),
                    "class_qn": context_class,
                }
            )

    scan_functions(FUNC_PLAIN_RE, False)
    scan_functions(METHOD_DECL_RE, True)

    # ---- Imports -------------------------------------------------------------------
    block_spans: List[Tuple[int, int]] = []
    for block in IMPORT_BLOCK_RE.finditer(noc):
        block_spans.append((block.start(), block.end()))
        inner = block.group(1)
        inner_offset = block.start(1)
        for spec in IMPORT_SPEC_RE.finditer(inner):
            alias = spec.group(1)
            imports.append(
                {
                    "src": module_node["id"],
                    "style": "go",
                    "spec": spec.group(2),
                    "alias": alias,
                    "line": line_at(starts, inner_offset + spec.start()),
                    "names": [],
                }
            )
    for single in IMPORT_SINGLE_RE.finditer(noc):
        if any(a <= single.start() < b for a, b in block_spans):
            continue
        imports.append(
            {
                "src": module_node["id"],
                "style": "go",
                "spec": single.group(2),
                "alias": single.group(1),
                "line": line_at(starts, single.start()),
                "names": [],
            }
        )

    # ---- Call sites ----------------------------------------------------------------
    for match in CALL_RE.finditer(code):
        expr = re.sub(r"\s+", "", match.group(1))
        if not expr:
            continue
        offset = match.start(1)
        first = expr.split(".")[0]
        if first in GO_RESERVED:
            continue
        if any(hs <= offset < he for hs, he in header_spans):
            continue
        src_id = module_node["id"]
        context_class: Optional[str] = None
        best_len = None
        for bs, be, node_id_value, class_qn in body_spans:
            if bs <= offset < be:
                span_len = be - bs
                if best_len is None or span_len < best_len:
                    best_len = span_len
                    src_id = node_id_value
                    context_class = class_qn
        if best_len is None and depths[offset] > 0:
            # Interface signatures, struct tags, and other nested non-body blocks.
            continue
        parts = expr.split(".")
        calls.append(
            {
                "src": src_id,
                "expr": expr,
                "name": parts[-1],
                "line": line_at(starts, offset),
                "context_class": context_class,
            }
        )

    return fact
