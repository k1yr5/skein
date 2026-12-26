"""C / C++ extractor: function-definition heuristic, call sites, and #include."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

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

C_CALL_SKIP = {
    "if",
    "for",
    "while",
    "switch",
    "return",
    "sizeof",
    "do",
    "else",
    "case",
    "goto",
    "break",
    "continue",
    "typedef",
    "struct",
    "union",
    "enum",
    "class",
    "namespace",
    "template",
    "catch",
    "throw",
    "try",
    "operator",
    "static_assert",
    "alignof",
    "decltype",
    "noexcept",
    "defined",
    "typeof",
    "__attribute__",
    "__declspec",
}

_C_IDENT = r"[^\W\d]\w*"
_C_NAME = r"(?:[^\W\d]|~)\w*"
CALL_RE = re.compile(rf"(?<![\w])({_C_IDENT}(?:\s*(?:->|\.)\s*{_C_IDENT})*)\s*\(")
FUNC_DEF_RE = re.compile(
    r"(?m)^[ \t]*(?:template[ \t]*<[^;{}\n]*>[ \t]*)?"
    r"(?!(?:if|for|while|switch|else|do|return|case|goto|sizeof|typedef|using|"
    r"namespace|template|catch|throw)\b)"
    r"(?P<prefix>(?:[^\W\d]|~)[\w:<>,*&~ \t]*?[ \t*&]+)"
    rf"(?P<name>{_C_NAME})\s*\((?P<params>[^;{{}}]*)\)\s*(?:const\s*)?(?:noexcept\s*)?"
    r"(?:->\s*[^;{}]+?)?\s*\{"
)
INCLUDE_RE = re.compile(r"""(?m)^[ \t]*#[ \t]*include[ \t]*(["<])([^">]+)[">]""")
CPP_ATTRIBUTE_RE = re.compile(r"\[\[[^\[\]]*\]\]")
EXTERN_C_RE = re.compile(r'\bextern\s+"C(?:\+\+)?"\s*\{')


def _blank_attributes(code: str) -> str:
    """Blank leading C++/GNU/MSVC attribute syntax, keeping offsets and newlines.

    ``[[nodiscard]] int f() {}``, ``__attribute__((unused)) int f() {}`` and
    ``__declspec(dllexport) int f() {}`` put a non-identifier token before the
    return type, which the function-definition pattern cannot see through.
    Replacing the attribute with spaces leaves the plain declaration behind.
    """

    chars = list(code)

    def blank(start: int, end: int) -> None:
        for pos in range(start, min(end, len(chars))):
            if chars[pos] not in "\r\n":
                chars[pos] = " "

    text = code
    for match in CPP_ATTRIBUTE_RE.finditer(text):
        blank(match.start(), match.end())
    text = "".join(chars)
    pos = 0
    while pos < len(text):
        marker = None
        for name in ("__attribute__", "__declspec"):
            found = text.find(name, pos)
            if found != -1 and (marker is None or found < marker[1]):
                marker = (name, found)
        if marker is None:
            break
        name, start = marker
        j = start + len(name)
        while j < len(text) and text[j] in " \t\r\n":
            j += 1
        if j >= len(text) or text[j] != "(":
            pos = start + len(name)
            continue
        if name == "__attribute__" and not text.startswith("((", j):
            pos = j
            continue
        close = match_paren(text, j)
        if close == -1:
            break
        blank(start, close + 1)
        text = "".join(chars)
        pos = close + 1
    return text


def parse_c(path: str, text: str, lang: str = "c") -> Dict[str, Any]:
    line_count = count_lines(text)
    fact = base_fact(path, lang, line_count)
    end_line = max(1, line_count)
    starts = line_index(text)
    file_node = fact["nodes"][0]

    code = mask_c_like(text, blank_strings=True, rust=False, backtick_strings=False)
    noc = mask_c_like(text, blank_strings=False, rust=False, backtick_strings=False)
    pairs = brace_pairs(code)
    depths = depth_before(code)

    module_qn = path.rsplit(".", 1)[0].replace("/", ".")
    module_name = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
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
    seen_ids = {node["id"] for node in nodes}
    header_spans: List[Tuple[int, int]] = []
    body_spans: List[Tuple[int, int, str]] = []

    def add_node(node: Dict[str, Any]) -> bool:
        if node["id"] in seen_ids:
            return False
        seen_ids.add(node["id"])
        nodes.append(node)
        return True

    # ---- Function definitions ------------------------------------------------------
    scan = _blank_attributes(code)
    extern_c_spans: List[Tuple[int, int, int]] = []
    for match in EXTERN_C_RE.finditer(noc):
        open_brace = match.end() - 1
        if depths[open_brace] == 0:
            extern_c_spans.append(
                (open_brace, pairs.get(open_brace, len(code) - 1), depths[open_brace] + 1)
            )

    for match in FUNC_DEF_RE.finditer(scan):
        start = match.start()
        in_extern_c = any(
            inner_depth == depths[start] and open_brace < start < close_brace
            for open_brace, close_brace, inner_depth in extern_c_spans
        )
        if depths[start] != 0 and not in_extern_c:
            continue
        open_brace = match.end() - 1
        close_brace = pairs.get(open_brace, len(code) - 1)
        name = match.group("name")
        qn = f"{module_qn}.{name}"
        func_node = make_node(
            path,
            lang,
            "function",
            name,
            qn,
            line_at(starts, start),
            line_at(starts, max(start, close_brace)),
        )
        if not add_node(func_node):
            continue
        local_edges.append(
            make_edge(
                module_node["id"],
                func_node["id"],
                "defines",
                path,
                line_at(starts, start),
                "exact",
            )
        )
        header_spans.append((start, open_brace))
        body_spans.append((open_brace + 1, close_brace, func_node["id"]))

    # ---- #include ------------------------------------------------------------------
    for match in INCLUDE_RE.finditer(noc):
        delimiter = match.group(1)
        imports.append(
            {
                "src": module_node["id"],
                "style": "c_include",
                "spec": match.group(2).strip(),
                "system": delimiter == "<",
                "line": line_at(starts, match.start()),
                "names": [],
            }
        )

    # ---- Calls ---------------------------------------------------------------------
    for match in CALL_RE.finditer(code):
        raw_expr = re.sub(r"\s+", "", match.group(1)).replace("->", ".")
        if not raw_expr:
            continue
        offset = match.start(1)
        first = raw_expr.split(".")[0]
        if first in C_CALL_SKIP:
            continue
        if any(hs <= offset < he for hs, he in header_spans):
            continue
        src_id = module_node["id"]
        best_len = None
        for bs, be, node_id_value in body_spans:
            if bs <= offset < be:
                span_len = be - bs
                if best_len is None or span_len < best_len:
                    best_len = span_len
                    src_id = node_id_value
        if best_len is None:
            # File-scope prototypes and declarations are not calls.
            continue
        parts = raw_expr.split(".")
        calls.append(
            {
                "src": src_id,
                "expr": raw_expr,
                "name": parts[-1],
                "line": line_at(starts, offset),
                "context_class": None,
            }
        )

    return fact
