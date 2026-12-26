"""JavaScript / TypeScript scanner using a comment/string-aware lexical mask."""

from __future__ import annotations

import heapq
import re
from bisect import bisect_right
from typing import Any, Dict, List, Optional, Tuple

from ..model import base_fact, make_edge, make_node
from .common import (
    brace_pairs,
    count_lines,
    depth_before,
    line_at,
    line_index,
    match_paren,
    normalize_expr,
)

JS_RESERVED = {
    "if",
    "for",
    "while",
    "switch",
    "catch",
    "with",
    "return",
    "function",
    "typeof",
    "instanceof",
    "new",
    "delete",
    "void",
    "throw",
    "await",
    "yield",
    "super",
    "import",
    "require",
    "do",
    "else",
    "case",
    "in",
    "of",
    "var",
    "let",
    "const",
    "class",
    "extends",
    "try",
    "finally",
    "break",
    "continue",
    "default",
    "export",
    "static",
    "async",
    "true",
    "false",
    "null",
    "this",
    "debugger",
    "constructor",
}

METHOD_RESERVED = (JS_RESERVED - {"constructor"}) | {"get", "set"}

# JavaScript identifiers may start with an ASCII letter, `_`, `$`, or any
# non-ASCII Unicode letter (CJK, Greek, accented Latin, ...); `_IDENT_START`
# matches a Unicode word character that is not a digit, plus `$`.
_IDENT = r"(?:[^\W\d]|\$)[\w$]*"


def _skip_quoted(text: str, start: int) -> int:
    quote = text[start]
    index = start + 1
    n = len(text)
    while index < n:
        if text[index] == "\\":
            index += 2
            continue
        if text[index] == quote:
            return index + 1
        index += 1
    return n


def _skip_template_plain(text: str, start: int) -> int:
    """Skip a template literal without trying to descend into interpolations."""
    index = start + 1
    n = len(text)
    while index < n:
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == "`":
            return index + 1
        index += 1
    return n


def _find_interpolation_end(text: str, open_brace: int) -> int:
    """Find the closing brace of a template interpolation."""
    depth = 0
    index = open_brace
    n = len(text)
    while index < n:
        char = text[index]
        if char == "/" and index + 1 < n and text[index + 1] == "/":
            end = text.find("\n", index + 2)
            index = n if end < 0 else end
            continue
        if char == "/" and index + 1 < n and text[index + 1] == "*":
            end = text.find("*/", index + 2)
            index = n if end < 0 else end + 2
            continue
        if char in ('"', "'"):
            index = _skip_quoted(text, index)
            continue
        if char == "`":
            index = _skip_template_plain(text, index)
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return -1


def _regex_allowed(text: str, index: int) -> bool:
    probe = index - 1
    while probe >= 0 and text[probe] in " \t\r\n":
        probe -= 1
    if probe < 0:
        return True
    prev = text[probe]
    if prev in "=(:,[!&|?{};~+-*%^<>":
        return True
    if prev.isalnum() or prev in "_$":
        end = probe + 1
        start = probe
        while start >= 0 and (text[start].isalnum() or text[start] in "_$"):
            start -= 1
        word = text[start + 1 : end]
        return word in {
            "return",
            "case",
            "typeof",
            "in",
            "of",
            "delete",
            "void",
            "throw",
            "new",
            "yield",
            "await",
            "else",
            "do",
        }
    return False


