"""Markdown / JSON / YAML documents become doc nodes with local link references."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional
from urllib.parse import unquote

from ..model import base_fact, make_edge, make_node
from .common import count_lines, line_at, line_index

MD_LINK_RE = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+[\"'][^)]*[\"'])?\)")
MD_HEADING_RE = re.compile(r"^ {0,3}#{1,6}[ \t]+(.*?)[ \t]*$")
MD_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
JSON_REF_RE = re.compile(r'"\$ref"\s*:\s*"([^"]+)"')
YAML_REF_RE = re.compile(r"""(?m)^[ \t]*(?:-[ \t]*)?\$ref:[ \t]*['"]?([^'"\s#]+)""")


def _markdown_title(text: str) -> Optional[str]:
    """Return the first ATX heading outside fenced code blocks, or ``None``."""

    fence: Optional[tuple[str, int]] = None
    for raw in text.splitlines():
        line = raw.rstrip("\r")
        fence_match = MD_FENCE_RE.match(line)
        if fence_match:
            run = fence_match.group(1)
            marker = (run[0], len(run))
            rest = line[fence_match.end() :]
            if fence is None:
                # A backtick fence's info string may not contain backticks, so
                # "```code```" on one line is an inline code span, not a fence.
                if not (run[0] == "`" and "`" in rest):
                    fence = marker
            elif marker[0] == fence[0] and marker[1] >= fence[1] and rest.strip() == "":
                fence = None
            continue
        if fence is not None:
            continue
        heading = MD_HEADING_RE.match(line)
        if not heading:
            continue
        # CommonMark: closing hashes only count when preceded by a space, so
        # "## C#" keeps its final hash while "## Title ##" becomes "Title".
        content = re.sub(r"[ \t]+#+[ \t]*\Z", "", heading.group(1)).rstrip(" \t")
        if content:
            return _clean_title(content)
    return None


def _clean_title(raw: str) -> str:
    text = raw.strip()
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = text.replace("`", "").replace("**", "").replace("__", "")
    return re.sub(r"\s+", " ", text).strip() or "Untitled"


def _is_local_ref(value: str) -> bool:
    value = value.strip().strip("<>")
    if not value or value.startswith("#"):
        return False
    lower = value.lower()
    for prefix in ("http://", "https://", "mailto:", "tel:", "data:", "ftp://", "//"):
        if lower.startswith(prefix):
            return False
    return True


def parse_doc(path: str, text: str, lang: str) -> Dict[str, Any]:
    line_count = count_lines(text)
    fact = base_fact(path, lang, line_count)
    starts = line_index(text)
    file_node = fact["nodes"][0]
    end_line = max(1, line_count)
    filename = path.rsplit("/", 1)[-1]

    title = filename
    if lang == "markdown":
        heading = _markdown_title(text)
        if heading:
            title = heading
    elif lang == "json":
        try:
            json.loads(text)
        except (ValueError, TypeError) as exc:
            fact["error"] = f"invalid JSON: {exc}"

    doc_node = make_node(path, lang, "doc", title, path, 1, end_line)
    fact["nodes"].append(doc_node)
    fact["local_edges"].append(
        make_edge(file_node["id"], doc_node["id"], "contains", path, 1, "exact")
    )
    refs: List[Dict[str, Any]] = fact["refs"]

    def add_ref(raw_value: str, offset: int) -> None:
        value = raw_value.strip().strip("<>")
        if not _is_local_ref(value):
            return
        path_part = unquote(value.split("#", 1)[0].split("?", 1)[0]).strip()
        if not path_part:
            return
        refs.append(
            {
                "src": doc_node["id"],
                "expr": path_part,
                "name": path_part.rsplit("/", 1)[-1],
                "line": line_at(starts, offset),
                "context_class": None,
            }
        )

    if lang == "markdown":
        for match in MD_LINK_RE.finditer(text):
            add_ref(match.group(1), match.start())
    elif lang == "json":
        for match in JSON_REF_RE.finditer(text):
            add_ref(match.group(1), match.start())
    elif lang == "yaml":
        for match in YAML_REF_RE.finditer(text):
            add_ref(match.group(1), match.start())

    return fact
