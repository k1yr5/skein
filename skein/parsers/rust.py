"""Rust extractor: structs/enums/traits, functions, impl methods, mod/use imports."""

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

RUST_CALL_SKIP = {
    "if",
    "for",
    "while",
    "match",
    "loop",
    "return",
    "fn",
    "let",
    "mut",
    "ref",
    "move",
    "async",
    "await",
    "unsafe",
    "where",
    "impl",
    "struct",
    "enum",
    "trait",
    "use",
    "mod",
    "pub",
    "in",
    "as",
    "else",
    "break",
    "continue",
    "yield",
    "type",
    "const",
    "static",
    "extern",
    "dyn",
    "box",
    "true",
    "false",
}

FN_PREFIX = (
    r"(?:pub(?:\([^)]*\))?\s+)?(?:default\s+)?(?:const\s+)?(?:async\s+)?(?:unsafe\s+)?"
    r"(?:extern\s+(?:\"[^\"]*\"\s+)?)?fn\s+"
)
_RUST_IDENT = r"[^\W\d]\w*"
TYPE_RE = re.compile(
    rf"(?m)^[ \t]*(?:pub(?:\([^)]*\))?\s+)?(struct|enum|trait)\s+({_RUST_IDENT})"
)
FN_TOP_RE = re.compile(r"(?m)^[ \t]*" + FN_PREFIX + rf"({_RUST_IDENT})")
FN_MEMBER_SCAN_RE = re.compile(FN_PREFIX + rf"({_RUST_IDENT})")
IMPL_RE = re.compile(r"(?m)^[ \t]*(?:unsafe\s+)?impl(?:\s*<[^>{;]*>)?\s+([^{;]+?)\s*\{")
MOD_DECL_RE = re.compile(
    rf"(?m)^[ \t]*(?:pub(?:\([^)]*\))?\s+)?mod\s+({_RUST_IDENT})\s*;"
)
USE_RE = re.compile(r"(?m)^[ \t]*(?:pub(?:\([^)]*\))?\s+)?use\s+([^;]+);")
CALL_RE = re.compile(
    rf"(?<![\w:.])({_RUST_IDENT}(?:\s*(?:::|\.)\s*{_RUST_IDENT})*)\s*(?:<[^<>()\n]*>)?\s*\("
)
ATTR_RE = re.compile(r"#!?\s*\[[^\]\n]*\]")


def rust_module_qn(path: str) -> str:
    parts = path.split("/")
    stem = parts[-1][:-3] if parts[-1].endswith(".rs") else parts[-1]
    if len(parts) == 1 and stem not in ("main", "lib", "mod"):
        return f"crate::{stem}"
    if stem in ("main", "lib", "mod"):
        mod_parts = parts[:-1]
    else:
        mod_parts = parts[:-1] + [stem]
    return "::".join(mod_parts) if mod_parts else "crate"


def _base_type_name(expr: str) -> str:
    text = re.sub(r"'[^\W\d]\w*", "", expr)
    text = text.split("+")[0]
    text = re.sub(r"<[^>]*>", "", text)
    text = text.replace("&", " ").replace("!", " ")
    identifiers = re.findall(r"[^\W\d]\w*", text)
    if not identifiers:
        return text.strip()
    return identifiers[-1]


def _parse_use_tree(raw: str) -> List[Dict[str, Any]]:
    raw = re.sub(r"\s+", " ", raw.strip().rstrip(";")).strip()
    if not raw:
        return []
    entries: List[Dict[str, Any]] = []
    if "{" in raw:
        pre, rest = raw.split("{", 1)
        inner = rest.rsplit("}", 1)[0]
        prefix = pre.strip()
        while prefix.endswith(":"):
            prefix = prefix[:-1]
        prefix = prefix.strip()
        for item in inner.split(","):
            item = item.strip()
            if not item:
                continue
            if item == "*":
                entries.append({"path": prefix, "alias": "*", "glob": True})
                continue
            if item == "self":
                entries.append({"path": prefix, "alias": None, "glob": False})
                continue
            alias = None
            if " as " in item:
                item, alias = [part.strip() for part in item.split(" as ", 1)]
            if item.startswith("self::"):
                path = prefix + "::" + item[len("self::") :]
            else:
                path = prefix + "::" + item
            entries.append({"path": path.strip(":"), "alias": alias, "glob": False})
        return entries
    alias = None
    if " as " in raw:
        raw, alias = [part.strip() for part in raw.split(" as ", 1)]
    entries.append({"path": raw.strip(":"), "alias": alias, "glob": False})
    return entries