def mask_js(text: str, keep_strings: bool = False) -> str:
    """Blank JS/TS comments, and optionally string/regex/template literals.

    Template literal text is blanked while ``${...}`` expressions stay scannable.
    The returned string always has the same length as the input.
    """
    out = list(text)
    n = len(text)
    i = 0
    while i < n:
        char = text[i]
        if char == "/" and i + 1 < n and text[i + 1] == "/":
            end = text.find("\n", i + 2)
            if end < 0:
                end = n
            for pos in range(i, end):
                out[pos] = " "
            i = end
            continue
        if char == "/" and i + 1 < n and text[i + 1] == "*":
            close = text.find("*/", i + 2)
            end = n if close < 0 else close + 2
            for pos in range(i, end):
                if out[pos] not in "\r\n":
                    out[pos] = " "
            i = end
            continue
        if char in ('"', "'"):
            end = _skip_quoted(text, i)
            if not keep_strings:
                for pos in range(i, end):
                    if out[pos] not in "\r\n":
                        out[pos] = " "
            i = end
            continue
        if char == "`":
            if keep_strings:
                i = _skip_template_plain(text, i)
                continue
            out[i] = " "
            j = i + 1
            while j < n:
                ch = text[j]
                if ch == "\\":
                    for pos in (j, j + 1):
                        if pos < n and out[pos] not in "\r\n":
                            out[pos] = " "
                    j += 2
                    continue
                if ch == "`":
                    out[j] = " "
                    j += 1
                    break
                if ch == "$" and j + 1 < n and text[j + 1] == "{":
                    close = _find_interpolation_end(text, j + 1)
                    out[j] = " "
                    if close < 0:
                        j += 2
                        continue
                    inner_start = j + 1
                    inner = text[inner_start : close + 1]
                    out[inner_start : close + 1] = list(mask_js(inner, keep_strings=False))
                    j = close + 1
                    continue
                if ch not in "\r\n":
                    out[j] = " "
                j += 1
            i = j
            continue
        if char == "/" and _regex_allowed(text, i):
            j = i + 1
            in_class = False
            found = False
            while j < n and text[j] != "\n":
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == "[":
                    in_class = True
                elif text[j] == "]":
                    in_class = False
                elif text[j] == "/" and not in_class:
                    found = True
                    j += 1
                    break
                j += 1
            if found:
                if not keep_strings:
                    for pos in range(i, j):
                        if out[pos] not in "\r\n":
                            out[pos] = " "
                i = j
                continue
        i += 1
    return "".join(out)


def _find_match_end(code: str, start: int) -> int:
    """End offset of a statement starting at ``start`` (semicolon or line end)."""
    depth = 0
    i = start
    n = len(code)
    while i < n:
        char = code[i]
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth = max(0, depth - 1)
        elif char == ";" and depth == 0:
            return i
        elif char == "\n" and depth == 0:
            return i
        i += 1
    return n


def _parse_import_clause(clause: str) -> List[Dict[str, str]]:
    names: List[Dict[str, str]] = []
    clause = clause.strip()
    clause = re.sub(r"^type\s+", "", clause).strip()
    if not clause:
        return names
    rest = clause
    match = re.match(rf"^({_IDENT})\s*(?:,\s*(.*))?$", clause, re.S)
    if match and not clause.startswith(("{", "*")):
        names.append({"imported": "default", "local": match.group(1), "kind": "default"})
        rest = (match.group(2) or "").strip()
    if not rest:
        return names
    if rest.startswith("*"):
        ns = re.match(rf"^\*\s*as\s+({_IDENT})", rest)
        if ns:
            names.append({"imported": "*", "local": ns.group(1), "kind": "namespace"})
        return names
    if rest.startswith("{"):
        end = rest.rfind("}")
        inner = rest[1:end] if end > 0 else rest[1:]
        for item in inner.split(","):
            item = item.strip()
            if not item:
                continue
            item = re.sub(r"^type\s+", "", item).strip()
            named = re.match(rf"^({_IDENT})(?:\s+as\s+({_IDENT}))?$", item)
            if named:
                names.append(
                    {
                        "imported": named.group(1),
                        "local": named.group(2) or named.group(1),
                        "kind": "named",
                    }
                )
    return names


def _parse_require_lhs(lhs: str) -> List[Dict[str, str]]:
    lhs = lhs.strip()
    if lhs.startswith("{"):
        end = lhs.rfind("}")
        inner = lhs[1:end] if end > 0 else lhs[1:]
        names = []
        for item in inner.split(","):
            item = item.strip()
            if not item:
                continue
            item = re.sub(r"^type\s+", "", item).strip()
            pair = re.match(rf"^({_IDENT})\s*:\s*({_IDENT})$", item)
            if pair:
                names.append({"imported": pair.group(1), "local": pair.group(2), "kind": "named"})
            elif re.match(rf"^{_IDENT}$", item):
                names.append({"imported": item, "local": item, "kind": "named"})
        return names
    if re.match(rf"^{_IDENT}$", lhs):
        return [{"imported": "*", "local": lhs, "kind": "namespace"}]
    return []


