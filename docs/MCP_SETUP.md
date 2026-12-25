# MCP Setup — connect skein to your coding agent

`skein mcp` starts a local **Model Context Protocol** server over stdio. It reads the code graph built by `skein index` and exposes it as seven tools, so your agent can ask "who calls `parse_config`?" instead of grepping. There is no network listener, no daemon, no API key, and no cloud service.

## Before you start

```bash
cd your-repo
skein index .
skein stats          # sanity check: the graph should have nodes and edges
```

The server reads `<current working directory>/.skein/graph.db` (or the path given with the global `--db` flag, or `$SKEIN_DB`). If the index is missing, every tool call returns a readable `isError` result telling you to run `skein index`; the server itself still starts.

## Tools

| Tool | Arguments | Returns |
|---|---|---|
| `skein_find` | `pattern` (string, required), `limit` (integer 1–100, default 20) | Ranked matches with kind, qualified name, and `file:line` |
| `skein_callers` | `symbol` (qualified name, unique short name, or node id) | Direct callers with call-site `file:line` and edge resolution |
| `skein_callees` | `symbol` | Direct callees with `file:line` and edge resolution |
| `skein_impact` | `symbol`, `depth` (integer 0–20, default 3) | Reverse-reachable impact set across calls, imports, inheritance, and references |
| `skein_outline` | `file` (repo-relative path or unique suffix) | Symbols defined in the file, as an indented tree |
| `skein_path` | `from`, `to` | Shortest directed call/import path, one entry per hop with `file:line` and resolution |
| `skein_stats` | none | Index sizes, files by language, nodes by kind, edges by kind and resolution |

Every successful call returns a human-readable text block in `content[0].text` for the model **and** the full JSON in `structuredContent` for your client. Input problems (unknown symbol, missing index, bad arguments) come back as a normal tool result with `isError: true` and the message in `content[0].text`, so the model can read what went wrong and retry. Unknown tool names are JSON-RPC errors (`-32602`).

Protocol details: newline-delimited JSON-RPC 2.0 over stdin/stdout. The server advertises protocol version `2025-06-18` by default, echoes the `protocolVersion` the client requests, and works with clients built for `2025-06-18`, `2025-03-26`, or `2024-11-05`. Capability: `tools` only (`listChanged: false`). Nothing except protocol messages is ever written to stdout.

---

## Claude Code

Add the server at user scope for every project:

```bash
claude mcp add skein -- skein mcp
```

Or commit a project-scoped `.mcp.json` at the repository root:

```json
{
  "mcpServers": {
    "skein": {
      "command": "skein",
      "args": ["mcp"]
    }
  }
}
```

Run `/mcp` inside Claude Code to confirm the connection and list the tools. The paste-ready `CLAUDE.md` snippet and example prompts live in [`extras/integrations/claude-code.md`](../extras/integrations/claude-code.md).

## OpenAI Codex

Register the server with the CLI:

```bash
codex mcp add skein -- skein mcp
```

Or edit `~/.codex/config.toml` directly:

```toml
[mcp_servers.skein]
command = "skein"
args = ["mcp"]
```

Confirm with `codex mcp list`. The `AGENTS.md` snippet and example prompts live in [`extras/integrations/codex.md`](../extras/integrations/codex.md).

## OpenCode

