"""SQLite storage for nodes, edges, per-file facts and graph metadata."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import __version__
from .errors import SkeinError

SCHEMA_VERSION = "1"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY,
    hash TEXT NOT NULL,
    lang TEXT NOT NULL,
    size INTEGER NOT NULL,
    mtime REAL NOT NULL,
    line_count INTEGER NOT NULL,
    node_count INTEGER NOT NULL,
    edge_count INTEGER NOT NULL,
    indexed_at TEXT NOT NULL,
    error TEXT,
    facts TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS nodes (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    qualified_name TEXT NOT NULL,
    file TEXT NOT NULL,
    line_start INTEGER NOT NULL,
    line_end INTEGER NOT NULL,
    lang TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS edges (
    src TEXT NOT NULL,
    dst TEXT,
    kind TEXT NOT NULL,
    file TEXT NOT NULL,
    line INTEGER NOT NULL,
    resolution TEXT NOT NULL,
    target TEXT
);

CREATE INDEX IF NOT EXISTS idx_nodes_name ON nodes(name);
CREATE INDEX IF NOT EXISTS idx_nodes_qualified_name ON nodes(qualified_name);
CREATE INDEX IF NOT EXISTS idx_nodes_file ON nodes(file);
CREATE INDEX IF NOT EXISTS idx_nodes_kind ON nodes(kind);
CREATE INDEX IF NOT EXISTS idx_nodes_lang_name ON nodes(lang, name);
CREATE INDEX IF NOT EXISTS idx_files_lang ON files(lang);
CREATE INDEX IF NOT EXISTS idx_edges_src ON edges(src);
CREATE INDEX IF NOT EXISTS idx_edges_dst ON edges(dst);
CREATE INDEX IF NOT EXISTS idx_edges_kind ON edges(kind);
CREATE INDEX IF NOT EXISTS idx_edges_file ON edges(file);
CREATE INDEX IF NOT EXISTS idx_edges_pair ON edges(src, dst, kind);
CREATE INDEX IF NOT EXISTS idx_edges_resolution ON edges(resolution);
"""


def default_db_path(root: Path, explicit: Optional[str] = None) -> Path:
    """Resolve the graph database location."""
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("SKEIN_DB")
    if env:
        return Path(env).expanduser().resolve()
    return (Path(root).resolve() / ".skein" / "graph.db")


def _connect(db_path: Path) -> sqlite3.Connection:
    """Open a writable connection, translating filesystem/SQLite errors to SkeinError."""
    conn: Optional[sqlite3.Connection] = None
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 10000")
        conn.execute("PRAGMA journal_mode = DELETE")
        return conn
    except (OSError, sqlite3.Error) as exc:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass
        raise SkeinError(f"Cannot write index at {db_path}: {exc}") from exc


def _sqlite_uri(db_path: Path) -> str:
    """A percent-encoded SQLite ``file:`` URI that survives spaces, ``#`` and ``?``."""
    absolute = os.path.abspath(str(db_path))
    try:
        return Path(absolute).as_uri()
    except ValueError:
        return "file:" + absolute.replace("\\", "/")