FUNC_DECL_RE = re.compile(
    rf"(?<![\w$.])(?:export\s+(?:default\s+)?)?(?:declare\s+)?(?:async\s+)?function\s*\*?\s*({_IDENT})\s*\("
)
CLASS_DECL_RE = re.compile(
    rf"(?<![\w$.])(?:export\s+(?:default\s+)?)?(?:abstract\s+)?class\s+({_IDENT})"
    rf"(?:\s*<[^>{{;]*>)?(?:\s+extends\s+({_IDENT}(?:\s*\.\s*{_IDENT})*(?:\s*<[^>{{;]*>)?))?[^{{;]*\{{"
)
ARROW_DECL_RE = re.compile(
    rf"(?<![\w$.])(?:export\s+)?(?:const|let|var)\s+({_IDENT})\s*(?::[^=;\n]+)?=\s*(?:async\s+)?"
    rf"(?:function\s*\*?\s*(?:{_IDENT})?\s*\([^)]*\)|\([^)]*\)\s*(?::[^=;\n]+)?=>|{_IDENT}\s*=>)"
)
METHOD_RE = re.compile(
    rf"(?:(?:public|private|protected|static|async|readonly|abstract|override|declare|get|set)\s+)*"
    rf"({_IDENT})\s*\??\s*(?:<[^>{{}}()]*>)?\s*\("
)
CALL_RE = re.compile(
    rf"(?<![\w$])({_IDENT}(?:\s*\??\.\s*{_IDENT})*)\s*(?:<[^<>()\n]*>)?\s*\("
)
IMPORT_RE = re.compile(
    rf"""(?m)^[ \t]*import\s+(?:type\s+)?((?:{_IDENT}\s*,\s*)?(?:\*\s*as\s+{_IDENT}|\{{[^}}]*\}})|{_IDENT})\s+from\s+['"]([^'"]+)['"]""",
    re.S,
)
SIDE_IMPORT_RE = re.compile(r"""(?m)^[ \t]*import\s+['"]([^'"]+)['"]""")
EXPORT_FROM_RE = re.compile(
    rf"""(?m)^[ \t]*export\s+(?:type\s+)?(\*(?:\s+as\s+{_IDENT})?|\{{[^}}]*\}})\s+from\s+['"]([^'"]+)['"]""",
    re.S,
)
REQUIRE_RE = re.compile(
    rf"""(?:^|[;\n{{}}])[ \t]*(?:(?:const|let|var)\s+({_IDENT}|\{{[^}}]+\}})\s*=\s*)?require\(\s*['"]([^'"]+)['"]\s*\)""",
    re.M,
)
EXPORT_DEFAULT_REF_RE = re.compile(rf"(?m)^[ \t]*export\s+default\s+({_IDENT})\s*;")

# TypeScript interfaces are trait-like; map them to the shared trait kind.
# They are indexed as lightweight nodes without a body scan.
INTERFACE_RE = re.compile(
    rf"(?<![\w$.])(?:export\s+)?interface\s+({_IDENT})(?:\s*<[^>{{;]*>)?(?:\s+extends\s+([^{{;]+))?\s*\{{"
)


def _at_stmt_start(code: str, start: int) -> bool:
    """True when only whitespace or a statement terminator precedes ``start`` on its line.

    Scans backwards over spaces/tabs instead of slicing and stripping the whole
    line prefix; minified single-line bundles call this once per declaration.
    """
    index = start - 1
    while index >= 0 and code[index] in " \t\r":
        index -= 1
    if index < 0 or code[index] == "\n":
        return True
    return code[index] in ";}"


def _build_interval_index(spans: List[Tuple[int, int]]) -> Tuple[List[int], List[int]]:
    """Build O(log n) containment index for arbitrary [start, end) spans."""
    ordered = sorted((int(start), int(end)) for start, end in spans if end > start)
    starts: List[int] = []
    prefix_max_end: List[int] = []
    for start, end in ordered:
        starts.append(start)
        prefix_max_end.append(max(end, prefix_max_end[-1]) if prefix_max_end else end)
    return starts, prefix_max_end


def _interval_contains(index: Tuple[List[int], List[int]], offset: int) -> bool:
    starts, prefix_max_end = index
    if not starts:
        return False
    position = bisect_right(starts, offset) - 1
    return position >= 0 and offset < prefix_max_end[position]


def _previous_nonspace(code: str, index: int) -> int:
    probe = index - 1
    while probe >= 0 and code[probe] in " \t\r\n":
        probe -= 1
    return probe


def _next_nonspace(code: str, index: int) -> int:
    probe = index
    length = len(code)
    while probe < length and code[probe] in " \t\r\n":
        probe += 1
    return probe


