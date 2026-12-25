"""Incremental, content-hash-based repository indexer."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from .errors import SkeinError
from .ignore import discover_files
from .model import base_fact, detect_language
from .parsers import parse_file
from .parsers.common import count_lines
from .resolver import resolve_graph
from .storage import (
    default_db_path,
    load_existing_files,
    read_stats,
    write_graph,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _safe_path_exists(path: Path) -> bool:
    try:
        return path.exists()
    except OSError:
        return False


def parse_repository_file(path: Path, rel: str, lang: str, raw: Optional[bytes] = None) -> Dict[str, Any]:
    """Read, decode, and parse one file, never letting a parser error abort indexing."""
    if raw is None:
        raw = path.read_bytes()
    text = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    try:
        return parse_file(rel, text, lang)
    except Exception as exc:  # defensive: a malformed file becomes a file-only fact
        fact = base_fact(rel, lang, count_lines(text))
        fact["error"] = f"{type(exc).__name__}: {exc}"
        return fact


def index_repo(
    root: Optional[str | Path] = None,
    *,
    force: bool = False,
    exclude: Optional[Sequence[str]] = None,
    db_path: Optional[str] = None,
    progress: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Index a repository. Unchanged files are skipped by SHA-256 content hash."""
    started = time.perf_counter()
    root_path = Path(root or ".").expanduser().resolve()
    if not root_path.exists():
        raise SkeinError(f"Path does not exist: {root_path}")
    if not root_path.is_dir():
        raise SkeinError(f"Not a directory: {root_path}")

    dbp = default_db_path(root_path, db_path)
    existing = load_existing_files(dbp)
    candidates = discover_files(root_path, exclude)
    indexed_at = _utc_now()

    file_rows: List[Dict[str, Any]] = []
    facts_list: List[Dict[str, Any]] = []
    added: List[str] = []
    updated: List[str] = []
    skipped = 0
    parsed = 0
    errors: List[Dict[str, str]] = []

    for rel in candidates:
        absolute = root_path / rel
        try:
            raw = absolute.read_bytes()
            stat = absolute.stat()
        except OSError as exc:
            errors.append({"path": rel, "error": f"read failed: {exc}"})
            continue
        digest = hashlib.sha256(raw).hexdigest()
        prior = existing.get(rel)
        if (
            not force
            and prior is not None
            and prior.get("hash") == digest
            and isinstance(prior.get("facts"), dict)
        ):
            skipped += 1
            facts = prior["facts"]
            facts_list.append(facts)
            file_rows.append(
                {
                    "path": rel,
                    "hash": digest,
                    "lang": prior["lang"],
                    "size": prior.get("size", len(raw)),
                    "mtime": prior.get("mtime", stat.st_mtime),
                    "line_count": prior.get("line_count", facts.get("line_count", 0)),
                    "indexed_at": prior.get("indexed_at") or indexed_at,
                    "error": prior.get("error"),
                    "facts": facts,
                }
            )
            continue

        lang = detect_language(rel)
        if lang is None:
            continue
        if progress:
            progress(rel)
        facts = parse_repository_file(absolute, rel, lang, raw)
        parsed += 1
        if prior is not None:
            updated.append(rel)
        else:
            added.append(rel)
        if facts.get("error"):
            errors.append({"path": rel, "error": facts["error"]})
        file_rows.append(
            {
                "path": rel,
                "hash": digest,
                "lang": lang,
                "size": len(raw),
                "mtime": stat.st_mtime,
                "line_count": facts.get("line_count", 0),
                "indexed_at": indexed_at,
                "error": facts.get("error"),
                "facts": facts,
            }
        )
        facts_list.append(facts)

    present = {row["path"] for row in file_rows}
    removed = sorted(path for path in existing if path not in present)

    # Nothing changed and a usable DB already exists: skip resolver + write entirely.
    if not force and parsed == 0 and not removed and _safe_path_exists(dbp) and existing:
        stats = read_stats(dbp)
        result = {
            "root": str(root_path),
            "db": str(dbp),
            "files_scanned": len(candidates),
            "files_indexed": 0,
            "files_skipped": skipped,
            "files_added": 0,
            "files_updated": 0,
            "files_removed": 0,
            "added": [],
            "updated": [],
            "removed": [],
            "nodes": stats["nodes"],
            "edges": stats["edges"],
            "nodes_by_kind": stats.get("nodes_by_kind", {}),
            "edges_by_kind": stats.get("edges_by_kind", {}),
            "edges_by_resolution": stats.get("edges_by_resolution", {}),
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            "errors": stats.get("files_with_errors", []),
            "reused_index": True,
        }
        return result

    graph = resolve_graph(facts_list)
    nodes = graph["nodes"]
    edges = graph["edges"]
    stats = graph["stats"]

    meta = {
        "last_indexed_at": indexed_at,
        "stats_json": _compact(stats),
        "file_count": len(file_rows),
        "files_by_lang_json": _compact(
            {
                lang: sum(1 for row in file_rows if row["lang"] == lang)
                for lang in sorted({row["lang"] for row in file_rows})
            }
        ),
    }
    write_graph(dbp, file_rows, nodes, edges, meta)

    result = {
        "root": str(root_path),
        "db": str(dbp),
        "files_scanned": len(candidates),
        "files_indexed": parsed,
        "files_skipped": skipped,
        "files_added": len(added),
        "files_updated": len(updated),
        "files_removed": len(removed),
        "added": added,
        "updated": updated,
        "removed": removed,
        "nodes": stats["node_count"],
        "edges": stats["edge_count"],
        "nodes_by_kind": stats["nodes_by_kind"],
        "edges_by_kind": stats["edges_by_kind"],
        "edges_by_resolution": stats["edges_by_resolution"],
        "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        "errors": errors,
        "reused_index": False,
    }
    return result