Add to `opencode.json` (or `opencode.jsonc`) at the repository root:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "skein": {
      "type": "local",
      "command": ["skein", "mcp"],
      "enabled": true
    }
  }
}
```

Restart OpenCode after editing the config; the seven `skein_*` tools appear under the `skein` MCP server. The `AGENTS.md` snippet and example prompts live in [`extras/integrations/opencode.md`](../extras/integrations/opencode.md).

## Cursor

Create `.cursor/mcp.json` at the repository root (or `~/.cursor/mcp.json` for every project):

```json
{
  "mcpServers": {
    "skein": {
      "command": "skein",
      "args": ["mcp"]
    }
  }
}
```

Enable the server under **Cursor Settings → MCP** and confirm the tools are listed with a green status. The always-on `.cursor/rules/skein.mdc` rule and example prompts live in [`extras/integrations/cursor.md`](../extras/integrations/cursor.md).

---

## If `skein` is not on `PATH`

Point the config at the interpreter that has skein installed:

```json
{
  "mcpServers": {
    "skein": {
      "command": "/path/to/venv/bin/python",
      "args": ["-m", "skein", "mcp"]
    }
  }
}
```

On Windows, use the full path to `python.exe` with forward slashes (`C:/Users/you/venv/Scripts/python.exe`), or escape backslashes in JSON (`C:\\Users\\you\\venv\\Scripts\\python.exe`). In TOML (Codex), use single-quoted literal strings or single backslashes. In OpenCode, the equivalent is `"command": ["python", "-m", "skein", "mcp"]`.

## If your client starts servers from a different directory

Some clients launch MCP servers from your home directory rather than the project root. Pass the database explicitly with the global `--db` flag (it goes **before** `mcp`):

```json
{
  "mcpServers": {
    "skein": {
      "command": "skein",
      "args": ["--db", "/absolute/path/to/your-repo/.skein/graph.db", "mcp"]
    }
  }
}
```

## Keeping the graph fresh

The server opens the database on every tool call, so after you edit code just run `skein index` (or keep `skein watch . --interval 2` running) — no restart of the MCP server or the agent is needed. Until you re-index, queries answer from the last indexed snapshot.

## Other clients

Gemini CLI and Windsurf configs are in [`extras/integrations/gemini-cli.md`](../extras/integrations/gemini-cli.md) and [`extras/integrations/windsurf.md`](../extras/integrations/windsurf.md). Any MCP client that supports stdio servers with a command and arguments works the same way: run `skein mcp` (optionally `skein --db PATH mcp`) in the repository.

---

## Raw JSON-RPC transcript

This is a real session, captured by piping newline-delimited requests into `python -m skein mcp` from `docs/demo/threaddesk` with its graph already indexed. Requests go in on stdin one JSON object per line; responses come out on stdout one JSON object per line. The `notifications/initialized` notification gets no response; the seven requests below produce six responses.

### 1. `initialize`

Request:

```json
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"transcript-demo","version":"1.0"}}}
```

Response:

```json
{"jsonrpc":"2.0","id":1,"result":{"protocolVersion":"2025-06-18","capabilities":{"tools":{"listChanged":false}},"serverInfo":{"name":"skein","title":"skein code graph","version":"0.1.0"},"instructions":"Deterministic local codebase knowledge graph. Use skein_find to locate symbols, skein_callers/callees/impact/path to reason about dependencies, and skein_outline for file structure. Every edge includes file:line and its resolution (exact, name_match, unresolved)."}}
```

### 2. `notifications/initialized` (notification, no response)

```json
{"jsonrpc":"2.0","method":"notifications/initialized"}
```

### 3. `tools/list`

Request:

```json
{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}
```

<details>
<summary>Raw response (2,462 bytes, one line)</summary>

```json
{"jsonrpc":"2.0","id":2,"result":{"tools":[{"name":"skein_find","description":"Fuzzy-search symbols, modules, and docs in the local code graph. Returns ranked nodes with kind, qualified name, and file:line.","inputSchema":{"type":"object","properties":{"pattern":{"type":"string","description":"Symbol name or fuzzy fragment."},"limit":{"type":"integer","minimum":1,"maximum":100,"default":20,"description":"Maximum results (default 20)."}},"required":["pattern"],"additionalProperties":false}},{"name":"skein_callers","description":"Find direct callers of a symbol, with call-site file:line and edge resolution.","inputSchema":{"type":"object","properties":{"symbol":{"type":"string","description":"Qualified name, unique short name, or node id."}},"required":["symbol"],"additionalProperties":false}},{"name":"skein_callees","description":"Find symbols directly called by a symbol, with file:line and resolution.","inputSchema":{"type":"object","properties":{"symbol":{"type":"string","description":"Qualified name, unique short name, or node id."}},"required":["symbol"],"additionalProperties":false}},{"name":"skein_impact","description":"Reverse-reachable impact set for a symbol across calls, imports, inheritance, and references, limited by depth.","inputSchema":{"type":"object","properties":{"symbol":{"type":"string","description":"Qualified name, unique short name, or node id."},"depth":{"type":"integer","minimum":0,"maximum":20,"default":3,"description":"Maximum reverse hops (default 3)."}},"required":["symbol"],"additionalProperties":false}},{"name":"skein_outline","description":"Show the symbols defined in a file, with line ranges and file metadata.","inputSchema":{"type":"object","properties":{"file":{"type":"string","description":"Repository-relative file path (or a unique path suffix)."}},"required":["file"],"additionalProperties":false}},{"name":"skein_path","description":"Find the shortest directed call/import path between two graph nodes. Each hop includes the explaining file:line and resolution.","inputSchema":{"type":"object","properties":{"from":{"type":"string","description":"Start symbol or node."},"to":{"type":"string","description":"Destination symbol or node."}},"required":["from","to"],"additionalProperties":false}},{"name":"skein_stats","description":"Summarize index size, files, nodes by kind, edges by kind, and edge resolutions.","inputSchema":{"type":"object","properties":{},"additionalProperties":false}}]}}
```

</details>

### 4. `tools/call` → `skein_find`

Request:

```json
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"skein_find","arguments":{"pattern":"parse_config"}}}
```

Response:

```json
{"jsonrpc":"2.0","id":3,"result":{"content":[{"type":"text","text":"Matches for 'parse_config' (1):\n  1200  config.parse_config  [function]  config.py:68"}],"structuredContent":{"pattern":"parse_config","count":1,"results":[{"id":"n_33da0d609a5ca954","kind":"function","name":"parse_config","qualified_name":"config.parse_config","file":"config.py","line_start":68,"line_end":89,"lang":"python","score":1200}]},"isError":false}}
```

### 5. `tools/call` → `skein_callers`

Request:

```json
{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"skein_callers","arguments":{"symbol":"parse_config"}}}
```

Response:

```json
{"jsonrpc":"2.0","id":4,"result":{"content":[{"type":"text","text":"Callers of config.parse_config [function] — 2\n  api.create_app  [function]  api.py:21  (exact)\n  cli.load_settings  [function]  cli.py:62  (exact)"}],"structuredContent":{"symbol":{"id":"n_33da0d609a5ca954","kind":"function","name":"parse_config","qualified_name":"config.parse_config","file":"config.py","line_start":68,"line_end":89,"lang":"python"},"count":2,"callers":[{"node":{"id":"n_8d377da448bbdaa4","kind":"function","name":"create_app","qualified_name":"api.create_app","file":"api.py","line_start":19,"line_end":23,"lang":"python"},"edge":{"src":"n_8d377da448bbdaa4","dst":"n_33da0d609a5ca954","kind":"calls","file":"api.py","line":21,"resolution":"exact"}},{"node":{"id":"n_9ed5dbe9f62b1c7d","kind":"function","name":"load_settings","qualified_name":"cli.load_settings","file":"cli.py","line_start":60,"line_end":66,"lang":"python"},"edge":{"src":"n_9ed5dbe9f62b1c7d","dst":"n_33da0d609a5ca954","kind":"calls","file":"cli.py","line":62,"resolution":"exact"}}]},"isError":false}}
```

### 6. `tools/call` → `skein_impact` (depth 1)

Request:

```json
{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"skein_impact","arguments":{"symbol":"parse_config","depth":1}}}
```

<details>
<summary>Raw response (2,583 bytes, one line)</summary>

```json
{"jsonrpc":"2.0","id":5,"result":{"content":[{"type":"text","text":"Impact of config.parse_config [function] (depth 1) — 2 impacted\n  d1  api.create_app  [function]  api.py:19\n      via calls (exact) from config.parse_config — api.py:21\n  d1  cli.load_settings  [function]  cli.py:60\n      via calls (exact) from config.parse_config — cli.py:62"}],"structuredContent":{"symbol":{"id":"n_33da0d609a5ca954","kind":"function","name":"parse_config","qualified_name":"config.parse_config","file":"config.py","line_start":68,"line_end":89,"lang":"python"},"depth":1,"count":2,"impacted":[{"node":{"id":"n_8d377da448bbdaa4","kind":"function","name":"create_app","qualified_name":"api.create_app","file":"api.py","line_start":19,"line_end":23,"lang":"python"},"distance":1,"via":{"src":"n_8d377da448bbdaa4","dst":"n_33da0d609a5ca954","kind":"calls","file":"api.py","line":21,"resolution":"exact"},"via_node":{"id":"n_33da0d609a5ca954","kind":"function","name":"parse_config","qualified_name":"config.parse_config","file":"config.py","line_start":68,"line_end":89,"lang":"python"}},{"node":{"id":"n_9ed5dbe9f62b1c7d","kind":"function","name":"load_settings","qualified_name":"cli.load_settings","file":"cli.py","line_start":60,"line_end":66,"lang":"python"},"distance":1,"via":{"src":"n_9ed5dbe9f62b1c7d","dst":"n_33da0d609a5ca954","kind":"calls","file":"cli.py","line":62,"resolution":"exact"},"via_node":{"id":"n_33da0d609a5ca954","kind":"function","name":"parse_config","qualified_name":"config.parse_config","file":"config.py","line_start":68,"line_end":89,"lang":"python"}}],"by_distance":{"1":[{"node":{"id":"n_8d377da448bbdaa4","kind":"function","name":"create_app","qualified_name":"api.create_app","file":"api.py","line_start":19,"line_end":23,"lang":"python"},"via":{"src":"n_8d377da448bbdaa4","dst":"n_33da0d609a5ca954","kind":"calls","file":"api.py","line":21,"resolution":"exact"},"via_node":{"id":"n_33da0d609a5ca954","kind":"function","name":"parse_config","qualified_name":"config.parse_config","file":"config.py","line_start":68,"line_end":89,"lang":"python"}},{"node":{"id":"n_9ed5dbe9f62b1c7d","kind":"function","name":"load_settings","qualified_name":"cli.load_settings","file":"cli.py","line_start":60,"line_end":66,"lang":"python"},"via":{"src":"n_9ed5dbe9f62b1c7d","dst":"n_33da0d609a5ca954","kind":"calls","file":"cli.py","line":62,"resolution":"exact"},"via_node":{"id":"n_33da0d609a5ca954","kind":"function","name":"parse_config","qualified_name":"config.parse_config","file":"config.py","line_start":68,"line_end":89,"lang":"python"}}]}},"isError":false}}
```

</details>

### 7. `tools/call` with an unknown symbol (error result)

Request:

```json
{"jsonrpc":"2.0","id":6,"method":"tools/call","params":{"name":"skein_callers","arguments":{"symbol":"does_not_exist"}}}
```

Response:

```json
{"jsonrpc":"2.0","id":6,"result":{"content":[{"type":"text","text":"Error: No symbol or node matches 'does_not_exist'. Try `skein find does_not_exist`."}],"structuredContent":{"error":"No symbol or node matches 'does_not_exist'. Try `skein find does_not_exist`."},"isError":true}}
```

Notice that tool-level failures are **not** JSON-RPC errors: the call succeeds at the protocol level and returns `isError: true` with an explanation the model can act on. Malformed JSON gets a `-32700` parse error, an unknown method gets `-32601`, and invalid params or an unknown tool name get `-32602`.

### Try it yourself

```bash
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"curl","version":"0"}}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"skein_callers","arguments":{"symbol":"parse_config"}}}' \
  | skein mcp
```

On Windows PowerShell, pipe the same lines from a here-string:

```powershell
@(
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"ps","version":"0"}}}'
  '{"jsonrpc":"2.0","method":"notifications/initialized"}'
  '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"skein_callers","arguments":{"symbol":"parse_config"}}}'
) | skein mcp
```