def _scan_balanced_statement(code: str, pos: int) -> int:
    """End offset (exclusive) of a TypeScript statement/type expression.

    Stops at a top-level semicolon, at a newline where the expression is
    syntactically complete (ASI), before an enclosing ``}``, or at EOF.
    Delimiters inside braces/parens/brackets (type literals, parameter lists,
    generic object types) do not terminate the scan.
    """
    n = len(code)
    index = pos
    brace = paren = bracket = 0
    while index < n:
        char = code[index]
        if char == "{":
            brace += 1
        elif char == "}":
            if brace == 0 and paren == 0 and bracket == 0:
                return index
            brace = max(0, brace - 1)
        elif char == "(":
            paren += 1
        elif char == ")":
            if paren == 0 and brace == 0 and bracket == 0:
                return index
            paren = max(0, paren - 1)
        elif char == "[":
            bracket += 1
        elif char == "]":
            if bracket == 0 and brace == 0 and paren == 0:
                return index
            bracket = max(0, bracket - 1)
        elif char == ";" and brace == 0 and paren == 0 and bracket == 0:
            return index + 1
        elif char == "\n" and brace == 0 and paren == 0 and bracket == 0:
            prev_index = _previous_nonspace(code, index)
            prev = code[prev_index] if prev_index >= 0 else ""
            next_index = _next_nonspace(code, index + 1)
            if next_index >= n:
                return index
            nxt = code[next_index]
            previous_is_arrow = prev == ">" and prev_index > 0 and code[prev_index - 1] == "="
            continuation = (
                prev in "=|&,:(<[+-*/"
                or previous_is_arrow
                or nxt in "|&.?:=>"
            )
            if continuation:
                index = next_index
                continue
            return index
        index += 1
    return n


def _find_function_body(
    code: str, pos: int, pairs: Dict[int, int]
) -> Tuple[int, int]:
    """Locate the executable body brace of a TS/JS function or method.

    ``pos`` is the offset right after the parameter list's closing paren.
    Returns ``(open_brace, end)``: ``open_brace`` is ``-1`` for a body-less
    signature/overload/ambient declaration, in which case ``end`` is the end of
    that declaration. Type-literal braces in a return type annotation (for
    example ``: { run(): void }`` or a function type returning an object type)
    are skipped rather than mistaken for the body.
    """
    n = len(code)
    index = pos
    paren = bracket = 0
    while index < n:
        char = code[index]
        if char == "(":
            paren += 1
        elif char == ")":
            if paren == 0 and bracket == 0:
                return -1, index
            paren = max(0, paren - 1)
        elif char == "[":
            bracket += 1
        elif char == "]":
            if bracket == 0 and paren == 0:
                return -1, index
            bracket = max(0, bracket - 1)
        elif char == ";" and paren == 0 and bracket == 0:
            return -1, index + 1
        elif char == "{" and paren == 0 and bracket == 0:
            prev_index = _previous_nonspace(code, index)
            prev = code[prev_index] if prev_index >= 0 else ""
            previous_is_arrow = prev == ">" and prev_index > 0 and code[prev_index - 1] == "="
            if prev in ":<|&,([" or previous_is_arrow:
                # A type-literal brace in the return type annotation, not the body.
                close = pairs.get(index)
                if close is None:
                    return -1, index
                index = close + 1
                continue
            return index, index
        elif char == "\n" and paren == 0 and bracket == 0:
            next_index = _next_nonspace(code, index + 1)
            if next_index >= n:
                return -1, index
            prev_index = _previous_nonspace(code, index)
            prev = code[prev_index] if prev_index >= 0 else ""
            nxt = code[next_index]
            previous_is_arrow = prev == ">" and prev_index > 0 and code[prev_index - 1] == "="
            if nxt == "{":
                # Allman-style body on the next line.
                index = next_index
                continue
            if prev in "|&,:(<[" or previous_is_arrow or nxt in "|&.?>":
                # Return type continued on the following line.
                index = next_index
                continue
            return -1, index
        index += 1
    return -1, n


