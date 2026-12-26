<p align="center">
  <img src="assets/banner.svg" alt="skein — Stop grepping. Start asking who calls this." width="100%">
</p>

# Stop grepping. Start asking who calls this.

### skein — any codebase, unknotted into a queryable graph.

[![CI](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![Zero runtime dependencies](https://img.shields.io/badge/dependencies-0-34d399)
![MCP stdio server](https://img.shields.io/badge/MCP-stdio-8b5cf6)
![License MIT](https://img.shields.io/badge/license-MIT-blue)
![No embeddings](https://img.shields.io/badge/embeddings-none-64748b)

`skein` parses a repository into a deterministic graph of files, symbols, imports, calls, inheritance, and docs, stores it in one SQLite file (`.skein/graph.db`), and lets you — or your coding agent — ask structural questions in milliseconds:

- **Who calls this function?** → `skein callers`
- **What breaks if I change it?** → `skein impact`
- **How does `main` reach the database write?** → `skein path`
- **What's in this file?** → `skein outline` / `skein file`
- **Let my agent ask the same questions** → `skein mcp`
- **See the whole graph** → `skein viz`

Pure Python 3.10+ standard library. No runtime dependencies. No vector store. No LLM calls. No daemon. No telemetry. Every edge carries `file:line` and an honest resolution (`exact`, `name_match`, or `unresolved`).

---

## Why now: the graph-native wave

December 2026 made two things clear:

- **[graphify](https://github.com/Graphify-Labs/graphify) is riding a +164k/yr growth wave** and made "turn a codebase into a graph" a mainstream expectation for agent tooling.
- **[archify](https://github.com/tt-a1i/archify) is riding a +14.6k/mo growth wave** and made architecture-level diagrams and diagnosis a normal part of a developer's day.

That wave leaves one question under-served: *what does my coding agent call mid-task when it needs to know who calls a function, what a rename breaks, or which path reaches a DB write?*

Graphs for human-readable knowledge maps (graphify) and diagrams (archify) are wonderful, but they are broad, heavier, and often need a model or an LLM pass. A coding agent needs something narrower, faster, offline, deterministic, and auditable — a local call graph it can query over MCP before editing a line. That is skein:

| | graphify / archify | skein |
|---|---|---|
| Primary job | Knowledge graph, diagrams, reports | Precise-enough call/import/containment graph for refactor and agent questions |
| Runtime | Python + tree-sitter / Node + LLM optional | Pure Python stdlib |
| Storage | JSON / artifacts | One SQLite file you can `sqlite3` yourself |
| Edge provenance | Extracted / inferred / ambiguous | `exact` / `name_match` / `unresolved` + `file:line` |
| Interfaces | CLI, viewer, skill | CLI, MCP stdio server, single-file HTML viewer, JSON/Mermaid/DOT export |

Read the longer, honest comparison (including where skein loses) in [`docs/COMPARISON.md`](docs/COMPARISON.md).

---

## Quickstart: 3 commands

No install, no pip, no dependencies — just Python 3.10+ and this repository:

```bash
python -m skein index examples/sample-repo                                                      # 1. build .skein/graph.db
python -m skein --db examples/sample-repo/.skein/graph.db callers py.util.normalize_sku         # 2. ask who calls it
python -m skein --db examples/sample-repo/.skein/graph.db path py.app.main py.util.normalize_sku  # 3. trace the path
```

Want the `skein` command on your `PATH`? Install the package (still zero runtime dependencies), then query from inside any repo:

```bash
pip install -e .                  # optional: exposes `skein` (pip/setuptools build only)
cd examples/sample-repo
skein index && skein callers py.util.normalize_sku && skein viz --out graph.html
```

For your own repository:

```bash
cd /path/to/your/repo
skein index                  # writes .skein/graph.db, skips unchanged files on every later run
skein stats                  # 128 edges, 74 nodes... what's actually in there
skein find <name>            # fuzzy-search symbols
skein mcp                    # expose the same graph to your coding agent
```

Indexing a 17-file, 253-line, four-language sample repository takes ~0.2 seconds. The graph is 74 nodes and 128 edges in a 160 KB SQLite file. Nothing leaves your machine.

---

## Query showcase (real output from `examples/sample-repo`)

The fixture is a tiny order-pricing pipeline written in Python, TypeScript, Go, and Rust, plus Markdown/JSON/YAML docs. Paths below were shortened to `…/sample-repo`; counts, line numbers, and resolutions are verbatim output of skein 0.1.0.

```console
$ cd examples/sample-repo && skein index .
Indexed …/sample-repo
  files: 17 scanned, 17 parsed, 0 skipped, 0 removed (+17 new, ~0 changed)
  graph: 74 nodes, 128 edges
  edges: contains 29, defines 28, imports 17, calls 45, inherits 3, references 6  (exact 107, name_match 5, unresolved 16)
  graph db: …/sample-repo/.skein/graph.db  [209.6 ms]
```

Run `skein index` again with no edits and it reports `0 parsed, 17 skipped` in tens of milliseconds — content hashes decide what to reparse.

### Who calls this?

```console
$ skein callers py.util.normalize_sku
Callers of py.util.normalize_sku [function] — 1
  py.core.validate_order  [function]  py/core.py:13  (exact)
```

```console
$ skein callees py.core.price_order
Callees of py.core.price_order [function] — 2
  py.core.validate_order  [function]  py/core.py:23  (exact)
  py.models.Order.total  [method]  py/core.py:24  (name_match)
```

`exact` means the resolver followed an import binding. `name_match` is shown right next to it because `order.total()` has an inferred receiver (`order` is a local variable, and skein does not pretend to know its type); exactly one method named `total` exists in Python, so it is listed — and labeled. The full callee explanation is one query away.

### What breaks if I change it?

```console
$ skein impact py.util.normalize_sku
Impact of py.util.normalize_sku [function] (depth 3) — 4 impacted
  d1  py.core.validate_order  [function]  py/core.py:11
      via calls (exact) from py.util.normalize_sku — py/core.py:13
  d2  py.core.price_order  [function]  py/core.py:21
      via calls (exact) from py.core.validate_order — py/core.py:23
  d3  py.app.main  [function]  py/app.py:7
      via calls (exact) from py.core.price_order — py/app.py:9
  d3  py.reporting.build_report  [function]  py/reporting.py:7
      via calls (exact) from py.core.price_order — py/reporting.py:8
```

`impact` runs a reverse BFS over `calls`, `imports`, `inherits`, and `references`, up to `--depth N` (default 3). Every reached node shows the exact edge that pulled it in. Try `skein impact py.models.BaseEntity --depth 1` to see subclasses (`inherits`), or `skein impact rust::service::Priced --depth 1` for the Rust trait implementation.

### How does one symbol reach another?

```console
$ skein path py.app.main py.util.normalize_sku
Shortest call/import path: py.app.main -> py.util.normalize_sku (3 hops)
  1. py.app.main [function] --calls (exact)--> py.core.price_order [function]
     explained by py/app.py:9  (py/app.py:7)
  2. py.core.price_order [function] --calls (exact)--> py.core.validate_order [function]
     explained by py/core.py:23  (py/core.py:21)
  3. py.core.validate_order [function] --calls (exact)--> py.util.normalize_sku [function]
     explained by py/core.py:13  (py/core.py:11)
```

BFS over directed `calls` and `imports` edges; if there is no route, it prints `No call/import path...` and exits `1`. `--json` returns the node chain, edge chain, per-hop steps, every `file:line`, and every resolution.

### Find, outline, and inspect a file

```console
$ skein find normalize
Matches for 'normalize' (2):
  1056  py.util.normalize_sku  [function]  py/util.py:15
  1052  py.reporting.normalize_display  [function]  py/reporting.py:13
```

```console
$ skein outline py/core.py
py/core.py  [python]  24 lines, 4 symbols
  module   core  [py.core]  L1-24
    class    ValidationError  [py.core.ValidationError]  L7-8
    function validate_order  [py.core.validate_order]  L11-18
    function price_order  [py.core.price_order]  L21-24
```

```console
$ skein file py/core.py
py/core.py  [python]  24 lines, 4 symbols
Symbols:
  module   core  [py.core]  L1-24
    class    ValidationError  [py.core.ValidationError]  L7-8
    function validate_order  [py.core.validate_order]  L11-18
    function price_order  [py.core.price_order]  L21-24
Imports (2):
  py/core.py:3  exact      -> py.models  [module]
  py/core.py:4  exact      -> py.util  [module]
Imported by (2):
  py.app  py/app.py:3  (exact)
  py.reporting  py/reporting.py:3  (exact)
```

Other languages resolve through the same engine. For example, `skein callers go.calc.Subtotal` finds Go's cross-file `BuildReport`, `skein path ts/src/index.run ts/src/util.formatLabel` walks TypeScript's `Greeter.greet` to `formatLabel`, and `skein callers rust::math::add` finds both `rust::main` and `Checkout::line_total`.

### All commands

| Command | What it answers | Flags |
|---|---|---|
| `skein index [path]` | Parse changed files, rebuild the graph, purge removed files | `--force`, `--exclude PATTERN` (repeatable), `--json` |
| `skein stats` | Files, lines, nodes by kind, edges by kind, resolution breakdown, parse notes | `--json` |
| `skein find <pattern>` | Fuzzy symbol/file/doc search, ranked | `--limit N`, `--json` |
| `skein callers <symbol>` | Direct callers with call-site `file:line` and resolution | `--json` |
| `skein callees <symbol>` | Direct resolved callees with `file:line` and resolution | `--json` |
| `skein outline <file>` | Contained symbol tree for a file | `--json` |
| `skein impact <symbol>` | Reverse-reachable dependency set, with the explaining edge per node | `--depth N` (default 3), `--json` |
| `skein path <from> <to>` | Shortest directed call/import path, hop-by-hop explanation | `--json` |
| `skein file <file>` | Symbols + outgoing imports + incoming importers | `--json` |
| `skein export` | Entire graph as JSON, Mermaid flowchart, or Graphviz DOT | `--format json\|mermaid\|dot`, `--out FILE`, `--limit N`, `--json` alias |
| `skein viz` | Self-contained interactive HTML viewer | `--out graph.html`, `--limit 1500`, `--json` |
| `skein mcp` | MCP stdio server (JSON-RPC 2.0, newline-delimited) | global `--db PATH`, or `$SKEIN_DB` |
| `skein watch [path]` | Poll and re-index on an interval; one stats line per change (or no-change) check | `--interval SECONDS` (default 5), `--once`, `--exclude`, `--json` |

Every command except `mcp`/`export`/`viz` prints human text and accepts `--json`; `export --format json` is the JSON graph export. Global `--db PATH` (before the subcommand) points any query at a graph outside the current directory, e.g. `skein --db examples/sample-repo/.skein/graph.db callers py.util.normalize_sku`.

Ambiguous short names (like `main`, which exists in both Python and Rust in the sample) return a helpful error listing the candidates; use a qualified name (`py.app.main`) or a unique suffix (`app.main`). Ambiguity is never silently resolved.

---

## Interactive viewer: one HTML file, zero network

```console
$ cd examples/sample-repo && skein viz --out graph.html --limit 1500
Wrote …/sample-repo/graph.html (89.5 KB) — 74/74 nodes, 112/128 resolved edges
  Open the file in any browser; no server or network is needed.
```

Open `graph.html` by double-clicking it. Everything — CSS, JavaScript, and graph JSON — is inlined.

- **Canvas force-directed layout** with a Barnes-Hut quadtree for repulsion; no library, no CDN, no `fetch`. Layout auto-frames as it settles.
- **Search box** for names, qualified names, and paths; live dropdown, `Enter` jumps to the top match, matches highlight in the graph.
- **Click any node** to highlight its neighborhood and open the inspector with qualified name, kind, language, line span, `Copy file:line`, and every incoming/outgoing edge grouped by kind, with target name, resolution badge, and `file:line`. Unresolved calls/imports are listed too.
- **Kind color legend doubles as a filter.** Toggle `file`, `module`, `class`, `function`, `method`, `struct`, `trait`, and `doc` chips; edges follow the visible kinds.
- **Drag** nodes, pan the background, scroll to zoom, `Fit` / `Pause` / `Relayout`, hover tooltips, `/` to search, `Esc` to clear.
- **Embedded JSON** (`<script id="skein-data" type="application/json">`) is escaped against script-breakout; the viewer works from `file://` with no server.
- If the graph exceeds `--limit` (default 1500 nodes), symbols are prioritized and a banner tells you how many of how many are shown; rerun with a larger `--limit` for everything.

The viewer draws the 112 edges with both endpoints embedded; the 16 unresolved edges still appear in the inspector for nodes that have them.

---

## MCP server: give your agent the graph

`skein mcp` starts a local MCP server on **stdio** speaking newline-delimited JSON-RPC 2.0. It supports `initialize`, `notifications/initialized`, `ping`, `tools/list`, and `tools/call`. stdout is reserved strictly for protocol messages; nothing else is printed.

| MCP tool | Arguments | Returns (text + `structuredContent`) |
|---|---|---|
| `skein_find` | `pattern`, optional `limit` (1–100, default 20) | Ranked matching nodes with kind, qualified name, `file:line`, score |
| `skein_callers` | `symbol` | Direct callers: node + edge (`file`, `line`, `resolution`) |
| `skein_callees` | `symbol` | Direct resolved callees: node + edge |
| `skein_impact` | `symbol`, optional `depth` (0–20, default 3) | Reverse-reachable impacted nodes by distance, with the explaining edge |
| `skein_outline` | `file` | File metadata + symbol nodes with line spans |
| `skein_path` | `from`, `to` | Found/hops/nodes/edges/steps, or `found: false` (no error) |
| `skein_stats` | none | Files, lines, nodes/edges by kind, resolutions, DB size, last index time |

Each successful tool result has a concise `content[0].text` summary, a full JSON object in `structuredContent`, and `isError: false`. Tool failures (missing index, unknown symbol, ambiguous name, bad arguments) come back as `isError: true` with a readable message; the server stays alive. Unknown tools/methods and malformed JSON-RPC return standard JSON-RPC errors (`-32700`, `-32600`, `-32601`, `-32602`).

The server opens `.skein/graph.db` from its working directory on each call, so an index refresh (`skein index` or `skein watch`) is picked up without restarting. Pin another path with `skein --db /abs/path/.skein/graph.db mcp`.

### Claude Code

```bash
claude mcp add skein -- skein mcp
```

Or commit `.mcp.json` at your project root:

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

### Codex

```bash
codex mcp add skein -- skein mcp
```

Or edit `~/.codex/config.toml`:

```toml
[mcp_servers.skein]
command = "skein"
args = ["mcp"]
```

### OpenCode

Add to `opencode.json` (or `opencode.jsonc`) in your project:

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

### Cursor

Create `.cursor/mcp.json` at your project root (or `~/.cursor/mcp.json` globally):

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

**Not on `PATH`?** Use `"command": "python"` with `"args": ["-m", "skein", "mcp"]` (and `"env": {"PYTHONPATH": "/abs/path/to/skein-repo"}` if you didn't `pip install -e .`), or use the launcher's absolute path. To pin a graph in another directory, put `"--db", "/abs/path/.skein/graph.db"` **before** `"mcp"` in `args` / `command`.

More copy-paste agent snippets (Gemini CLI, Windsurf, VS Code tasks, `CLAUDE.md`/`AGENTS.md` rules, and 3 prompts per client) live in [`extras/integrations/`](extras/integrations/).

---

## No embeddings. Every edge explained.

Most "code intelligence" tools ask you to trust a similarity score. skein does not compute one. It builds edges from explicit source syntax and tells you exactly how each edge was obtained:

| `resolution` | Meaning | Example |
|---|---|---|
| `exact` | Import binding, lexical scope, module/package qualification, or explicit `self`/base relationship pointed to one symbol | `from .util import normalize_sku` then `normalize_sku(...)`; `self.line_total()` inside `Checkout`; `mod models` + `models.Order` |
| `name_match` | Receiver type was unknown (or a bare name had no local binding), but exactly one candidate of the right kind exists in the relevant scope | `order.total()` in Python when only one `total` method exists in Python; `entry.Total()` in Go; `c.Total()` in Rust; `inherits Base` when `Base` is globally unique |
| `unresolved` | External, builtin, ambiguous, or dynamic — no safe target. Stored as an edge with `dst: null` and a `target` label, never as a fake node and never presented as fact | `re.sub(...)`, `fmt.Sprintf(...)`, `println!` (macros are not call edges), `obj.unknown()` with multiple candidates |

For the sample repo that is **107 exact, 5 name_match, 16 unresolved** out of 128 edges. The unresolved ones are visible in `--json`, JSON export, MCP `structuredContent`, and the viewer's inspector. `skein path` and `skein impact` print the resolution of every hop, so you can judge each claim.

**No vector store, by design:**

- The index is reproducible: same tree in, same graph out. No embedding-model version drift, no approximate nearest-neighbor surprises.
- It is tiny: the sample graph is 160 KB; the SQLite file is readable by any language with a SQLite driver, no skein install required.
- It is auditable: open `.skein/graph.db` in any SQLite browser and inspect `edges` — every row has `src`, `dst`, `kind`, `file`, `line`, `resolution`, `target`.
- It is offline and fast: no API keys, no network calls, no GPU, no server process.

**Stable IDs:** each node id is `n_` + the first 16 hex characters of `SHA-1(path + "\0" + kind + "\0" + qualified_name)`. Nodes and edges are deduplicated and sorted deterministically, so graphs from the same tree diff cleanly.

**Honest limits** (also in [`docs/COMPARISON.md`](docs/COMPARISON.md)):

- Python is parsed with the real `ast` module. JS/TS, Go, Rust, and C/C++ use lexical masking plus regex/brace scanners, not compilers. They handle ordinary declarations, imports, methods, and call-shaped expressions; exotic generics, macros, preprocessor tricks, or template-language constructs may be missed or produce unresolved edges.
- Local variable types are not inferred. Dynamic receiver calls become `unresolved` if the method name is ambiguous and `name_match` if it is unique. `name_match` is a ranked clue, not a compiler guarantee.
- JSX/TSX is scanned line/brace-wise; complex JSX trees are not parsed as components. Rust macros are intentionally not treated as calls. C++ member functions and templates are only partially covered by the function-definition heuristic.
- One index root at a time; no cross-repo merge. No semantic communities, LLM summaries, or narrative reports. Use graphify or archify for those.
- Rust `enum` nodes use kind `struct`; Go `interface` and TypeScript `interface` nodes use kind `trait`; these map onto the eight stable node kinds.

---

## What gets indexed

| Language / input | Extensions | Extracted |
|---|---|---|
| Python | `.py`, `.pyi` | Modules, classes + bases, functions, methods, nested defs, decorators (`references`), imports (absolute/relative/aliases/star), call sites, inheritance. Syntax errors are recorded per file without aborting the index. |
| JavaScript / TypeScript | `.js`, `.jsx`, `.mjs`, `.cjs`, `.ts`, `.tsx` | ES imports/exports, `require` (plain and destructured), re-exports, `export function`, `export class` + `extends`, class methods/constructors, `const`/`let` arrow and function-expression functions, TS interfaces, calls (including inside `${...}` template interpolations), inheritance. |
| Go | `.go` | `func`, receiver methods, `type ... struct`, `type ... interface`, single and grouped `import` blocks, intra-package cross-file calls and calls through local imports. |
| Rust | `.rs` | `fn`, `struct`, `enum`, `trait` (+ default/required methods), `impl` inherent and trait methods, `mod` file imports, `use` trees (groups, aliases, globs, `crate::`/`self::`/`super::`), trait impl inheritance, calls and path-qualified calls. |
| C / C++ | `.c`, `.h`, `.cc`, `.cpp`, `.cxx`, `.hpp`, `.hh`, `.hxx` | Top-level function definitions via heuristic, call sites inside function bodies, `#include "local"` / `<system>`. |
| Docs | `.md`, `.markdown`, `.json`, `.yaml`, `.yml` | One `doc` node per file (Markdown uses the first heading as its name), Markdown local links, and JSON/YAML `$ref` values become `references` edges to indexed files. External links and URLs are ignored. |

**Node kinds:** `file`, `module`, `class`, `function`, `method`, `struct`, `trait`, `doc`.
**Edge kinds:** `contains` (file → module, class/struct/trait → member, function → nested definition), `defines` (module → top-level symbol), `imports`, `calls`, `inherits`, `references`.
**Node shape:** `{id, kind, name, qualified_name, file, line_start, line_end, lang}`.
**Edge shape:** `{src, dst, kind, file, line, resolution}` plus `target` when `dst` is `null`.

### Repository walking

`skein index` honors root and nested `.gitignore` files (comments, blank lines, negation, `/anchored`, `dir/` patterns, `*`, `?`, `**`, `[...]` classes with `!`/`^` negation and `[:name:]` sets) and repeatable `--exclude` globs. `.git`, `.skein`, `node_modules`, `__pycache__`, `.venv`, and `venv` are always skipped. Use `--exclude vendor --exclude '*.generated.py'` to layer extra ignores on top.

### Incremental re-indexing

1. Discover supported files.
2. SHA-256 each file and compare with the `files` table.
3. **Unchanged** files reuse cached parse facts — they are not read or parsed again.
4. **Changed/new** files are reparsed; **removed** files are purged.
5. All edges are re-resolved from the cached + new facts, so cross-file changes propagate (delete a callee in `b.py` and callers in untouched `a.py` flip from `exact` to `unresolved`).
6. If nothing changed and the DB exists, the write phase is skipped entirely.

`skein index --force` reparses everything.

---

## Architecture

```mermaid
flowchart LR
    A["Repository files"] --> B["ignore.py<br/>.gitignore + --exclude + built-in skips"]
    B --> C{"indexer.py<br/>SHA-256 content hash"}
    C -->|unchanged| F["files.facts<br/>cached parse facts"]
    C -->|new or changed| D["parsers/<br/>Python ast + JS/Go/Rust/C docs scanners"]
    D --> E["resolver.py<br/>import bindings · lexical scopes · package/crate scopes · attribute fallbacks"]
    F --> E
    E --> G[("(.skein/graph.db)<br/>nodes · edges · files · meta")]
    G --> H["queries.py<br/>find · callers · callees · outline · impact · path · file"]
    G --> I["export.py<br/>JSON · Mermaid · DOT"]
    G --> J["viz.py<br/>single-file HTML + canvas layout"]
    G --> K["mcp.py<br/>stdio JSON-RPC 2.0 · 7 tools"]
    H --> L["cli.py<br/>index · stats · watch · ..."]
```

**Pipeline in one sentence:** per-language scanners turn each file into a JSON-serialisable *fact* (nodes + local `contains`/`defines` edges + raw imports/calls/inherits/refs); `resolver.py` indexes every node, resolves cross-file references using import bindings and scopes, records unresolved edges with targets, and emits sorted nodes + deduplicated sorted edges; `storage.py` writes them into SQLite alongside cached facts.

### SQLite layout (`.skein/graph.db`)

| Table | Columns | Notes |
|---|---|---|
| `nodes` | `id` PK, `kind`, `name`, `qualified_name`, `file`, `line_start`, `line_end`, `lang` | Indexed on `name`, `qualified_name`, `file`, `kind`, `(lang, name)` |
| `edges` | `src`, `dst` nullable, `kind`, `file`, `line`, `resolution`, `target` | Indexed on `src`, `dst`, `kind`, `file`, `(src, dst, kind)`, `resolution` |
| `files` | `path` PK, `hash`, `lang`, `size`, `mtime`, `line_count`, `node_count`, `edge_count`, `indexed_at`, `error`, `facts` JSON | Content-hash incremental cache |
| `meta` | `key` PK, `value` | `schema_version`, `skein_version`, `last_indexed_at`, `stats_json`, file counts by language |

```sql
-- Who calls py.core.price_order, straight from SQLite?
SELECT caller.qualified_name, e.file, e.line, e.resolution
FROM edges AS e
JOIN nodes AS caller ON caller.id = e.src
JOIN nodes AS target ON target.id = e.dst
WHERE e.kind = 'calls' AND target.qualified_name = 'py.core.price_order';
```

### Project layout

```text
skein/
├── skein/                  # importable package (stdlib only)
│   ├── parsers/            # python.py, js.py, go.py, rust.py, c.py, docs.py, common.py
│   ├── cli.py              # argparse CLI entry point
│   ├── indexer.py          # incremental index pipeline
│   ├── resolver.py         # cross-file exact/name_match/unresolved resolver
│   ├── storage.py          # SQLite schema + atomic graph replacement
│   ├── queries.py          # queries + text renderers
│   ├── export.py           # JSON / Mermaid / DOT
│   ├── mcp.py              # MCP stdio JSON-RPC server
│   ├── viz.py              # self-contained HTML viewer
│   ├── ignore.py           # gitignore + --exclude walker
│   └── watch.py            # polling watcher
├── tests/                  # unittest suite (run with python -m unittest)
├── examples/sample-repo/   # Python + TypeScript + Go + Rust + docs fixture
├── docs/                   # SHOWCASE, COMPARISON, PITCH, demo repo, query cookbook
├── extras/                 # MCP configs & agent rules, VS Code tasks, CI graph diff
├── assets/                 # banner, logo, social preview SVGs
├── launch/LAUNCH.md        # Show HN, X thread, Reddit posts, title hooks
├── .github/workflows/ci.yml
├── CONTRIBUTING.md · CHANGELOG.md · SECURITY.md · CODE_OF_CONDUCT.md
├── LICENSE (MIT) · pyproject.toml
```

---

## Watch mode and CI

```bash
skein watch --interval 3                  # poll, re-index on change, print one stats line per cycle
skein watch --once --json                 # one cycle, machine-readable (useful in scripts/hooks)
skein watch . --exclude vendor --once
```

Unchanged polls are cheap: files are hashed, all rows are skipped, and no DB write happens. Output looks like:

```text
[07:00:15] 17 files · no changes · 74 nodes · 128 edges (exact 107, name_match 5, unresolved 16) · 10.4 ms
```

For CI, [`extras/ci/graph_diff.py`](extras/ci/graph_diff.py) and [`extras/ci/graph-diff.md`](extras/ci/graph-diff.md) show how to index base and head branches, diff exports, and fail on new cycles.

---

## Development and tests

```bash
python -m unittest discover -s tests -v
```

The suite runs with the standard library only and covers Python AST extraction, JS/TS/Go/Rust/C/doc scanners, cross-file resolution, incremental reindexing and purge behavior, every query (including `path` BFS and `impact` depths), JSON/Mermaid/DOT exports, HTML viewer generation (including XSS-safe embedding and optional `node --check` of the inline script), CLI JSON contracts, watch mode, and a real MCP round-trip over subprocess pipes. CI runs on Ubuntu, Windows, and macOS across Python 3.10, 3.12, and 3.13, plus a clean-venv wheel install. See [`CONTRIBUTING.md`](CONTRIBUTING.md) for the architecture rules and how to add a language parser.

More reading: [`docs/SHOWCASE.md`](docs/SHOWCASE.md) (five real questions answered on a larger demo repo), [`docs/QUERY_COOKBOOK.md`](docs/QUERY_COOKBOOK.md) (20 copy-paste patterns), [`docs/MCP_SETUP.md`](docs/MCP_SETUP.md) (raw JSON-RPC transcript and client configs), [`docs/COMPARISON.md`](docs/COMPARISON.md) (skein vs. graphify, archify, LSP, ctags, Sourcegraph), [`docs/PITCH.md`](docs/PITCH.md) (taglines/blurbs), [`docs/FAQ.md`](docs/FAQ.md), [`CHANGELOG.md`](CHANGELOG.md).

---

## Roadmap

- **0.2 — sharper resolution**
  - [ ] TS/JS local variable type hints (`const g = new Greeter()` → `exact` method calls)
  - [ ] `tsconfig.json` path aliases and barrel re-export chasing
  - [ ] `go.mod` module-path awareness and Cargo workspace crate roots
  - [ ] Python `self`/`cls` inherited-method lookup through resolved base classes
- **0.3 — richer graph, same footprint**
  - [ ] C++ class/struct member-function extraction and namespace scoping
  - [ ] Rust inline modules (`mod tests { ... }`) as nested module nodes
  - [ ] Call-back references for Go interface method sets and TS `implements`
  - [ ] Optional cycle diagnostics in `stats` / `export`
- **0.4 — workflow glue**
  - [ ] First-party GitHub Action wrapping `extras/ci/graph_diff.py`
  - [ ] `skein mcp` resources for outlines + code slices (tools stay the primary surface)
  - [ ] Viewer URL state for sharing a selected node/view (still no server)
  - [ ] Even faster incremental resolution for 100k+ node monorepos
- **Explicitly not planned in core:** embeddings/vector search, LLM calls, telemetry, cloud storage, or required third-party packages. Those belong in separate tools that can read `.skein/graph.db`.

Ideas and parser bug reports are welcome — open an issue with a tiny repro file and the expected/actual edge.

---

## Related

Sister projects from the same starforge crew, built on the same local-first, deterministic, agent-queryable philosophy:

- **[binlens-mcp](https://github.com/k1yr5/binlens-mcp)** — another MCP-native inspection tool from the crew.
- **[fleetdeck](https://github.com/k1yr5/fleetdeck)** — the crew's fleet/dashboard companion.

They compose with skein: keep the code graph local, keep your interfaces scriptable, and let the agent ask questions instead of guessing.

---

## Star skein ⭐

If skein saved you a grep — or saved your agent from editing a function with eleven callers — **star this repo**, share it with one teammate, and tell us what query you ran first. A reproducible bug report with a tiny fixture is worth ten stars.

**Stop grepping. Start asking who calls this.**
