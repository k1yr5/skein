"""Markdown / JSON / YAML documents become doc nodes with local link references."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List
from urllib.parse import unquote

from ..model import base_fact, make_edge, make_node
from .common import count_lines, line_at, line_index

MD_LINK_RE = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+[\"'][^)]*[\"'])?\)")
MD_HEADING_RE = re.compile(r"(?m)^#{1,6}\s+(.+?)\s*#*\s*$")
JSON_REF_RE = re.compile(r'"\$ref"\s*:\s*"([^"]+)"')
YAML_REF_RE = re.compile(r"""(?m)^[ \t]*(?:-[ \t]*)?\$ref:[ \t]*['"]?([^'"\s#]+)""")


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
        heading = MD_HEADING_RE.search(text)
        if heading:
            title = _clean_title(heading.group(1))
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