def _find_block_body_brace(code: str, pos: int) -> int:
    """First top-level ``{`` after ``pos`` (for ambient class/interface/namespace)."""
    n = len(code)
    index = pos
    paren = bracket = 0
    while index < n:
        char = code[index]
        if char == "(":
            paren += 1
        elif char == ")":
            paren = max(0, paren - 1)
        elif char == "[":
            bracket += 1
        elif char == "]":
            bracket = max(0, bracket - 1)
        elif char == "{" and paren == 0 and bracket == 0:
            return index
        elif char == ";" and paren == 0 and bracket == 0:
            return -1
        index += 1
    return -1


_AMBIENT_DECL_RE = re.compile(
    rf"(?<![\w$.])(?:export\s+)?declare\s+(?:(abstract)\s+)?"
    rf"(class|function|interface|type|const|let|var|enum|namespace|module|global|async)\b"
)
_TYPE_ALIAS_HEAD_RE = re.compile(rf"(?<![\w$.])(?:export\s+)?type\s+{_IDENT}\b")
_INTERFACE_DECL_RE = re.compile(
    rf"(?<![\w$.])(?:export\s+(?:default\s+)?)?interface\s+{_IDENT}"
    rf"(?:\s*<[^>{{;]*>)?(?:\s+extends\s+[^{{;]+)?\s*\{{"
)


def _type_alias_equals(code: str, pos: int) -> int:
    """Offset of the ``=`` after ``type Name<...>``, or -1 when this is not a type alias."""
    length = len(code)
    index = _next_nonspace(code, pos)
    if index < length and code[index] == "<":
        depth = 0
        while index < length:
            char = code[index]
            if char == "<":
                depth += 1
            elif char == ">":
                depth -= 1
                if depth == 0:
                    index += 1
                    break
            elif char in ";{}":
                return -1
            index += 1
        index = _next_nonspace(code, index)
    if index < length and code[index] == "=":
        # Do not confuse a comparison or arrow token with the alias assignment.
        if index + 1 < length and code[index + 1] == ">":
            return -1
        return index
    return -1


def _collect_non_callable_spans(
    code: str,
    pairs: Dict[int, int],
    path: str,
) -> List[Tuple[int, int]]:
    """Declaration/type regions that can contain call-shaped syntax but never calls."""
    spans: List[Tuple[int, int]] = []
    length = len(code)
    if path.lower().endswith(".d.ts"):
        # Ambient declaration files contain no executable statements.
        return [(0, length + 1)]

    # TypeScript interfaces: bodies plus extends/type-parameter headers.
    for match in _INTERFACE_DECL_RE.finditer(code):
        start = match.start()
        if not _at_stmt_start(code, start):
            continue
        open_brace = match.end() - 1
        close_brace = pairs.get(open_brace, length - 1)
        spans.append((start, close_brace + 1))

    # Type aliases: `type X = ...;` (including object type literals / function types).
    for match in _TYPE_ALIAS_HEAD_RE.finditer(code):
        start = match.start()
        if not _at_stmt_start(code, start):
            continue
        equals = _type_alias_equals(code, match.end())
        if equals < 0:
            continue
        end = _scan_balanced_statement(code, equals + 1)
        spans.append((start, end))

    # Ambient (`declare ...`) declarations: functions, classes, namespaces, consts, types.
    block_keywords = {"class", "interface", "enum", "namespace", "module", "global"}
    for match in _AMBIENT_DECL_RE.finditer(code):
        start = match.start()
        if not _at_stmt_start(code, start):
            continue
        keyword = match.group(2)
        end = -1
        if keyword in block_keywords:
            open_brace = _find_block_body_brace(code, match.end())
            if open_brace >= 0:
                end = pairs.get(open_brace, length - 1) + 1
        if end < 0:
            end = _scan_balanced_statement(code, match.end())
        spans.append((start, end))
    return spans