def parse_rust(path: str, text: str) -> Dict[str, Any]:
    lang = "rust"
    line_count = count_lines(text)
    fact = base_fact(path, lang, line_count)
    end_line = max(1, line_count)
    starts = line_index(text)
    file_node = fact["nodes"][0]

    code = mask_c_like(text, blank_strings=True, rust=True, backtick_strings=False)
    noc = mask_c_like(text, blank_strings=False, rust=True, backtick_strings=False)
    pairs = brace_pairs(code)
    depths = depth_before(code)
    attr_spans = [(m.start(), m.end()) for m in ATTR_RE.finditer(code)]

    module_qn = rust_module_qn(path)
    module_name = module_qn.split("::")[-1]
    module_node = make_node(path, lang, "module", module_name, module_qn, 1, end_line)
    fact["module_qn"] = module_qn
    fact["module_id"] = module_node["id"]
    fact["nodes"].append(module_node)
    fact["local_edges"].append(
        make_edge(file_node["id"], module_node["id"], "contains", path, 1, "exact")
    )

    nodes: List[Dict[str, Any]] = fact["nodes"]
    local_edges: List[Dict[str, Any]] = fact["local_edges"]
    imports: List[Dict[str, Any]] = fact["imports"]
    calls: List[Dict[str, Any]] = fact["calls"]
    inherits: List[Dict[str, Any]] = fact["inherits"]
    seen_ids = {node["id"] for node in nodes}
    header_spans: List[Tuple[int, int]] = []
    body_spans: List[Tuple[int, int, str, Optional[str]]] = []
    local_types: Dict[str, Dict[str, Any]] = {}

    def add_node(node: Dict[str, Any]) -> bool:
        if node["id"] in seen_ids:
            return False
        seen_ids.add(node["id"])
        nodes.append(node)
        return True

    def close_of(open_brace: int) -> int:
        return pairs.get(open_brace, len(code) - 1)

    def scan_fn_signature(open_paren: int) -> Optional[Tuple[int, int, int, bool]]:
        """Return (header_end, body_open, body_close, has_body) for a fn at open_paren."""
        close_paren = match_paren(code, open_paren)
        if close_paren < 0:
            return None
        scan = close_paren + 1
        brackets = 0
        while scan < len(code):
            char = code[scan]
            if char == "[":
                brackets += 1
            elif char == "]" and brackets > 0:
                brackets -= 1
            elif brackets == 0:
                if char == "{":
                    close = close_of(scan)
                    return scan, scan, close, True
                if char == ";":
                    # Array types such as -> [u8; 4] carry a semicolon inside
                    # brackets; only a top-level semicolon ends a declaration.
                    return scan + 1, -1, scan, False
            scan += 1
        return None

    def register_fn(
        match: re.Match,
        qn: str,
        kind: str,
        parent_id: Optional[str],
        context_class: Optional[str],
        container_end: int = 0,
    ) -> None:
        start = match.start()
        while start < len(code) and code[start] in " \t":
            start += 1
        name = match.group(1)
        open_paren = code.find("(", match.end())
        if open_paren < 0 or (container_end and open_paren >= container_end):
            return
        between = code[match.end() : open_paren]
        if "{" in between or ";" in between:
            return
        signature = scan_fn_signature(open_paren)
        if signature is None:
            return
        header_end, body_open, body_close, has_body = signature
        if container_end and has_body and body_close > container_end:
            return
        if not has_body:
            # Trait method declaration without a default body.
            if kind != "method" or parent_id is None:
                header_spans.append((start, header_end))
                return
            node_end = line_at(starts, max(start, header_end - 1))
            func_node = make_node(path, lang, kind, name, qn, line_at(starts, start), node_end)
            if not add_node(func_node):
                return
            local_edges.append(
                make_edge(parent_id, func_node["id"], "contains", path, line_at(starts, start), "exact")
            )
            header_spans.append((start, header_end))
            return
        func_node = make_node(
            path,
            lang,
            kind,
            name,
            qn,
            line_at(starts, start),
            line_at(starts, max(start, body_close)),
        )
        if not add_node(func_node):
            return
        if parent_id is not None:
            relation = "contains" if kind == "method" else "defines"
            local_edges.append(
                make_edge(parent_id, func_node["id"], relation, path, line_at(starts, start), "exact")
            )
        header_spans.append((start, body_open))
        body_spans.append((body_open + 1, body_close, func_node["id"], context_class))

    def scan_container_methods(
        body_open: int,
        body_close: int,
        container_qn: str,
        parent_id: str,
        context_class: str,
    ) -> None:
        body_offset = body_open + 1
        container_body = code[body_offset:body_close]
        if not container_body:
            return
        local_depths = depth_before(container_body)
        for match in FN_MEMBER_SCAN_RE.finditer(container_body):
            if local_depths[match.start()] != 0:
                continue
            if match.start() > 0:
                prev_char = container_body[match.start() - 1]
                if prev_char.isalnum() or prev_char in "_$":
                    continue
            name = match.group(1)
            qn = f"{container_qn}::{name}"
            # Convert offsets from container-relative to absolute by wrapping a shift.
            abs_start = body_offset + match.start()
            while abs_start < body_close and code[abs_start] in " \t":
                abs_start += 1
            open_paren = code.find("(", body_offset + match.end())
            if open_paren < 0 or open_paren >= body_close:
                continue
            between = code[body_offset + match.end() : open_paren]
            if "{" in between or ";" in between:
                continue
            signature = scan_fn_signature(open_paren)
            if signature is None:
                continue
            header_end, fn_open, fn_close, has_body = signature
            if has_body and fn_close > body_close:
                continue
            if has_body:
                func_node = make_node(
                    path,
                    lang,
                    "method",
                    name,
                    qn,
                    line_at(starts, abs_start),
                    line_at(starts, max(abs_start, fn_close)),
                )
                if not add_node(func_node):
                    continue
                local_edges.append(
                    make_edge(
                        parent_id,
                        func_node["id"],
                        "contains",
                        path,
                        line_at(starts, abs_start),
                        "exact",
                    )
                )
                header_spans.append((abs_start, fn_open))
                body_spans.append((fn_open + 1, fn_close, func_node["id"], context_class))
            else:
                func_node = make_node(
                    path,
                    lang,
                    "method",
                    name,
                    qn,
                    line_at(starts, abs_start),
                    line_at(starts, max(abs_start, header_end - 1)),
                )
                if not add_node(func_node):
                    continue
                local_edges.append(
                    make_edge(
                        parent_id,
                        func_node["id"],
                        "contains",
                        path,
                        line_at(starts, abs_start),
                        "exact",
                    )
                )
                header_spans.append((abs_start, header_end))

    # ---- Types: struct / enum (mapped to struct) / trait ---------------------------
    for match in TYPE_RE.finditer(code):
        start = match.start()
        if depths[start] != 0:
            continue
        keyword = match.group(1)
        name = match.group(2)
        kind = "trait" if keyword == "trait" else "struct"
        qn = f"{module_qn}::{name}"
        scan = match.end()
        open_brace = -1
        end_index = len(code) - 1
        while scan < len(code):
            char = code[scan]
            if char == "{":
                open_brace = scan
                end_index = close_of(scan)
                break
            if char == ";":
                end_index = scan
                break
            scan += 1
        type_node = make_node(
            path,
            lang,
            kind,
            name,
            qn,
            line_at(starts, start),
            line_at(starts, max(start, end_index)),
        )
        if not add_node(type_node):
            continue
        local_types[name] = type_node
        local_edges.append(
            make_edge(
                module_node["id"],
                type_node["id"],
                "defines",
                path,
                line_at(starts, start),
                "exact",
            )
        )
        if open_brace >= 0:
            header_spans.append((start, open_brace))
            if kind == "trait":
                scan_container_methods(open_brace, end_index, qn, type_node["id"], qn)
        else:
            header_spans.append((start, end_index + 1))

    # ---- Top-level functions -------------------------------------------------------
    for match in FN_TOP_RE.finditer(code):
        start = match.start()
        if depths[start] != 0:
            continue
        name = match.group(1)
        register_fn(match, f"{module_qn}::{name}", "function", module_node["id"], None)

    # ---- Impl blocks (inherent and trait impls) -----------------------------------
    for match in IMPL_RE.finditer(code):
        start = match.start()
        if depths[start] != 0:
            continue
        open_brace = match.end() - 1
        close_brace = close_of(open_brace)
        header = re.sub(r"\s+", " ", match.group(1)).strip()
        header = re.sub(r"\bwhere\b.*$", "", header).strip()
        trait_part = None
        type_part = header
        if re.search(r"\bfor\b", header):
            trait_part, type_part = re.split(r"\bfor\b", header, maxsplit=1)
            trait_part = trait_part.strip()
        type_name = _base_type_name(type_part)
        trait_name = _base_type_name(trait_part) if trait_part else None
        parent = local_types.get(type_name)
        if parent is not None:
            type_qn = parent["qualified_name"]
            parent_id = parent["id"]
            fallback_parent = parent_id
        else:
            type_qn = f"{module_qn}::{type_name}"
            parent_id = None
            fallback_parent = module_node["id"]
        header_spans.append((start, open_brace))
        if trait_name and parent is not None:
            inherits.append(
                {
                    "src": parent["id"],
                    "expr": trait_name,
                    "name": trait_name,
                    "line": line_at(starts, start),
                }
            )
        # Inline scan of impl methods, dropping contains edges if the type is unknown.
        before_edges = len(local_edges)
        scan_container_methods(
            open_brace,
            close_brace,
            type_qn,
            fallback_parent,
            type_qn,
        )
        if parent is None:
            # Re-point fallback edges at the module only when the parent was synthesized.
            for edge in local_edges[before_edges:]:
                if edge["src"] == module_node["id"]:
                    edge["kind"] = "defines"

    # ---- Imports: mod declarations and use trees ----------------------------------
    for match in MOD_DECL_RE.finditer(code):
        if depths[match.start()] != 0:
            continue
        name = match.group(1)
        imports.append(
            {
                "src": module_node["id"],
                "style": "rust_mod",
                "target": name,
                "line": line_at(starts, match.start()),
                "names": [{"name": None, "alias": name, "kind": "module"}],
            }
        )
    for match in USE_RE.finditer(noc):
        if depths[match.start()] != 0:
            continue
        raw = re.sub(r"\s+", " ", match.group(1)).strip()
        imports.append(
            {
                "src": module_node["id"],
                "style": "rust_use",
                "raw": raw,
                "paths": _parse_use_tree(raw),
                "line": line_at(starts, match.start()),
            }
        )

    # ---- Call sites ----------------------------------------------------------------
    for match in CALL_RE.finditer(code):
        expr = re.sub(r"\s+", "", match.group(1))
        if not expr:
            continue
        offset = match.start(1)
        first = re.split(r"::|\.", expr)[0]
        if first in RUST_CALL_SKIP:
            continue
        if any(hs <= offset < he for hs, he in header_spans):
            continue
        if any(a <= offset < b for a, b in attr_spans):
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
            continue
        parts = re.split(r"::|\.", expr)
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