def _connect_readonly(db_path: Path) -> sqlite3.Connection:
    """Open the graph read-only without touching the filesystem or journal mode.

    This is deliberately different from opening a writable connection: read-only
    repositories, read-only database attributes, and ACLs that deny write access
    can make ``Path.exists()``/``mkdir``/``PRAGMA journal_mode`` fail even though
    SQLite can read the intact database through a ``mode=ro`` URI.
    """
    conn = sqlite3.connect(_sqlite_uri(db_path) + "?mode=ro", uri=True, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


def _cache_snapshot_path(db_path: Path) -> Path:
    """Location of the best-effort read-only fallback snapshot for a graph DB."""
    key = hashlib.sha256(
        os.path.normcase(os.path.abspath(str(db_path))).encode("utf-8", errors="replace")
    ).hexdigest()[:32]
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME")
    if base:
        root = Path(base) / "skein" / "cache"
    else:
        try:
            root = Path.home() / ".cache" / "skein"
        except RuntimeError:
            root = Path(tempfile.gettempdir()) / "skein-cache"
    return root / f"{key}.db"


def _store_cache_snapshot(db_path: Path) -> None:
    """Best-effort copy so queries can still read the last index if the repo is locked.

    Some Windows ACL setups deny even read opens once write access is denied on a
    repository (deny ACEs include SYNCHRONIZE). The primary ``.skein/graph.db``
    remains authoritative whenever it is readable; this snapshot is only used as
    a read-only fallback when the primary cannot be opened at all.
    """
    cache_path = _cache_snapshot_path(db_path)
    temp_path = cache_path.with_name(f"{cache_path.name}.{os.getpid()}.tmp")
    try:
        data = db_path.read_bytes()
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path.write_bytes(data)
        os.replace(temp_path, cache_path)
    except OSError:
        try:
            if temp_path.exists():
                temp_path.unlink()
        except OSError:
            pass


def _open_graph_connection(db_path: Path) -> sqlite3.Connection:
    """Open the primary DB read-only, falling back to its cached snapshot if unreadable."""
    primary_error: Optional[BaseException] = None
    if _safe_exists(db_path) is not False:
        try:
            return _connect_readonly(db_path)
        except (sqlite3.Error, OSError, ValueError) as exc:
            primary_error = exc
    cache_path = _cache_snapshot_path(db_path)
    if _safe_exists(cache_path) is True:
        try:
            return _connect_readonly(cache_path)
        except (sqlite3.Error, OSError, ValueError):
            pass
    if primary_error is not None:
        raise primary_error
    raise sqlite3.OperationalError("database not found")


def _safe_exists(path: Path) -> Optional[bool]:
    """Like ``Path.exists`` but returns None when the OS denies stat access."""
    try:
        return path.exists()
    except OSError:
        return None


def _safe_size(db_path: Path, conn: Optional[sqlite3.Connection] = None) -> int:
    """Best-effort database size that works when stat is blocked by an ACL."""
    try:
        return db_path.stat().st_size
    except OSError:
        if conn is not None:
            try:
                page_count = conn.execute("PRAGMA page_count").fetchone()[0]
                page_size = conn.execute("PRAGMA page_size").fetchone()[0]
                return int(page_count) * int(page_size)
            except (sqlite3.Error, TypeError, ValueError):
                pass
        return 0


def _permanent_write_error(message: str) -> bool:
    lower = message.lower()
    return any(
        token in lower
        for token in (
            "readonly",
            "read-only",
            "permission denied",
            "access is denied",
            "file exists",
            "not a directory",
            "already exists",
        )
    )


def _create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)


def _ensure_schema(conn: sqlite3.Connection, *, reset: bool = False) -> None:
    if reset:
        conn.executescript(
            "DROP TABLE IF EXISTS edges; DROP TABLE IF EXISTS nodes; "
            "DROP TABLE IF EXISTS files; DROP TABLE IF EXISTS meta;"
        )
        _create_schema(conn)
        return
    try:
        _create_schema(conn)
        row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        if row is None or row["value"] != SCHEMA_VERSION:
            _ensure_schema(conn, reset=True)
    except sqlite3.DatabaseError:
        _ensure_schema(conn, reset=True)