def format_index_summary(result: Dict[str, Any]) -> str:
    """Human-readable one-block summary (also reused by watch)."""
    lines = [
        f"Indexed {result['root']}",
        f"  files: {result['files_scanned']} scanned, {result['files_indexed']} parsed, "
        f"{result['files_skipped']} skipped, {result['files_removed']} removed "
        f"(+{result['files_added']} new, ~{result['files_updated']} changed)",
        f"  graph: {result['nodes']} nodes, {result['edges']} edges",
    ]
    kinds = ", ".join(
        f"{kind} {count}" for kind, count in result.get("edges_by_kind", {}).items() if count
    )
    resolutions = result.get("edges_by_resolution", {})
    lines.append(
        "  edges: "
        + (kinds or "none")
        + f"  (exact {resolutions.get('exact', 0)}, name_match {resolutions.get('name_match', 0)}, "
        f"unresolved {resolutions.get('unresolved', 0)})"
    )
    lines.append(f"  graph db: {result['db']}  [{result.get('duration_ms', 0):.1f} ms]")
    if result.get("errors"):
        lines.append(f"  files with parse errors: {len(result['errors'])}")
        for item in result["errors"][:5]:
            lines.append(f"    - {item['path']}: {item['error']}")
    return "\n".join(lines)


def format_watch_line(result: Dict[str, Any]) -> str:
    stamp = datetime.now().strftime("%H:%M:%S")
    resolutions = result.get("edges_by_resolution", {})
    if result.get("files_indexed", 0) == 0 and not result.get("files_removed", 0) and result.get("reused_index"):
        change = "no changes"
    else:
        change = (
            f"+{result.get('files_added', 0)} ~{result.get('files_updated', 0)} "
            f"-{result.get('files_removed', 0)}"
        )
    return (
        f"[{stamp}] {result.get('files_scanned', 0)} files · {change} · "
        f"{result['nodes']} nodes · {result['edges']} edges "
        f"(exact {resolutions.get('exact', 0)}, name_match {resolutions.get('name_match', 0)}, "
        f"unresolved {resolutions.get('unresolved', 0)}) · {result.get('duration_ms', 0):.1f} ms"
    )
