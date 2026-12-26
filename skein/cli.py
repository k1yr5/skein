"""Command-line interface for skein."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

from . import TAGLINE, __version__
from .errors import QueryError, SkeinError
from .export import export_graph
from .indexer import format_index_summary, index_repo
from .mcp import run_mcp
from .queries import (
    Graph,
    render_callees,
    render_callers,
    render_file,
    render_find,
    render_impact,
    render_outline,
    render_path,
)
from .storage import default_db_path, read_stats
from .viz import write_viewer
from .watch import watch_repo


def _print_json(data: Any) -> None:
    sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def _current_db(args: argparse.Namespace) -> Path:
    return default_db_path(Path.cwd(), getattr(args, "db", None))


def _format_stats_text(stats: Dict[str, Any]) -> str:
    lines = ["skein graph stats"]
    lines.append(f"  db: {stats['db_path']}  ({stats['db_bytes']:,} bytes)")
    lines.append(
        f"  index: schema {stats.get('schema_version')} · skein {stats.get('skein_version')} · "
        f"last indexed {stats.get('last_indexed_at')}"
    )
    langs = ", ".join(f"{lang} {count}" for lang, count in stats.get("files_by_lang", {}).items())
    lines.append(f"  files: {stats['files']} ({stats['lines']} lines) — {langs or 'none'}")
    nodes = ", ".join(
        f"{kind} {count}" for kind, count in stats.get("nodes_by_kind", {}).items() if count
    )
    lines.append(f"  nodes: {stats['nodes']} — {nodes or 'none'}")
    edges = ", ".join(
        f"{kind} {count}" for kind, count in stats.get("edges_by_kind", {}).items() if count
    )
    lines.append(f"  edges: {stats['edges']} — {edges or 'none'}")
    res = stats.get("edges_by_resolution", {})
    lines.append(
        f"  resolution: exact {res.get('exact', 0)} · name_match {res.get('name_match', 0)} · "
        f"unresolved {res.get('unresolved', 0)}"
    )
    if stats.get("files_with_errors"):
        lines.append(f"  parse notes: {len(stats['files_with_errors'])} file(s)")
        for item in stats["files_with_errors"][:8]:
            lines.append(f"    - {item['path']}: {item['error']}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skein",
        description=f"skein {__version__} — {TAGLINE}",
        epilog="Typical flow: skein index .  ->  skein find <name>  ->  skein callers/callees/impact/path ...",
    )
    parser.add_argument("--version", action="version", version=f"skein {__version__}")
    parser.add_argument(
        "--db",
        metavar="PATH",
        default=None,
        help="Graph database path (default: <repo>/.skein/graph.db, or $SKEIN_DB).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("index", help="Index a repository into .skein/graph.db.")
    p.add_argument("path", nargs="?", default=".", help="Repository root (default: .).")
    p.add_argument("--force", action="store_true", help="Reparse every file, even unchanged ones.")
    p.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="PATTERN",
        help="Extra ignore glob (repeatable), e.g. --exclude vendor --exclude '*.gen.py'.",
    )
    p.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")

    p = sub.add_parser("stats", help="Show index file, node, edge, and resolution statistics.")
    p.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")

    p = sub.add_parser("find", help="Fuzzy-search symbols, modules, files, and docs.")
    p.add_argument("pattern", help="Name, qualified name, or fuzzy fragment.")
    p.add_argument("--limit", type=int, default=20, help="Maximum results (default 20).")
    p.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")

    p = sub.add_parser("callers", help="Find direct callers of a symbol.")
    p.add_argument("symbol", help="Qualified name, unique short name, or node id.")
    p.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")

    p = sub.add_parser("callees", help="Find symbols directly called by a symbol.")
    p.add_argument("symbol", help="Qualified name, unique short name, or node id.")
    p.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")

    p = sub.add_parser("outline", help="Show the symbols in a file as an indented tree.")
    p.add_argument("file", help="Repository-relative file path (or unique suffix).")
    p.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")

    p = sub.add_parser("impact", help="Reverse-reachable impact set for a symbol.")
    p.add_argument("symbol", help="Qualified name, unique short name, or node id.")
    p.add_argument("--depth", type=int, default=3, help="Maximum reverse hops (default 3).")
    p.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")

    p = sub.add_parser("path", help="Shortest directed call/import path between two nodes.")
    p.add_argument("from_symbol", metavar="FROM", help="Start symbol or node.")
    p.add_argument("to_symbol", metavar="TO", help="Destination symbol or node.")
    p.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")

    p = sub.add_parser("file", help="Show a file's symbols, imports, and importers.")
    p.add_argument("file", help="Repository-relative file path (or unique suffix).")
    p.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")

    p = sub.add_parser("export", help="Export the graph as JSON, Mermaid, or Graphviz DOT.")
    p.add_argument("--format", choices=("json", "mermaid", "dot"), default="json", help="Output format.")
    p.add_argument("--out", metavar="FILE", default=None, help="Write to FILE instead of stdout.")
    p.add_argument("--limit", type=int, default=None, help="Limit exported nodes (default: all).")
    p.add_argument("--json", action="store_true", help="Alias for --format json.")

    p = sub.add_parser("viz", help="Write a self-contained interactive HTML graph viewer.")
    p.add_argument("--out", default="graph.html", metavar="FILE", help="Output HTML file (default graph.html).")
    p.add_argument("--limit", type=int, default=1500, help="Maximum nodes embedded (default 1500).")
    p.add_argument("--json", action="store_true", help="Emit machine-readable JSON summary.")

    p = sub.add_parser("mcp", help="Run the MCP stdio server (newline-delimited JSON-RPC 2.0).")

    p = sub.add_parser("watch", help="Poll the repository and re-index when files change.")
    p.add_argument("path", nargs="?", default=".", help="Repository root (default: .).")
    p.add_argument("--interval", type=float, default=5.0, help="Poll interval in seconds (default 5).")
    p.add_argument("--once", action="store_true", help="Run one index cycle and exit.")
    p.add_argument("--exclude", action="append", default=[], metavar="PATTERN", help="Extra ignore glob (repeatable).")
    p.add_argument("--json", action="store_true", help="Emit one JSON result per cycle.")

    return parser


def _run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    command = args.command

    if command == "index":
        root = Path(args.path).expanduser().resolve()
        dbp = default_db_path(root, args.db)
        result = index_repo(root, force=args.force, exclude=args.exclude, db_path=str(dbp))
        if args.json:
            _print_json(result)
        else:
            print(format_index_summary(result))
        return 0

    if command == "watch":
        root = Path(args.path).expanduser().resolve()
        dbp = default_db_path(root, args.db)
        return watch_repo(
            root,
            interval=args.interval,
            once=args.once,
            exclude=args.exclude,
            db_path=str(dbp),
            json_output=args.json,
        )

    if command == "mcp":
        return run_mcp(_current_db(args))

    db_path = _current_db(args)

    if command == "stats":
        stats = read_stats(db_path)
        if args.json:
            _print_json(stats)
        else:
            print(_format_stats_text(stats))
        return 0

    if command == "viz":
        if args.limit < 1:
            raise QueryError("--limit must be at least 1 (use a larger value or 1500).")
        result = write_viewer(db_path, args.out, args.limit)
        if args.json:
            _print_json(result)
        else:
            print(
                f"Wrote {result['out']} ({result['bytes'] / 1024:.1f} KB) — "
                f"{result['shown_nodes']}/{result['total_nodes']} nodes, "
                f"{result['shown_edges']}/{result['total_edges']} resolved edges"
            )
            if result["truncated"]:
                print(f"  Note: truncated to --limit {result['limit']}. Re-run with a larger --limit for the full graph.")
            print("  Open the file in any browser; no server or network is needed.")
        return 0

    graph = Graph(db_path)

    if command == "find":
        if args.limit < 1:
            raise QueryError("--limit must be at least 1.")
        data = graph.find(args.pattern, args.limit)
        if args.json:
            _print_json(data)
        else:
            print(render_find(data))
        return 0

    if command == "callers":
        data = graph.callers(args.symbol)
        if args.json:
            _print_json(data)
        else:
            print(render_callers(data))
        return 0

    if command == "callees":
        data = graph.callees(args.symbol)
        if args.json:
            _print_json(data)
        else:
            print(render_callees(data))
        return 0

    if command == "outline":
        data = graph.outline(args.file)
        if args.json:
            _print_json(data)
        else:
            print(render_outline(graph, data))
        return 0

    if command == "impact":
        data = graph.impact(args.symbol, args.depth)
        if args.json:
            _print_json(data)
        else:
            print(render_impact(data))
        return 0

    if command == "path":
        data = graph.path(args.from_symbol, args.to_symbol)
        if args.json:
            _print_json(data)
        else:
            print(render_path(data))
        return 0 if data["found"] else 1

    if command == "file":
        data = graph.file_info(args.file)
        if args.json:
            _print_json(data)
        else:
            print(render_file(data, graph))
        return 0

    if command == "export":
        fmt = "json" if args.json else args.format
        if args.limit is not None and args.limit < 1:
            raise QueryError("--limit must be at least 1.")
        output = export_graph(graph, fmt, args.limit)
        if not output.endswith("\n"):
            output += "\n"
        if args.out:
            out_path = Path(args.out)
            if out_path.parent and str(out_path.parent) not in ("", "."):
                out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(output, encoding="utf-8", newline="\n")
            print(f"Wrote {fmt} export to {out_path} ({len(output.encode('utf-8')):,} bytes)")
        else:
            sys.stdout.write(output)
        return 0

    parser.error(f"Unknown command: {command}")
    return 2


def main(argv: Optional[Sequence[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return _run(args, parser)
    except QueryError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except SkeinError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        # The reader went away (`skein export | head`, a closed pager, ...).
        # BrokenPipeError is an OSError, so this has to come before the handler
        # below. Point stdout at devnull so the interpreter's last flush at
        # shutdown does not raise the same error again.
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
            os.close(devnull)
        except (OSError, ValueError):
            pass
        return 0
    except (sqlite3.Error, OSError) as exc:
        # Defensive: storage/indexer translate expected failures to SkeinError, but
        # hostile filesystem states (read-only ACLs, vanishing .skein dirs, ...)
        # must still exit cleanly instead of printing a traceback.
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