def _json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def load_existing_files(db_path: Path) -> Dict[str, Dict[str, Any]]:
    """Load cached per-file facts if the DB exists and matches this schema.

    Never requires write access (or even stat access on Windows ACLs); any
    unreadable or stale database is treated as a cache miss and rebuilt.
    """
    if _safe_exists(db_path) is False:
        return {}
    conn = None
    try:
        conn = _open_graph_connection(db_path)
        row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        if row is None or row["value"] != SCHEMA_VERSION:
            return {}
        rows = conn.execute(
            "SELECT path, hash, lang, size, mtime, line_count, indexed_at, error, facts FROM files"
        ).fetchall()
        existing: Dict[str, Dict[str, Any]] = {}
        for item in rows:
            try:
                facts = json.loads(item["facts"])
            except (TypeError, ValueError):
                continue
            existing[item["path"]] = {
                "path": item["path"],
                "hash": item["hash"],
                "lang": item["lang"],
                "size": item["size"],
                "mtime": item["mtime"],
                "line_count": item["line_count"],
                "indexed_at": item["indexed_at"],
                "error": item["error"],
                "facts": facts,
            }
        return existing
    except (sqlite3.DatabaseError, OSError, ValueError):
        return {}
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def write_graph(
    db_path: Path,
    file_rows: List[Dict[str, Any]],
    nodes: List[Dict[str, Any]],
    edges: List[Dict[str, Any]],
    meta: Dict[str, Any],
) -> None:
    """Replace the whole graph atomically inside one SQLite transaction.

    Transient failures (for example another process removing ``.skein/`` while
    the index is being written) are retried briefly. Permanent filesystem
    problems (read-only repo/DB, ``.skein`` replaced by a file) raise SkeinError
    with a readable message instead of leaking an OSError/sqlite3 traceback.
    """
    node_counts: Dict[str, int] = {}
    edge_counts: Dict[str, int] = {}
    for node in nodes:
        node_counts[node["file"]] = node_counts.get(node["file"], 0) + 1
    for edge in edges:
        edge_counts[edge["file"]] = edge_counts.get(edge["file"], 0) + 1

    full_meta = dict(meta)
    full_meta["schema_version"] = SCHEMA_VERSION
    full_meta["skein_version"] = __version__

    node_values = [
        (
            node["id"],
            node["kind"],
            node["name"],
            node["qualified_name"],
            node["file"],
            int(node["line_start"]),
            int(node["line_end"]),
            node["lang"],
        )
        for node in nodes
    ]
    edge_values = [
        (
            edge["src"],
            edge.get("dst"),
            edge["kind"],
            edge["file"],
            int(edge["line"]),
            edge["resolution"],
            edge.get("target"),
        )
        for edge in edges
    ]
    file_values = [
        (
            row["path"],
            row["hash"],
            row["lang"],
            int(row.get("size") or 0),
            float(row.get("mtime") or 0.0),
            int(row.get("line_count") or 0),
            node_counts.get(row["path"], 0),
            edge_counts.get(row["path"], 0),
            row["indexed_at"],
            row.get("error"),
            row["facts"] if isinstance(row["facts"], str) else _json_dump(row["facts"]),
        )
        for row in file_rows
    ]
    meta_values = [(str(key), str(value)) for key, value in full_meta.items()]

    attempts = 5
    last_error: Optional[BaseException] = None
    committed = False
    for attempt in range(attempts):
        conn: Optional[sqlite3.Connection] = None
        try:
            conn = _connect(db_path)
            _ensure_schema(conn)
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM edges")
            conn.execute("DELETE FROM nodes")
            conn.execute("DELETE FROM files")
            conn.execute("DELETE FROM meta")
            conn.executemany(
                "INSERT INTO nodes (id, kind, name, qualified_name, file, line_start, line_end, lang) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                node_values,
            )
            conn.executemany(
                "INSERT INTO edges (src, dst, kind, file, line, resolution, target) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                edge_values,
            )
            conn.executemany(
                "INSERT INTO files (path, hash, lang, size, mtime, line_count, node_count, edge_count, "
                "indexed_at, error, facts) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                file_values,
            )
            conn.executemany("INSERT INTO meta (key, value) VALUES (?, ?)", meta_values)
            conn.commit()
            committed = True
            break
        except SkeinError as exc:
            last_error = exc
            if _permanent_write_error(str(exc)):
                raise
        except (sqlite3.Error, OSError) as exc:
            last_error = exc
            if conn is not None:
                try:
                    conn.rollback()
                except sqlite3.Error:
                    pass
            if _permanent_write_error(str(exc)):
                raise SkeinError(f"Cannot write index at {db_path}: {exc}") from exc
        finally:
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
        if attempt < attempts - 1:
            time.sleep(0.04 * (attempt + 1))
    if committed:
        _store_cache_snapshot(db_path)
        return
    if isinstance(last_error, SkeinError):
        raise last_error
    raise SkeinError(f"Cannot write index at {db_path}: {last_error}") from last_error


def _require_db(db_path: Path) -> sqlite3.Connection:
    db_path = Path(db_path)
    exists = _safe_exists(db_path)
    if exists is False:
        raise SkeinError(
            f"No skein index found at {db_path}. Run `skein index` in your repository first."
        )
    try:
        conn = _open_graph_connection(db_path)
    except (sqlite3.Error, OSError, ValueError) as exc:
        raise SkeinError(f"Cannot read index at {db_path}: {exc}") from exc
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
    except sqlite3.DatabaseError as exc:
        conn.close()
        raise SkeinError(
            f"Cannot read index at {db_path}: {exc}. Run `skein index --force`."
        ) from exc
    if row is None:
        conn.close()
        raise SkeinError(f"{db_path} is not a valid skein graph. Run `skein index`.")
    if row["value"] != SCHEMA_VERSION:
        version = row["value"]
        conn.close()
        raise SkeinError(
            f"Index schema {version} does not match skein {SCHEMA_VERSION}. "
            "Run `skein index --force`."
        )
    return conn


