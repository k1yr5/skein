# Frequently Asked Questions

Twelve questions people ask after the first `skein index .`. Answers describe skein 0.1.0; when a number is quoted it was measured on this repository and the example projects in `examples/` and `docs/demo/`.

---

## 1. Which languages does skein support?

Seven code languages plus three documentation formats:

| Language | Extensions | How it is parsed | What you get |
|---|---|---|---|
| Python | `.py`, `.pyi` | Full AST via the standard-library `ast` module | Modules, classes, functions, methods, nested functions, decorators (as `references`), imports (absolute/relative/aliases/star), inheritance, call sites |
| JavaScript / TypeScript | `.js`, `.jsx`, `.mjs`, `.cjs`, `.ts`, `.tsx` | Regex + brace scanner that ignores strings and comments | Modules, classes, methods, functions (including arrow functions bound to names), TypeScript interfaces (as `trait`), imports/requires, `extends`/`implements`, calls |
| Go | `.go` | Regex + brace scanner | Structs, interfaces (as `trait`), functions, methods with receivers, package imports, struct embedding, calls |
| Rust | `.rs` | Regex + brace scanner | Modules (`mod`/`use` trees), structs and enums (both mapped to kind `struct`), traits with their methods, functions, methods inside inherent and trait `impl` blocks, trait impls (as `inherits`), calls and path-qualified calls |
| C / C++ | `.c`, `.h`, `.cc`, `.cpp`, `.cxx`, `.hpp`, `.hh`, `.hxx` | Regex + brace scanner with string/comment masking | Top-level function definitions (via heuristic), `#include` (local and system), call sites inside function bodies. C++ member functions and templates are only partially covered, and overload resolution is not modeled |
| Markdown | `.md`, `.markdown` | Line scanner | A `doc` node (titled by the first heading) plus local link targets as `references` edges |
| JSON / YAML | `.json`, `.yaml`, `.yml` | Line scanner | A `doc` node plus local `$ref` targets as `references` edges |

Everything else is skipped. Files that fail to parse (for example a Python file with a syntax error) stay in the graph as a file node with an `error` note, and the rest of the repository is still indexed. Details and honest limits per language are in [`COMPARISON.md`](COMPARISON.md).

## 2. What does "best-effort calls" mean, and will I get false positives?

Every `calls` edge carries a `resolution` value, printed on every line of `callers`, `callees`, `impact`, and `path` output:

| Resolution | Meaning | Trust level |
|---|---|---|
| `exact` | Bound through an import, lexical scope, module/package qualification, or an explicit class/`self`/`cls`/`this`/`super`/base relationship | High. It reflects what the language's own scoping rules say. |
| `name_match` | The receiver's type was unknown, and exactly one symbol in the entire graph has that name | Medium. Often right, occasionally wrong. |
| `unresolved` | External, built-in, or ambiguous. The edge is kept with `dst = NULL` and the raw callee text in `target` | It is a fact ("this call exists"), not a claim about its target. Unresolved edges never appear in `callers`/`callees`/`impact`/`path`. |

So yes, false positives are possible — **only on `name_match` edges** — and they are labelled. Two real examples from skein's own graph:

- `skein.cli._run → skein.queries.Graph.find` (`name_match`, `skein/cli.py:212`) is right: `graph.find(...)` is called on a local `Graph` instance.
- `skein.ignore._glob_to_regex → skein.queries.Graph.find` (`name_match`, `skein/ignore.py:55`) is wrong: the code calls `pattern.find(...)` on a string, but `Graph.find` is the only method named `find` in the tree.