def parse_js(path: str, text: str, lang: str = "typescript") -> Dict[str, Any]:
    line_count = count_lines(text)
    fact = base_fact(path, lang, line_count)
    end_line = max(1, line_count)
    starts = line_index(text)
    file_node = fact["nodes"][0]

    module_qn = path.rsplit(".", 1)[0]
    module_name = module_qn.rsplit("/", 1)[-1]
    module_node = make_node(path, lang, "module", module_name, module_qn, 1, end_line)
    fact["module_qn"] = module_qn
    fact["module_id"] = module_node["id"]
    fact["nodes"].append(module_node)
    fact["local_edges"].append(
        make_edge(file_node["id"], module_node["id"], "contains", path, 1, "exact")
    )

    code = mask_js(text, keep_strings=False)
    noc = mask_js(text, keep_strings=True)
    pairs = brace_pairs(code)
    depths = depth_before(code)

    nodes: List[Dict[str, Any]] = fact["nodes"]
    local_edges: List[Dict[str, Any]] = fact["local_edges"]
    imports: List[Dict[str, Any]] = fact["imports"]
    calls: List[Dict[str, Any]] = fact["calls"]
    inherits: List[Dict[str, Any]] = fact["inherits"]
    seen_ids = {node["id"] for node in nodes}
    symbols: List[Dict[str, Any]] = []
    header_spans: List[Tuple[int, int]] = []
    body_spans: List[Tuple[int, int, str, Optional[str]]] = []
    non_callable_spans: List[Tuple[int, int]] = []
    top_level_names: Dict[str, Dict[str, Any]] = {}

    def add_node(node: Dict[str, Any]) -> bool:
        if node["id"] in seen_ids:
            return False
        seen_ids.add(node["id"])
        nodes.append(node)
        return True

    def close_of(open_brace: int) -> int:
        return pairs.get(open_brace, len(code) - 1)

    # ---- Classes and their methods -------------------------------------------------
    class_spans: List[Tuple[int, int]] = []
    for match in CLASS_DECL_RE.finditer(code):
        start = match.start()
        if depths[start] != 0 or not _at_stmt_start(code, start):
            continue
        open_brace = match.end() - 1
        close_brace = close_of(open_brace)
        name = match.group(1)
        qn = f"{module_qn}.{name}"
        class_node = make_node(
            path,
            lang,
            "class",
            name,
            qn,
            line_at(starts, start),
            line_at(starts, max(start, close_brace)),
        )
        class_spans.append((start, close_brace))
        if not add_node(class_node):
            continue
        top_level_names[name] = class_node
        local_edges.append(
            make_edge(
                module_node["id"], class_node["id"], "defines", path, class_node["line_start"], "exact"
            )
        )
        header_spans.append((start, open_brace))
        symbols.append({"node": class_node, "kind": "class", "body": None, "class_qn": None})
        if "default" in match.group(0)[: match.start(1) - start]:
            fact["default_export"] = qn
        base = match.group(2)
        if base:
            cleaned = re.sub(r"\s+", "", re.sub(r"<.*$", "", base)).strip()
            inherits.append(
                {
                    "src": class_node["id"],
                    "expr": cleaned,
                    "name": cleaned.split(".")[-1],
                    "line": line_at(starts, start),
                }
            )

        # Scan direct class members.
        body_offset = open_brace + 1
        class_body = code[body_offset:close_brace]
        local_depths = depth_before(class_body)
        for method_match in METHOD_RE.finditer(class_body):
            m_start = method_match.start()
            if local_depths[m_start] != 0:
                continue
            name_pos = method_match.start(1)
            # Skip decorator calls such as @foo(...) on the line above.
            probe = body_offset + name_pos - 1
            while probe > body_offset and code[probe] in " \t":
                probe -= 1
            if code[probe] == "@":
                continue
            method_name = method_match.group(1)
            if method_name in METHOD_RESERVED:
                continue
            open_paren = body_offset + method_match.end() - 1
            close_paren = match_paren(code, open_paren, close_brace)
            if close_paren < 0:
                continue
            # Skip TypeScript return-type literals and body-less signatures
            # (abstract/overload/ambient methods).
            brace, _ = _find_function_body(code, close_paren + 1, pairs)
            if brace < 0 or brace >= close_brace:
                continue
            method_close = close_of(brace)
            if method_close > close_brace:
                continue
            abs_start = body_offset + m_start
            while abs_start < brace and code[abs_start] in " \t\r\n":
                abs_start += 1
            method_qn = f"{qn}.{method_name}"
            method_node = make_node(
                path,
                lang,
                "method",
                method_name,
                method_qn,
                line_at(starts, abs_start),
                line_at(starts, method_close),
            )
            if not add_node(method_node):
                continue
            local_edges.append(
                make_edge(
                    class_node["id"],
                    method_node["id"],
                    "contains",
                    path,
                    method_node["line_start"],
                    "exact",
                )
            )
            header_spans.append((abs_start, brace))
            body_spans.append((brace + 1, method_close, method_node["id"], qn))
            symbols.append(
                {
                    "node": method_node,
                    "kind": "method",
                    "body": (brace + 1, method_close),
                    "class_qn": qn,
                }
            )

    # ---- Top-level function declarations ------------------------------------------
    for match in FUNC_DECL_RE.finditer(code):
        start = match.start()
        if depths[start] != 0 or not _at_stmt_start(code, start):
            continue
        open_paren = match.end() - 1
        close_paren = match_paren(code, open_paren)
        if close_paren < 0:
            continue
        open_brace, declaration_end = _find_function_body(code, close_paren + 1, pairs)
        if open_brace < 0:
            # Ambient (`declare function`), overload, or otherwise body-less
            # signature: parameter/return types must never become call edges.
            non_callable_spans.append((start, declaration_end))
            continue
        close_brace = close_of(open_brace)
        name = match.group(1)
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
        top_level_names[name] = func_node
        local_edges.append(
            make_edge(
                module_node["id"],
                func_node["id"],
                "defines",
                path,
                func_node["line_start"],
                "exact",
            )
        )
        header_spans.append((start, open_brace))
        body_spans.append((open_brace + 1, close_brace, func_node["id"], None))
        symbols.append(
            {
                "node": func_node,
                "kind": "function",
                "body": (open_brace + 1, close_brace),
                "class_qn": None,
            }
        )
        prefix = code[start : match.start(1)]
        if "default" in prefix:
            fact["default_export"] = qn

    # ---- Top-level const/let arrow or function expressions ------------------------
    for match in ARROW_DECL_RE.finditer(code):
        start = match.start()
        if depths[start] != 0 or not _at_stmt_start(code, start):
            continue
        name = match.group(1)
        matched = match.group(0)
        is_function_expr = "function" in matched
        body_start = match.end()
        if is_function_expr:
            open_brace, _ = _find_function_body(code, match.end(), pairs)
            if open_brace < 0:
                continue
            body_start = open_brace + 1
            body_end = close_of(open_brace)
            header_end = open_brace
            end_offset = body_end
        else:
            probe = match.end()
            while probe < len(code) and code[probe] in " \t":
                probe += 1
            if probe < len(code) and code[probe] == "{":
                open_brace = probe
                body_end = close_of(open_brace)
                body_start = open_brace + 1
                header_end = open_brace
                end_offset = body_end
            else:
                expr_start = probe
                expr_end = _find_match_end(code, expr_start)
                body_start = expr_start
                body_end = expr_end
                header_end = expr_start
                end_offset = max(expr_start, expr_end - 1)
        qn = f"{module_qn}.{name}"
        func_node = make_node(
            path,
            lang,
            "function",
            name,
            qn,
            line_at(starts, start),
            line_at(starts, max(start, end_offset)),
        )
        if not add_node(func_node):
            continue
        top_level_names[name] = func_node
        local_edges.append(
            make_edge(
                module_node["id"],
                func_node["id"],
                "defines",
                path,
                func_node["line_start"],
                "exact",
            )
        )
        header_spans.append((start, header_end))
        body_spans.append((body_start, body_end, func_node["id"], None))
        symbols.append(
            {
                "node": func_node,
                "kind": "function",
                "body": (body_start, body_end),
                "class_qn": None,
            }
        )

    # ---- TypeScript interfaces (mapped to trait) ----------------------------------
    for match in INTERFACE_RE.finditer(code):
        start = match.start()
        if depths[start] != 0 or not _at_stmt_start(code, start):
            continue
        open_brace = match.end() - 1
        close_brace = close_of(open_brace)
        name = match.group(1)
        qn = f"{module_qn}.{name}"
        trait_node = make_node(
            path,
            lang,
            "trait",
            name,
            qn,
            line_at(starts, start),
            line_at(starts, max(start, close_brace)),
        )
        if not add_node(trait_node):
            continue
        local_edges.append(
            make_edge(
                module_node["id"],
                trait_node["id"],
                "defines",
                path,
                trait_node["line_start"],
                "exact",
            )
        )
        header_spans.append((start, open_brace))
        symbols.append({"node": trait_node, "kind": "trait", "body": (open_brace + 1, close_brace), "class_qn": None})
        extends = match.group(2)
        if extends:
            for base in extends.split(","):
                cleaned = re.sub(r"<.*$", "", base.strip()).strip()
                if cleaned:
                    inherits.append(
                        {
                            "src": trait_node["id"],
                            "expr": cleaned,
                            "name": cleaned.split(".")[-1],
                            "line": line_at(starts, start),
                        }
                    )

    # ---- Imports / requires / re-exports ------------------------------------------
    def add_import(style: str, spec: str, names: List[Dict[str, str]], line: int, reexport: bool = False):
        imports.append(
            {
                "src": module_node["id"],
                "style": style,
                "spec": spec,
                "line": line,
                "names": names,
                "reexport": reexport,
            }
        )

    for match in IMPORT_RE.finditer(noc):
        clause = match.group(1)
        spec = match.group(2)
        add_import("js", spec, _parse_import_clause(clause), line_at(starts, match.start()))
    for match in SIDE_IMPORT_RE.finditer(noc):
        add_import("js", match.group(1), [], line_at(starts, match.start()))
    for match in EXPORT_FROM_RE.finditer(noc):
        clause = match.group(1)
        spec = match.group(2)
        names: List[Dict[str, str]] = []
        if clause.startswith("{"):
            end = clause.rfind("}")
            inner = clause[1:end] if end > 0 else clause[1:]
            for item in inner.split(","):
                item = re.sub(r"^type\s+", "", item.strip()).strip()
                if not item:
                    continue
                pair = re.match(rf"^({_IDENT})(?:\s+as\s+({_IDENT}))?$", item)
                if pair:
                    names.append(
                        {
                            "imported": pair.group(1),
                            "local": pair.group(2) or pair.group(1),
                            "kind": "named",
                        }
                    )
        add_import("js", spec, names, line_at(starts, match.start()), reexport=True)
    for match in REQUIRE_RE.finditer(noc):
        lhs = match.group(1)
        spec = match.group(2)
        names = _parse_require_lhs(lhs) if lhs else []
        line_offset = match.start(1) if lhs is not None else match.start(2)
        add_import("js", spec, names, line_at(starts, line_offset))

    # export default <identifier>;
    default_ref = EXPORT_DEFAULT_REF_RE.search(noc)
    if default_ref and not fact["default_export"]:
        target_name = default_ref.group(1)
        if target_name in top_level_names:
            fact["default_export"] = top_level_names[target_name]["qualified_name"]

    # ---- Call sites ----------------------------------------------------------------
    # Sweep call matches in source order. Header/class/non-callable containment is
    # O(log n) and the innermost containing function/method body is maintained with
    # a lazy heap, keeping minified single-line bundles near-linear.
    non_callable_spans.extend(_collect_non_callable_spans(code, pairs, path))
    header_index = _build_interval_index(header_spans)
    non_callable_index = _build_interval_index(non_callable_spans)
    class_index = _build_interval_index([(start, end + 1) for start, end in class_spans])
    body_sorted = sorted(
        ((bs, be, node_id_value, class_qn) for bs, be, node_id_value, class_qn in body_spans if be > bs),
        key=lambda item: (item[0], item[2]),
    )
    body_heap: List[Tuple[int, int, int, str, Optional[str]]] = []
    body_cursor = 0

    for match in CALL_RE.finditer(code):
        expr = normalize_expr(match.group(1))
        if not expr:
            continue
        offset = match.start(1)
        parts = expr.split(".")
        first = parts[0]
        # `this.method()` and `super.method()` are kept so the resolver can tie
        # them to the enclosing class via context_class. Bare keyword calls
        # (`super()`) and field chains (`this.cache.get`) are still skipped.
        if first in JS_RESERVED and not (first in ("this", "super") and len(parts) == 2):
            continue
        if _interval_contains(header_index, offset):
            continue
        if _interval_contains(non_callable_index, offset):
            continue
        while body_cursor < len(body_sorted) and body_sorted[body_cursor][0] <= offset:
            bs, be, node_id_value, class_qn = body_sorted[body_cursor]
            heapq.heappush(body_heap, (be - bs, body_cursor, be, node_id_value, class_qn))
            body_cursor += 1
        while body_heap and body_heap[0][2] <= offset:
            heapq.heappop(body_heap)
        active_body = body_heap[0] if body_heap else None
        # A call inside a class span (class body or extends header) only belongs to
        # a symbol when it is inside one of that class's method/function bodies.
        if active_body is None and _interval_contains(class_index, offset):
            continue
        if active_body is not None:
            src_id = active_body[3]
            context_class: Optional[str] = active_body[4]
        else:
            src_id = module_node["id"]
            context_class = None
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
