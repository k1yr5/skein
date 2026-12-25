"""Newline-delimited JSON-RPC 2.0 MCP server over stdio (stdlib only)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import __version__
from .errors import QueryError, SkeinError
from .queries import (
    Graph,
    render_callees,
    render_callers,
    render_find,
    render_impact,
    render_outline,
    render_path,
)
from .storage import read_stats

SERVER_NAME = "skein"
DEFAULT_PROTOCOL_VERSION = "2025-06-18"

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "skein_find",
        "description": (
            "Fuzzy-search symbols, modules, and docs in the local code graph. "
            "Returns ranked nodes with kind, qualified name, and file:line."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Symbol name or fuzzy fragment."},
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 100,
                    "default": 20,
                    "description": "Maximum results (default 20).",
                },
            },
            "required": ["pattern"],
            "additionalProperties": False,
        },
    },
    {
        "name": "skein_callers",
        "description": "Find direct callers of a symbol, with call-site file:line and edge resolution.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": "Qualified name, unique short name, or node id.",
                }
            },
            "required": ["symbol"],
            "additionalProperties": False,
        },
    },
    {
        "name": "skein_callees",
        "description": "Find symbols directly called by a symbol, with file:line and resolution.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": "Qualified name, unique short name, or node id.",
                }
            },
            "required": ["symbol"],
            "additionalProperties": False,
        },
    },
    {
        "name": "skein_impact",
        "description": (
            "Reverse-reachable impact set for a symbol across calls, imports, inheritance, "
            "and references, limited by depth."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": "Qualified name, unique short name, or node id.",
                },
                "depth": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 20,
                    "default": 3,
                    "description": "Maximum reverse hops (default 3).",
                },
            },
            "required": ["symbol"],
            "additionalProperties": False,
        },
    },
    {
        "name": "skein_outline",
        "description": "Show the symbols defined in a file, with line ranges and file metadata.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file": {
                    "type": "string",
                    "description": "Repository-relative file path (or a unique path suffix).",
                }
            },
            "required": ["file"],
            "additionalProperties": False,
        },
    },
    {
        "name": "skein_path",
        "description": (
            "Find the shortest directed call/import path between two graph nodes. "
            "Each hop includes the explaining file:line and resolution."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "from": {"type": "string", "description": "Start symbol or node."},
                "to": {"type": "string", "description": "Destination symbol or node."},
            },
            "required": ["from", "to"],
            "additionalProperties": False,
        },
    },
    {
        "name": "skein_stats",
        "description": "Summarize index size, files, nodes by kind, edges by kind, and edge resolutions.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
]


class JSONRPCError(Exception):
    def __init__(self, code: int, message: str, data: Any = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def _error_response(request_id: Any, code: int, message: str, data: Any = None) -> Dict[str, Any]:
    error: Dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


def _ok_response(request_id: Any, result: Any) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _require_string(arguments: Dict[str, Any], key: str) -> str:
    value = arguments.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"'{key}' must be a non-empty string")
    if any(0xD800 <= ord(char) <= 0xDFFF for char in value):
        raise ValueError(f"'{key}' contains an invalid Unicode surrogate code point")
    return value


def _optional_int(arguments: Dict[str, Any], key: str, default: int, minimum: int, maximum: int) -> int:
    if key not in arguments or arguments[key] is None:
        return default
    value = arguments[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"'{key}' must be an integer")
    if value < minimum or value > maximum:
        raise ValueError(f"'{key}' must be between {minimum} and {maximum}")
    return value


class SkeinMCPServer:
    """Transport-independent JSON-RPC request handler (usable in tests without pipes)."""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)

    # ------------------------------------------------------------------ tools
    def _open_graph(self) -> Graph:
        return Graph(self.db_path)

    def _tool_stats(self) -> Tuple[str, Dict[str, Any]]:
        stats = read_stats(self.db_path)
        resolutions = stats.get("edges_by_resolution", {})
        text_lines = [
            f"skein index: {stats['files']} files, {stats['lines']} lines, "
            f"{stats['nodes']} nodes, {stats['edges']} edges",
            "edges: "
            + ", ".join(f"{k} {v}" for k, v in stats.get("edges_by_kind", {}).items() if v)
            + f" (exact {resolutions.get('exact', 0)}, name_match {resolutions.get('name_match', 0)}, "
            f"unresolved {resolutions.get('unresolved', 0)})",
            "nodes: "
            + ", ".join(f"{k} {v}" for k, v in stats.get("nodes_by_kind", {}).items() if v),
            f"last indexed: {stats.get('last_indexed_at')} · db {stats['db_bytes']} bytes",
        ]
        return "\n".join(text_lines), stats

    def _call_tool(self, name: str, arguments: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
        if name == "skein_stats":
            return self._tool_stats()

        if name == "skein_find":
            pattern = _require_string(arguments, "pattern")
            limit = _optional_int(arguments, "limit", 20, 1, 100)
            data = self._open_graph().find(pattern, limit)
            return render_find(data), data

        if name == "skein_callers":
            symbol = _require_string(arguments, "symbol")
            data = self._open_graph().callers(symbol)
            return render_callers(data), data

        if name == "skein_callees":
            symbol = _require_string(arguments, "symbol")
            data = self._open_graph().callees(symbol)
            return render_callees(data), data

        if name == "skein_impact":
            symbol = _require_string(arguments, "symbol")
            depth = _optional_int(arguments, "depth", 3, 0, 20)
            data = self._open_graph().impact(symbol, depth)
            return render_impact(data), data

        if name == "skein_outline":
            file_selector = _require_string(arguments, "file")
            graph = self._open_graph()
            data = graph.outline(file_selector)
            return render_outline(graph, data), data

        if name == "skein_path":
            from_symbol = _require_string(arguments, "from")
            to_symbol = _require_string(arguments, "to")
            data = self._open_graph().path(from_symbol, to_symbol)
            return render_path(data), data

        raise JSONRPCError(-32602, f"Unknown tool: {name}")

    def _handle_tools_call(self, params: Any) -> Dict[str, Any]:
        if not isinstance(params, dict):
            raise JSONRPCError(-32602, "tools/call params must be an object")
        name = params.get("name")
        if not isinstance(name, str) or not name:
            raise JSONRPCError(-32602, "tools/call requires a tool name")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            raise JSONRPCError(-32602, "tools/call arguments must be an object")
        known = {tool["name"] for tool in TOOLS}
        if name not in known:
            raise JSONRPCError(-32602, f"Unknown tool: {name}")
        try:
            text, structured = self._call_tool(name, arguments)
        except JSONRPCError:
            raise
        except (QueryError, SkeinError, ValueError) as exc:
            message = str(exc)
            return {
                "content": [{"type": "text", "text": f"Error: {message}"}],
                "structuredContent": {"error": message},
                "isError": True,
            }
        except Exception as exc:  # keep the server alive on malformed indexes etc.
            message = f"{type(exc).__name__}: {exc}"
            return {
                "content": [{"type": "text", "text": f"Error: {message}"}],
                "structuredContent": {"error": message},
                "isError": True,
            }
        return {
            "content": [{"type": "text", "text": text}],
            "structuredContent": structured,
            "isError": False,
        }

    # ------------------------------------------------------------------ dispatch
    def _dispatch(self, method: str, params: Any) -> Any:
        if method == "initialize":
            requested = None
            if isinstance(params, dict):
                requested = params.get("protocolVersion")
            if isinstance(requested, str) and requested:
                protocol_version = requested
            else:
                protocol_version = DEFAULT_PROTOCOL_VERSION
            return {
                "protocolVersion": protocol_version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "title": "skein code graph", "version": __version__},
                "instructions": (
                    "Deterministic local codebase knowledge graph. Use skein_find to locate "
                    "symbols, skein_callers/callees/impact/path to reason about dependencies, "
                    "and skein_outline for file structure. Every edge includes file:line and "
                    "its resolution (exact, name_match, unresolved)."
                ),
            }
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": TOOLS}
        if method == "tools/call":
            return self._handle_tools_call(params)
        if method == "shutdown":
            return {}
        raise JSONRPCError(-32601, f"Method not found: {method}")

    def _handle_single(self, message: Any) -> Optional[Dict[str, Any]]:
        if not isinstance(message, dict):
            return _error_response(None, -32600, "Invalid Request: expected a JSON object")
        has_id = "id" in message
        request_id = message.get("id")
        method = message.get("method")
        if not isinstance(method, str):
            if not has_id:
                return None
            return _error_response(request_id, -32600, "Invalid Request: missing method")
        is_notification = not has_id
        if is_notification or method.startswith("notifications/"):
            # notifications/initialized and other notifications never get a response.
            return None
        params = message.get("params")
        try:
            result = self._dispatch(method, params)
        except JSONRPCError as exc:
            return _error_response(request_id, exc.code, exc.message, exc.data)
        except Exception as exc:
            return _error_response(request_id, -32603, f"Internal error: {type(exc).__name__}: {exc}")
        return _ok_response(request_id, result)

    def handle(self, message: Any) -> Optional[Any]:
        """Handle one decoded JSON-RPC message (or batch). Returns response or None."""
        if isinstance(message, list):
            if not message:
                return _error_response(None, -32600, "Invalid Request: empty batch")
            responses = []
            for item in message:
                response = self._handle_single(item)
                if response is not None:
                    responses.append(response)
            return responses or None
        return self._handle_single(message)


def serve_stdio(db_path: str | Path, stdin=None, stdout=None) -> int:
    """Serve newline-delimited JSON-RPC 2.0 over binary stdio pipes until EOF."""
    input_stream = stdin if stdin is not None else sys.stdin.buffer
    output_stream = stdout if stdout is not None else sys.stdout.buffer
    server = SkeinMCPServer(db_path)

    def write_response(payload: Any) -> None:
        # Valid JSON inputs may contain lone UTF-16 surrogate escapes (\ud800),
        # which Python accepts but UTF-8 cannot encode. Keep readable UTF-8 for
        # normal text, and turn unpaired surrogates into JSON \uXXXX escapes via
        # backslashreplace so the wire bytes are always valid UTF-8 JSON.
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
        output_stream.write(data.encode("utf-8", errors="backslashreplace"))
        output_stream.flush()

    while True:
        try:
            line = input_stream.readline()
        except KeyboardInterrupt:
            break
        if not line:
            break
        if isinstance(line, bytes):
            text = line.decode("utf-8", errors="replace")
        else:
            text = str(line)
        if not text.strip():
            continue
        try:
            message = json.loads(text)
        except (ValueError, RecursionError):
            # Deeply nested JSON (e.g. "[" * 20000) raises RecursionError instead
            # of ValueError. Reply with a bounded parse error and keep serving.
            try:
                write_response(_error_response(None, -32700, "Parse error: invalid JSON"))
            except (BrokenPipeError, OSError):
                break
            continue
        try:
            response = server.handle(message)
        except Exception as exc:  # last-resort guard: never let one line kill the session
            response = _error_response(
                None, -32603, f"Internal error: {type(exc).__name__}"
            )
        if response is not None:
            try:
                write_response(response)
            except (BrokenPipeError, OSError):
                break
    return 0


def run_mcp(db_path: str | Path) -> int:
    """Entry point used by the CLI; keeps stdout clean for protocol messages."""
    try:
        return serve_stdio(db_path)
    except KeyboardInterrupt:
        return 0