Ambiguous names are never guessed: if two methods named `close` exist, a call with an unknown receiver stays `unresolved` rather than picking one. To see every best-effort call edge in your own repo, use the query in [`QUERY_COOKBOOK.md`](QUERY_COOKBOOK.md#17-audit-resolution-quality-every-name_match-call-edge) (pattern 17). When a `name_match` edge matters for a decision, open the cited `file:line` and check.

## 3. Is indexing incremental? Do I have to re-index after every edit?

`skein index .` is incremental at the file level. It hashes every supported file with SHA-256 and compares the digest with the `files` table in `.skein/graph.db`:

- **Unchanged files** are not reparsed; their cached per-file facts are reused.
- **Changed and new files** are reparsed.
- **Deleted files** drop out of the graph.
- If nothing changed and the database is healthy, the resolver and the database write are skipped entirely.

On the threaddesk demo, a second `skein index .` with no edits prints `14 scanned, 0 parsed, 14 skipped` and takes about 6 ms. When something did change, the whole graph is re-resolved and rewritten in one SQLite transaction, which is still well under a second for typical repositories (about 0.6 s for this repository's own package, extras, and examples).

Queries never re-index implicitly, so the graph is as fresh as your last index run. Re-run `skein index` (or keep `skein watch . --interval 2` running) after editing or switching branches. Use `skein index . --force` to ignore the cache and reparse everything.

## 4. How big is `.skein/graph.db`?

Measured on three trees with skein 0.1.0:

| Tree | Indexed files | Lines | Nodes | Edges | `graph.db` |
|---|---|---|---|---|---|
| `examples/sample-repo` (Python, TS, Go, Rust, docs) | 17 | 253 | 74 | 128 | 159,744 bytes (0.16 MB) |
| `docs/demo/threaddesk` (12 Python modules + docs) | 14 | 972 | 105 | 475 | 303,104 bytes (0.30 MB) |
| `skein/` + `extras/` + `examples/` | 50 | 9,312 | 330 | 2,719 | 1,265,664 bytes (1.27 MB) |

Size tracks nodes, edges, and cached per-file facts, not source bytes: the `files.facts` column stores the JSON needed for incremental re-indexing, and it is the largest single contributor. Call-heavy code compresses worse than dense class hierarchies. Expect roughly **0.15–0.35 MB per 1,000 lines of source** once a tree is past the fixed overhead; a 100k-line codebase lands in the low tens of megabytes.

The database is a single file (`journal_mode = DELETE`, no WAL sidecar left behind). The HTML viewer is separate: 137 KB for threaddesk. `.skein/` is ignored by skein's own walker and should normally be added to your `.gitignore`.

## 5. Why is there no embedding or vector store?

Because "who calls `parse_config`" is not a similarity question. It is a traversal over explicit edges, and skein is built to answer it deterministically:

- **Same tree in, same graph out.** Node IDs are SHA-1 hashes of `(file, kind, qualified_name)`; edges are sorted; there is no model version, no approximate nearest-neighbour index, and no drift between runs or machines.
- **Every answer cites evidence.** Each call/import/inherit/reference edge carries `file`, `line`, and a resolution kind. A vector hit carries a distance score and no explanation of *why*.
- **Zero dependencies, zero keys, fully offline.** No model download, no embedding API, no extra service to run. The whole tool is Python's standard library and one SQLite file.
- **No hidden index to keep in sync.** The database *is* the index: open it with `sqlite3`, diff it in CI, inspect it by hand.

Embeddings are good at fuzzy discovery ("where is rate limiting handled?") and for prose. If you want that, point your coding agent's own search at the repo; skein is the structural layer it falls back to once it knows the name. For hard facts about callers, impact, and paths, the graph is both more accurate and auditable.

## 6. How does skein handle dynamic dispatch?

Syntactically visible dispatch is resolved; anything that requires runtime values is not guessed.

**What works**

- `self.method()`, `cls.method()`, `this.method()`, and `super.method()` resolve `exact` when the target method is defined on the enclosing class; a method inherited from a base class falls back to a unique-name match (`name_match`) or stays `unresolved`.
- Imported names, module-qualified calls (`config.parse_config(...)`), lexical scope, constructors of imported classes, and explicit base-class relationships (`class Order(BaseEntity)`, `impl Priced for Checkout`) resolve `exact`.
- A method call on a value whose type is unknown resolves `name_match` when exactly one method in the graph has that name (for example `handler.create_ticket(...)` where `handler` holds a `TicketHandler`), and stays `unresolved` when the name is not unique.
- Functions used as values — decorators such as `@traced`, and callbacks passed by name — become `references` edges when the symbol resolves, so they do show up in `impact`.

**What does not work**

- `self.run(...)` inside a base class resolves to the base class's `run`, not to the overriding method in each subclass. Overrides are found through `inherits`, not through the call.
- Calls through variables (`fn()`, `handlers[name](...)`), `getattr(obj, "run")()`, `functools.partial`, Go interface method sets, Rust trait objects, C function pointers, and JavaScript callbacks passed to third-party code are recorded as `unresolved` call sites with their raw target text.
- Local variable type inference, type annotations on parameters, and generics are not modeled.

**What to do about it:** treat `impact` as a lower bound on dynamic code. For dispatch-heavy areas, run `skein find <method_name>` to list every definition with that name, `skein callers <name>` on each candidate, and read the unresolved call sites (see [`QUERY_COOKBOOK.md`](QUERY_COOKBOOK.md) Appendix B).

## 7. Does skein work in monorepos and mixed-language repositories?

Yes, with one index root per database.

- All supported languages in one tree go into one graph. Cross-language edges appear only when one language actually references another file (for example Markdown links or JSON `$ref` to a file); there is no cross-language call resolution.
- Paths are stored repository-relative and POSIX-style, so a monorepo package `services/auth/app.py` and a script `app.py` never collide in the `files` table. Qualified names keep packages apart (`pkg_a.util.format_money` vs `pkg_b.util.format_money`).
- Name collisions have a cost: a call with an unknown receiver only becomes `name_match` when the name is unique **across the whole index**. In a large monorepo with many same-named helpers, more calls stay `unresolved` instead of guessing. That is deliberate, and the `name_match` count in `skein stats` tells you how much of the graph is affected.
- Skipped automatically: `.git`, `.skein`, `.hg`, `.svn`, `node_modules`, `__pycache__`, `.venv`, `venv`. Basic `.gitignore` rules are honored. Add your own with repeatable `--exclude 'vendor'` / `--exclude '*.gen.py'` flags on `index` and `watch`.
- There is no cross-repo merge and no multi-root workspace file: two repos are two databases. If you want them together, index their common parent (and exclude what you do not want). For very large trees, `skein viz --limit` caps the embedded viewer nodes (default 1500); CLI and SQL queries are not capped.

## 8. How do skein's Windows paths work?

- **Input:** anything Windows accepts — `skein index C:\src\repo`, `skein index .\repo`, `skein --db D:\graphs\app.db stats`. `skein file handlers\admin.py` also works because file selectors are normalized (`\` becomes `/`).
- **Storage:** every path inside the database is repo-relative with forward slashes (`handlers/admin.py`), never a drive letter or backslash. A `graph.db` built on Windows opens correctly on macOS or Linux and vice versa.
- **Output:** query output uses the stored forward-slash paths (`skein` prints `handlers/admin.py:13` on every platform); `skein index` and `skein stats` print the absolute database path using the operating system's own separators.
- **Console encoding:** the CLI reconfigures stdout and stderr to UTF-8, so em dashes, arrows, and non-ASCII file or symbol names print correctly in Windows Terminal, PowerShell, and cmd.
- **Tested on:** Windows 11 with Python 3.12, 3.14, and 3.15; skein requires Python 3.10 or newer and the code is pure stdlib with no OS-specific branches.

## 9. Which MCP protocol version does skein speak, and which clients work?

`skein mcp` runs a local stdio MCP server: newline-delimited JSON-RPC 2.0 on stdin/stdout, nothing on stdout except protocol messages.

- **Protocol version:** the server advertises `2025-06-18` by default and echoes whatever `protocolVersion` the client sends in `initialize`; clients built for `2025-06-18`, `2025-03-26`, or `2024-11-05` work.
- **Capabilities:** `tools` only (`listChanged: false`). No resources, prompts, sampling, or notifications. `ping`, `shutdown`, and notifications such as `notifications/initialized` are handled.
- **Tools (7):** `skein_find`, `skein_callers`, `skein_callees`, `skein_impact`, `skein_outline`, `skein_path`, `skein_stats`. Each returns a text block for the model plus `structuredContent` with the full JSON, and sets `isError: true` with a readable message for bad input (for example an unknown symbol or a missing index).
- **Clients:** Claude Code, OpenAI Codex, OpenCode, Cursor, Gemini CLI, Windsurf, or any other MCP stdio client. Copy-paste configs for the first four are in [`MCP_SETUP.md`](MCP_SETUP.md); the rest are in [`extras/integrations/`](../extras/integrations/).
- **Which database:** the server reads `.skein/graph.db` relative to the current working directory, or the path given with the global `--db` flag before `mcp` (`skein --db /path/graph.db mcp`), or `$SKEIN_DB`. Start your agent from the repository root (or set the flag). There is no network listener and no authentication layer; it only answers the process that spawned it.

## 10. Can I query `.skein/graph.db` directly with SQLite?

Yes. It is a plain SQLite database with four tables: `nodes`, `edges`, `files`, and `meta`. Quick look:

```bash
sqlite3 -header -column .skein/graph.db \
  "SELECT kind, resolution, COUNT(*) AS n FROM edges GROUP BY kind, resolution ORDER BY kind, resolution;"
```

`nodes` holds files, modules, classes, functions, methods, structs, traits, and docs; `edges` holds `contains`, `defines`, `imports`, `calls`, `inherits`, and `references` with `file`, `line`, `resolution`, and (for unresolved edges) `target`; `files` holds per-file metadata and the cached facts used for incremental indexing; `meta` holds `schema_version` (`1`), `skein_version`, `last_indexed_at`, and stats. The full column list, indexes, and ready-made queries are in [`QUERY_COOKBOOK.md`](QUERY_COOKBOOK.md#appendix-b--sqlite-schema-quick-reference).

Two caveats: the schema is versioned and may change in a minor release before 1.0 (if it does, `skein index --force` rebuilds it and commands tell you when the version does not match), and the stable contract is the CLI/MCP output rather than raw SQL. Do not write to the database while `skein watch` or an MCP server is using it, and treat a `graph.db` from someone else as untrusted input (see [`SECURITY.md`](../SECURITY.md)).

## 11. Can I index multiple roots, or put the database somewhere else?

- **One root per database.** `skein index path/to/root` walks that directory and writes `<root>/.skein/graph.db`.
- **Different location:** pass the global `--db PATH` before the subcommand (`skein --db /tmp/app.db index .`, `skein --db /tmp/app.db stats`), or set the `SKEIN_DB` environment variable. `--db` wins over `SKEIN_DB`, which wins over the default.
- **Queries are current-directory based.** `stats`, `find`, `callers`, `impact`, `path`, `file`, `outline`, `export`, `viz`, `mcp`, and `watch` use `<cwd>/.skein/graph.db` unless `--db` is given. skein does not walk up parent directories looking for a database, so run queries from the indexed root or pass `--db`.
- **Several repositories:** keep one database per repository. There is no built-in merge command. To query two projects together, index their common parent directory (with `--exclude` for whatever you do not want) or `ATTACH` two databases in SQLite yourself; the tables have the same shape.
- **Sub-projects:** indexing a subdirectory creates a separate database scoped to that subdirectory; the paths inside it are relative to that root.

## 12. What is the license, and can I use skein commercially?

MIT (see [`LICENSE`](../LICENSE)). You can use, copy, modify, merge, publish, distribute, sublicense, and sell copies of skein, including in commercial and closed-source products, provided you keep the copyright notice and license text. The software is provided "as is", without warranty of any kind. The graphs, exports, and viewer files skein generates from your code are yours. skein makes no network calls, has no telemetry, and requires no account or API key.

---

*Something not answered here? Open an issue using the templates in `.github/ISSUE_TEMPLATE/` or read [`COMPARISON.md`](COMPARISON.md) for how skein relates to graphify, archify, LSP call hierarchy, ctags + grep, and Sourcegraph.*
