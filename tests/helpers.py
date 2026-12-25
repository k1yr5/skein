"""Shared helpers for the skein unittest suite."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple, Union

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_REPO = ROOT / "examples" / "sample-repo"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from skein.indexer import index_repo  # noqa: E402
from skein.model import detect_language  # noqa: E402
from skein.parsers import parse_file  # noqa: E402
from skein.resolver import resolve_graph  # noqa: E402


def project_env() -> Dict[str, str]:
    env = os.environ.copy()
    pythonpath = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(ROOT) + ((os.pathsep + pythonpath) if pythonpath else "")
    env.pop("SKEIN_DB", None)
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def copy_sample(destination: Union[str, Path]) -> Path:
    dest = Path(destination)
    shutil.copytree(
        SAMPLE_REPO,
        dest,
        ignore=shutil.ignore_patterns(".skein", "graph.html", "__pycache__", "*.pyc"),
    )
    return dest


def write_files(root: Union[str, Path], files: Dict[str, Union[str, bytes]]) -> Path:
    base = Path(root)
    for relative, content in files.items():
        path = base / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8", newline="\n")
    return base


def resolve_files(files: Dict[str, str]) -> Dict:
    facts = []
    for relative in sorted(files):
        lang = detect_language(relative)
        if lang is None:
            continue
        facts.append(parse_file(relative, files[relative], lang))
    return resolve_graph(facts)


def index_files(files: Dict[str, Union[str, bytes]], root: Union[str, Path], **kwargs) -> Tuple[Path, Dict]:
    base = write_files(root, files)
    result = index_repo(base, **kwargs)
    return base, result


def run_cli(args: Iterable[str], cwd: Union[str, Path], timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "skein", *list(args)],
        cwd=str(cwd),
        env=project_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def nodes_by_qn(graph: Dict) -> Dict[str, Dict]:
    return {node["qualified_name"]: node for node in graph["nodes"]}


def nodes_by_id(graph: Dict) -> Dict[str, Dict]:
    return {node["id"]: node for node in graph["nodes"]}


def edges_between(graph: Dict, src_qn: str, dst_qn: Optional[str] = None, kind: Optional[str] = None, dst_target: Optional[str] = None) -> List[Dict]:
    nodes = nodes_by_qn(graph)
    by_id = nodes_by_id(graph)
    found = []
    for edge in graph["edges"]:
        src = by_id[edge["src"]]["qualified_name"]
        if src != src_qn:
            continue
        if kind is not None and edge["kind"] != kind:
            continue
        if dst_qn is not None:
            if edge.get("dst") is None or by_id[edge["dst"]]["qualified_name"] != dst_qn:
                continue
        if dst_target is not None and edge.get("target") != dst_target:
            continue
        found.append(edge)
    return found