def load_graph(db_path: Path) -> Dict[str, Any]:
    """Read the full graph, file metadata (without facts), and meta into memory."""
    db_path = Path(db_path)
    conn = _require_db(db_path)
    try:
        meta_rows = conn.execute("SELECT key, value FROM meta").fetchall()
        meta = {row["key"]: row["value"] for row in meta_rows}
        stats = {}
        if meta.get("stats_json"):
            try:
                stats = json.loads(meta["stats_json"])
            except ValueError:
                stats = {}
        meta["stats"] = stats

        file_rows = conn.execute(
            "SELECT path, hash, lang, size, mtime, line_count, node_count, edge_count, "
            "indexed_at, error FROM files ORDER BY path"
        ).fetchall()
        files = [dict(row) for row in file_rows]

        node_rows = conn.execute(
            "SELECT id, kind, name, qualified_name, file, line_start, line_end, lang "
            "FROM nodes ORDER BY rowid"
        ).fetchall()
        nodes = [dict(row) for row in node_rows]

        edge_rows = conn.execute(
            "SELECT src, dst, kind, file, line, resolution, target FROM edges ORDER BY rowid"
        ).fetchall()
        edges: List[Dict[str, Any]] = []
        for row in edge_rows:
            edge: Dict[str, Any] = {
                "src": row["src"],
                "dst": row["dst"],
                "kind": row["kind"],
                "file": row["file"],
                "line": row["line"],
                "resolution": row["resolution"],
            }
            if row["target"] is not None:
                edge["target"] = row["target"]
            edges.append(edge)

        return {
            "db_path": str(db_path),
            "db_bytes": _safe_size(db_path, conn),
            "meta": meta,
            "stats": stats,
            "files": files,
            "nodes": nodes,
            "edges": edges,
        }
    except sqlite3.DatabaseError as exc:
        raise SkeinError(f"Cannot read index at {db_path}: {exc}") from exc
    finally:
        conn.close()


def read_stats(db_path: Path) -> Dict[str, Any]:
    """Fast stats without loading every fact blob."""
    db_path = Path(db_path)
    conn = _require_db(db_path)
    try:
        meta_rows = conn.execute("SELECT key, value FROM meta").fetchall()
        meta = {row["key"]: row["value"] for row in meta_rows}
        file_count = conn.execute("SELECT COUNT(*) AS c FROM files").fetchone()["c"]
        node_count = conn.execute("SELECT COUNT(*) AS c FROM nodes").fetchone()["c"]
        edge_count = conn.execute("SELECT COUNT(*) AS c FROM edges").fetchone()["c"]
        files_by_lang = {
            row["lang"]: row["c"]
            for row in conn.execute("SELECT lang, COUNT(*) AS c FROM files GROUP BY lang ORDER BY lang")
        }
        indexed_files = conn.execute("SELECT COALESCE(SUM(line_count), 0) AS c FROM files").fetchone()["c"]
        errors = [
            {"path": row["path"], "error": row["error"]}
            for row in conn.execute(
                "SELECT path, error FROM files WHERE error IS NOT NULL ORDER BY path"
            )
        ]
        stats = json.loads(meta.get("stats_json") or "{}")
        return {
            "db_path": str(db_path),
            "db_bytes": _safe_size(db_path, conn),
            "last_indexed_at": meta.get("last_indexed_at"),
            "skein_version": meta.get("skein_version"),
            "schema_version": meta.get("schema_version"),
            "files": file_count,
            "lines": indexed_files,
            "files_by_lang": files_by_lang,
            "nodes": node_count,
            "edges": edge_count,
            "nodes_by_kind": stats.get("nodes_by_kind", {}),
            "edges_by_kind": stats.get("edges_by_kind", {}),
            "edges_by_resolution": stats.get("edges_by_resolution", {}),
            "files_with_errors": errors,
        }
    except sqlite3.DatabaseError as exc:
        raise SkeinError(f"Cannot read index at {db_path}: {exc}") from exc
    finally:
        conn.close()
