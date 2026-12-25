# Query Cookbook — 20 copy-paste patterns

Twenty things people actually do with skein, grouped by job. Every command works against a graph built with `skein index .` in the repository root. If your database lives somewhere else, put the global `--db PATH` **before** the subcommand:

```bash
skein --db /path/to/graph.db stats
```

The examples use **threaddesk** ([`docs/demo/threaddesk/`](demo/threaddesk/), 12 Python files) because its outputs fit on one screen; every pattern works on any indexed repository. Outputs shown here were captured from skein 0.1.0.

| Job | Patterns |
|---|---|
| Onboarding | 1–5 |
| Refactor safety | 6–10 |
| Dead-code hunting | 11–14 |
| Architecture review | 15–18 |
| Agent prompting & automation | 19–20 |

---

## A. Onboarding

### 1. Build the graph and read its vital signs

**When:** first minute in a repo, or after pulling a big branch.

```bash
skein index . && skein stats
```

`index` on threaddesk (first run):

```text
Indexed …/threaddesk
  files: 14 scanned, 14 parsed, 0 skipped, 0 removed (+14 new, ~0 changed)
  graph: 105 nodes, 475 edges
  edges: contains 37, defines 54, imports 67, calls 309, inherits 6, references 2  (exact 238, name_match 12, unresolved 225)
  graph db: …/threaddesk/.skein/graph.db  [243.8 ms]
```

`stats`:

```text
skein graph stats
  db: …/threaddesk/.skein/graph.db  (303,104 bytes)
  index: schema 1 · skein 0.1.0 · last indexed 2026-12-25T04:00:49+00:00
  files: 14 (972 lines) — json 1, markdown 1, python 12
  nodes: 105 — class 9, doc 2, file 14, function 45, method 23, module 12
  edges: 475 — calls 309, contains 37, defines 54, imports 67, inherits 6, references 2
  resolution: exact 238 · name_match 12 · unresolved 225
```

**Read it like this:** the resolution line is your trust meter. `exact` edges were resolved through imports, scopes, or class relationships. `name_match` edges are best-effort. `unresolved` edges are call sites that point outside the indexed tree (stdlib, built-ins, third-party) or at ambiguous names. In a typical Python repo most calls are unresolved because most calls are `print`, `len`, `dict.get`, `str.…`.

### 2. Find a symbol when you only remember roughly what it is called

**When:** you know the concept ("parse config", "token") but not the identifier or file.

```bash
skein find "parse config"
skein find auth --limit 10
```

```text
Matches for 'parse config' (1):
   200  config.parse_config  [function]  config.py:68

Matches for 'auth' (10):
  1400  auth  [module]  auth.py:1
  1057  auth.py  [file]  auth.py:1
  1055  handlers.admin.AdminHandler.authorize  [method]  handlers/admin.py:32
  1055  auth.AuthError  [class]  auth.py:22
  1052  middleware.authenticate  [function]  middleware.py:21
   560  auth._sign  [function]  auth.py:26
   ...
```

**Read it like this:** exact and suffix matches score highest; multi-word queries are tokenised (`parse config` finds `parse_config`). The score is a ranking hint, not a similarity metric — there are no embeddings involved.

### 3. Read a file's skeleton before opening the file

**When:** a file was just handed to you in a review or a stack trace.

```bash
skein outline handlers/base.py
```

```text
handlers/base.py  [python]  47 lines, 8 symbols
  module   base  [handlers.base]  L1-47
    class    HandlerError  [handlers.base.HandlerError]  L10-11
    class    BaseHandler  [handlers.base.BaseHandler]  L14-47
      method   __init__  [handlers.base.BaseHandler.__init__]  L23-25
      method   handle  [handlers.base.BaseHandler.handle]  L27-32
      method   validate  [handlers.base.BaseHandler.validate]  L34-39
      method   run  [handlers.base.BaseHandler.run]  L41-43
      method   audit  [handlers.base.BaseHandler.audit]  L45-47
```

**Read it like this:** indentation is containment (`contains` / `defines` edges), `[brackets]` hold the fully qualified name you can paste into any other query, and `L…` is the exact line span. A unique filename suffix works too (`skein outline base.py`).

### 4. Get a one-shot briefing for a file

**When:** you need more than the outline: who imports this file and what it imports.

```bash
skein file auth.py
```

Key parts of the output (the full output is in [`SHOWCASE.md`](SHOWCASE.md#question-3--which-files-import-auth)):

```text
auth.py  [python]  93 lines, 10 symbols
Symbols:
  module   auth  [auth]  L1-93
    class    AuthError  [auth.AuthError]  L22-23
    function issue_token  [auth.issue_token]  L31-40
    ...
Imports (7):
  auth.py:10  unresolved -> base64  (external/unresolved)
  ...
Imported by (4):
  api  api.py:12  (exact)
  cli  cli.py:18  (exact)
  handlers.admin  handlers/admin.py:7  (exact)
  middleware  middleware.py:8  (exact)
```

**Read it like this:** `Imports` lists every import edge recorded in the file with its resolution; `Imported by` answers "who depends on this file" at module level.

### 5. Climb from an entry point to a side effect

**When:** you need to know how a request, command, or click actually reaches the database, the network, or the filesystem.

```bash
skein path main run_sql
```

```text
Shortest call/import path: cli.main -> db.run_sql (6 hops)
  1. cli.main [function] --calls (exact)--> cli.run_command [function]
     explained by cli.py:150  (cli.py:138)
  2. cli.run_command [function] --calls (exact)--> cli.dispatch [function]
     explained by cli.py:105  (cli.py:99)
  3. cli.dispatch [function] --calls (exact)--> handlers.admin.run_admin_command [function]
     explained by cli.py:93  (cli.py:86)
  4. handlers.admin.run_admin_command [function] --calls (name_match)--> handlers.admin.AdminHandler.purge [method]
     explained by handlers/admin.py:63  (handlers/admin.py:55)
  5. handlers.admin.AdminHandler.purge [method] --calls (exact)--> db.purge_closed [function]
     explained by handlers/admin.py:51  (handlers/admin.py:48)
  6. db.purge_closed [function] --calls (exact)--> db.run_sql [function]
     explained by db.py:72  (db.py:70)
```

**Read it like this:** `path` runs a breadth-first search over `calls` and `imports` edges, so the first route it finds is the shortest in hops. Every hop prints the edge kind, its resolution, the call-site `file:line`, and the enclosing symbol's start line. The exit code is `1` when no path exists, which makes it usable in scripts.

---

## B. Refactor safety

### 6. Pre-rename checklist

**When:** before renaming or changing the signature of a function or method.

```bash
skein callers parse_config && skein impact parse_config
```

```text
Callers of config.parse_config [function] — 2
  api.create_app  [function]  api.py:21  (exact)
  cli.load_settings  [function]  cli.py:62  (exact)
Impact of config.parse_config [function] (depth 3) — 6 impacted
  d1  api.create_app  [function]  api.py:19
      via calls (exact) from config.parse_config — api.py:21
  ...
```

**Read it like this:** `callers` is the edit list (each line is a call site to update). `impact` is the test list (anything that can be affected transitively). Start with every non-`exact` caller and verify it by hand.

### 7. Widen the blast radius to the whole reachable set

**When:** the default 3 hops stop before the entry points, or you want everything.

```bash
skein impact parse_config --depth 8
```

```text
Impact of config.parse_config [function] (depth 8) — 7 impacted
  d1  api.create_app  [function]  api.py:19
  d1  cli.load_settings  [function]  cli.py:60
  d2  api.run_local  [function]  api.py:81
  d2  cli.run_command  [function]  cli.py:99
  d2  cli.show_ticket  [function]  cli.py:112
  d3  cli.main  [function]  cli.py:138
  d4  cli  [module]  cli.py:1
  ...
```

**Read it like this:** `impact` follows `calls`, `imports`, `inherits`, and `references` backwards. Depth 20 is effectively "all". On large graphs the result grows fast; the per-item `via …` lines tell you why each node is included.

### 8. See what the function you are editing depends on

**When:** you are changing the body of a function and need to know what it calls (and what would stop being called if you delete a line).

```bash
skein callees parse_config
```

```text
Callees of config.parse_config [function] — 9
  config.ConfigError  [class]  config.py:78  (exact)
  config.ConfigError  [class]  config.py:80  (exact)
  config.ConfigError  [class]  config.py:82  (exact)
  config.ConfigError  [class]  config.py:84  (exact)
  config.merge_defaults  [function]  config.py:85  (exact)
  config.load_env  [function]  config.py:86  (exact)
  config.merge_defaults  [function]  config.py:86  (exact)
  config.merge_defaults  [function]  config.py:88  (exact)
  config._coerce_port  [function]  config.py:89  (exact)
```

**Read it like this:** one line per call site, so the same callee can appear more than once (four `raise ConfigError(...)` lines). Classes appear when they are instantiated or raised. Unresolved calls (built-ins, stdlib) are omitted here — query them with SQL pattern 17 or read `skein callers <name>` on a specific library function.

### 9. Check a base class or interface before changing its contract

**When:** you are changing `__init__`, an abstract method, or a base-class attribute.

```bash
skein impact BaseHandler --depth 4
skein impact BaseHandler.handle
```

```text
Impact of handlers.base.BaseHandler [class] (depth 4) — 8 impacted
  d1  handlers.admin.AdminHandler  [class]  handlers/admin.py:13
      via inherits (exact) from handlers.base.BaseHandler — handlers/admin.py:13
  d1  handlers.export.ExportHandler  [class]  handlers/export.py:14
  d1  handlers.tickets.TicketHandler  [class]  handlers/tickets.py:13
  d2  handlers.admin.run_admin_command  [function]  handlers/admin.py:55
  d2  handlers.export.run_export_command  [function]  handlers/export.py:49
  d2  handlers.tickets.run_ticket_command  [function]  handlers/tickets.py:61
  d3  cli.dispatch  [function]  cli.py:86
  d4  cli.run_command  [function]  cli.py:99
```

**Read it like this:** classes and methods are different nodes. `impact BaseHandler` finds subclasses and their callers; `impact BaseHandler.handle` finds callers of that specific method. Run both when in doubt.

### 10. Snapshot, refactor, and diff the graph in CI

**When:** you want a reviewable before/after of the graph, or a gate that fails when a change adds a new cycle.

```bash
skein index . && skein export --format json --out before.json
# ... make the change, then ...
skein index . && skein export --format json --out after.json
python extras/ci/graph_diff.py before.json after.json
```

Real output after removing one function (`handlers.handler_for`) from threaddesk (paths shortened):

```text
=== skein graph diff ===
base: …/before.json
head: …/after.json

Symbols: base 105 -> head 104 (-1)
  class             9 ->      9
  doc               2 ->      2
  file             14 ->     14
  function         45 ->     44  (-1)
  method           23 ->     23
  module           12 ->     12

Added symbols: none
Removed symbols (1):
  - handlers.handler_for

Edges: base 427 -> head 424 (-3); added 0, removed 3

Cycles (derived): base 2 -> head 2; new 0, resolved 0
No new cycles introduced.

OK
```

**Read it like this:** `graph_diff.py` is stdlib-only, accepts the JSON written by `skein export --format json`, prints added/removed symbols and edges by kind, and exits `1` if HEAD introduces a cycle that BASE did not have (pass `--allow-new-cycles` to report without failing). The full CI recipe is in [`extras/ci/graph-diff.md`](../extras/ci/graph-diff.md).

---

## C. Dead-code hunting

The SQL patterns below query `.skein/graph.db` directly. Run them with the `sqlite3` shell:

```bash
sqlite3 -header -column .skein/graph.db <<'SQL'
SELECT kind, name FROM nodes LIMIT 5;
SQL
```

In PowerShell, use a here-string instead: `@' … '@ | sqlite3 .skein\graph.db`. No `sqlite3` binary? Any SQLite client works (DB Browser for SQLite, DataGrip, the VS Code SQLite extension), or `python -c "import sqlite3; …"`. The schema is documented in [Appendix B](#appendix-b--sqlite-schema-quick-reference).

### 11. List dead-code candidates: symbols nothing calls, references, or subclasses

**When:** looking for functions, methods, or classes that can be deleted.

```sql
SELECT n.kind, n.qualified_name, n.file || ':' || n.line_start AS location
FROM nodes n
WHERE n.kind IN ('function', 'method', 'class', 'struct', 'trait')
  AND n.name NOT LIKE '\_%' ESCAPE '\'
  AND NOT EXISTS (
    SELECT 1 FROM edges e
    WHERE e.dst = n.id AND e.kind IN ('calls', 'references', 'inherits', 'imports')
  )
ORDER BY n.file, n.line_start;
```

On threaddesk this returns 11 candidates:

```text
function | api.run_local | api.py:81
function | auth.current_user | auth.py:78
function | auth.has_role | auth.py:86
function | handlers.handler_for | handlers/__init__.py:37
method | handlers.admin.AdminHandler.run | handlers/admin.py:18
method | handlers.export.ExportHandler.run | handlers/export.py:19
method | handlers.tickets.TicketHandler.run | handlers/tickets.py:18
function | middleware.timed | middleware.py:27
method | models.Ticket.with_status | models.py:27
class | models.AuditEvent | models.py:32
method | models.AuditEvent.describe | models.py:40
```

**Read it like this:** leading-underscore names are skipped (they are private by convention and often wired up dynamically). `contains`/`defines` edges are ignored on purpose — every method has one from its class. Candidates still need triage: `run_ticket_command` calls `handler.create_ticket(...)`, which the resolver records as a `name_match` edge, so `TicketHandler.run` looks unreferenced even though its subclass siblings are not. That is why pattern 14 exists.

### 12. Find modules nobody imports — entry points or dead files

**When:** you want the top-level scripts and any module that fell out of use.

```sql
SELECT n.qualified_name AS module, n.file
FROM nodes n
WHERE n.kind = 'module' AND n.lang = 'python'
  AND n.file NOT LIKE '%__init__.py'
  AND NOT EXISTS (
    SELECT 1 FROM edges e WHERE e.dst = n.id AND e.kind = 'imports'
  )
ORDER BY n.file;
```

On threaddesk:

```text
module | file
api | api.py
cli | cli.py
```

**Read it like this:** both results are expected entry points here. In a larger codebase, an unimported module that also has no `if __name__ == "__main__"` block is a strong delete candidate. On skein's own tree the two results are `extras.ci.graph_diff` and `skein.__main__` — both scripts by design.

### 13. Find single-caller helpers (inlining candidates and low-risk edits)

**When:** shrinking a module, or checking that a helper has exactly one consumer before changing it.

```sql
SELECT n.qualified_name AS helper, COUNT(DISTINCT e.src) AS callers,
       MAX(src.qualified_name) AS only_caller
FROM nodes n
JOIN edges e ON e.dst = n.id AND e.kind = 'calls'
JOIN nodes src ON src.id = e.src
WHERE n.kind IN ('function', 'method')
GROUP BY n.id
HAVING COUNT(DISTINCT e.src) = 1
ORDER BY n.file, n.line_start
LIMIT 15;
```

First rows on threaddesk:

```text
helper | callers | only_caller
api.create_app | 1 | api.run_local
api.close_app | 1 | api.run_local
api.handle_ticket_request | 1 | api.dispatch_json
api.handle_admin_request | 1 | api.dispatch_json
api.dispatch_json | 1 | api.run_local
auth.issue_token | 1 | handlers.admin.AdminHandler.issue
auth._decode_body | 1 | auth.verify_token
auth.list_roles | 1 | handlers.admin.AdminHandler.issue
cli.build_parser | 1 | cli.main
cli.build_payload | 1 | cli.run_command
...
```

**Read it like this:** "callers" counts distinct calling functions, not call sites. Functions called by no one are absent (they are pattern 11's job). Drop the `LIMIT` to see all 32 on threaddesk.

### 14. Confirm a candidate is really unused before deleting it

**When:** pattern 11 proposed a symbol and you want a second opinion that covers dynamically resolved calls.

```bash
skein callers current_user
skein find current_user
```

```text
Callers of auth.current_user [function] — 0
  (none)
Matches for 'current_user' (1):
  1200  auth.current_user  [function]  auth.py:78
```

Then ask the database whether any *unresolved* call site mentions the same name — a call skein could not bind but that still looks like it targets the candidate:

```sql
SELECT e.file || ':' || e.line AS call_site, e.target, e.resolution
FROM edges e
WHERE e.kind = 'calls' AND e.resolution = 'unresolved'
  AND (e.target = 'current_user' OR e.target LIKE '%.current_user');
```

An empty result (as here) is good news. Rows mean an unbound call mentions that name (`obj.current_user(...)`, a local alias, `getattr`) and needs human eyes. Whatever the result: skein cannot see callbacks passed to third-party code, string-keyed dispatch, or template references — grep for the name in string literals before you delete.

---

## D. Architecture review

### 15. Find the hubs: the most-called symbols

**When:** deciding what to read first, or where a change would ripple farthest.

```sql
SELECT dst.qualified_name AS symbol, dst.kind, COUNT(DISTINCT e.src) AS callers
FROM edges e
JOIN nodes dst ON dst.id = e.dst
WHERE e.kind = 'calls'
GROUP BY dst.id
ORDER BY callers DESC, symbol
LIMIT 12;
```

On threaddesk:

```text
symbol | kind | callers
handlers.base.HandlerError | class | 11
auth.AuthError | class | 5
db.list_tickets | function | 5
auth.verify_token | function | 4
db.fetch_ticket | function | 4
db.run_sql | function | 4
db.write_audit | function | 4
handlers.admin.AdminHandler.authorize | method | 4
db.connect | function | 3
db.recent_audit | function | 3
auth._sign | function | 2
auth.require_role | function | 2
```

**Read it like this:** only `calls` edges count here, so classes show up as hubs when they are raised or instantiated constantly (exception types are the usual winners). On skein's own tree the top three are `make_edge` (11 callers), `make_node` (11), and `QueryError` (8).

### 16. Draw the module dependency table (fan-out and fan-in)

**When:** you want the import architecture without opening a diagram tool.

```sql
SELECT src.qualified_name AS module,
       COUNT(DISTINCT dst.id) AS imports_out,
       (SELECT COUNT(DISTINCT e2.src) FROM edges e2
        WHERE e2.kind = 'imports' AND e2.dst = src.id) AS imported_by
FROM nodes src
LEFT JOIN edges e ON e.src = src.id AND e.kind = 'imports'
LEFT JOIN nodes dst ON dst.id = e.dst
WHERE src.kind = 'module'
GROUP BY src.id
ORDER BY imported_by DESC, imports_out DESC, module
LIMIT 15;
```

On threaddesk:

```text
module | imports_out | imported_by
db | 0 | 6
handlers.base | 1 | 5
auth | 0 | 4
handlers.admin | 3 | 2
handlers.tickets | 3 | 2
handlers.export | 2 | 2
config | 0 | 2
handlers | 4 | 1
middleware | 1 | 1
models | 0 | 1
cli | 7 | 0
api | 5 | 0
```

**Read it like this:** `imported_by` is fan-in (who depends on this module), `imports_out` is fan-out (how many distinct modules/symbols it pulls in). `db` has fan-in 6 and fan-out 0: a leaf everything leans on. `cli` and `api` have fan-in 0: entry points. High fan-in plus high fan-out is the classic "god module" signature.

### 17. Audit resolution quality: every `name_match` call edge

**When:** before trusting `impact` or `path` on an unfamiliar codebase, or after indexing a new language.

```sql
SELECT src.qualified_name AS caller, dst.qualified_name AS callee,
       e.file || ':' || e.line AS call_site
FROM edges e
JOIN nodes src ON src.id = e.src
JOIN nodes dst ON dst.id = e.dst
WHERE e.kind = 'calls' AND e.resolution = 'name_match'
ORDER BY e.file, e.line;
```

On threaddesk there are 12 rows, all in the CLI/API glue layer:

```text
caller | callee | call_site
api.handle_admin_request | handlers.base.BaseHandler.handle | api.py:61
handlers.admin.run_admin_command | handlers.admin.AdminHandler.issue | handlers/admin.py:61
handlers.admin.run_admin_command | handlers.admin.AdminHandler.purge | handlers/admin.py:63
handlers.admin.run_admin_command | handlers.admin.AdminHandler.authorize | handlers/admin.py:65
handlers.export.run_export_command | handlers.export.ExportHandler.export_tickets | handlers/export.py:55
handlers.export.run_export_command | handlers.export.ExportHandler.export_audit | handlers/export.py:57
handlers.tickets.TicketHandler.create_ticket | models.Ticket.to_row | handlers/tickets.py:33
handlers.tickets.TicketHandler.create_ticket | models.Ticket.summary | handlers/tickets.py:34
handlers.tickets.run_ticket_command | handlers.tickets.TicketHandler.create_ticket | handlers/tickets.py:67
handlers.tickets.run_ticket_command | handlers.tickets.TicketHandler.mark_closed | handlers/tickets.py:69
handlers.tickets.run_ticket_command | handlers.tickets.TicketHandler.show_ticket | handlers/tickets.py:71
handlers.tickets.run_ticket_command | handlers.tickets.TicketHandler.list_tickets | handlers/tickets.py:73
```

**Read it like this:** `name_match` means "the receiver's type was unknown, and exactly one symbol in the whole graph has this name". That is often right (an instance of the only class with a `purge` method) and sometimes wrong. On skein's own tree the query exposes real false positives: `text.find(...)` calls in `skein/ignore.py` and `skein/parsers/common.py` bind to `Graph.find` because it is the only method named `find`. Nothing is hidden: the edge says `name_match`.

### 18. Visualize the graph and export it for docs

**When:** you want the shape at a glance, or a diagram for a README/PR.

```bash
skein viz --out graph.html
skein export --format mermaid --limit 25 --out graph.mmd
skein export --format dot --out graph.dot
```

```text
Wrote …/graph.html (136.9 KB) — 105/105 nodes, 250/475 resolved edges
  Open the file in any browser; no server or network is needed.
```

**Read it like this:** `graph.html` is one self-contained file (no CDN, no network) with a force-directed canvas layout; `--limit N` caps embedded nodes (default 1500). `skein export` writes `json`, `mermaid`, or `dot` to stdout, or to `--out FILE`; `--limit 25` keeps Mermaid readable for docs. The Mermaid output labels best-effort edges explicitly (`-->|calls (name_match)|`).

---

## E. Agent prompting & automation

### 19. Feed answers to scripts and agents as JSON

**When:** an agent or CI script needs structured data instead of prose.

```bash
skein impact parse_config --depth 5 --json
skein callers parse_config --json | python -c "import json, sys; d = json.load(sys.stdin); print(d['count'], [c['node']['qualified_name'] for c in d['callers']])"
```

Every query command accepts `--json` (`index`, `stats`, `find`, `callers`, `callees`, `outline`, `impact`, `path`, `file`, `export`, `viz`, `watch`). The JSON mirrors the text output exactly: `symbol`, `count`, and a list of `{node, edge}` objects where every edge carries `file`, `line`, and `resolution`. For agents that speak MCP, run `skein mcp` instead of shelling out — it exposes `skein_find`, `skein_callers`, `skein_callees`, `skein_impact`, `skein_outline`, `skein_path`, and `skein_stats` over stdio (see [`MCP_SETUP.md`](MCP_SETUP.md)).

### 20. Keep the graph fresh without thinking about it

**When:** you are editing for a while, or you want a pre-commit / CI refresh.

```bash
skein watch . --interval 2
skein watch . --once
skein index . --force
```

```text
[07:20:20] 14 files · no changes · 105 nodes · 475 edges (exact 238, name_match 12, unresolved 225) · 6.6 ms
```

**Read it like this:** `skein index` is already incremental — it hashes every supported file, reparses only changed ones, and reuses the resolver output untouched when nothing changed. `watch` polls on an interval and prints one line per cycle (`--once` runs a single cycle and exits, which is what you want in a git hook or CI step; `--json` emits one JSON object per line). Use `--force` only after upgrading skein or changing parser settings, or when you want to rule out a stale cache.

---

## Appendix A — Selector rules

The commands `callers`, `callees`, `impact`, `path`, and `find` accept more than one spelling of a symbol:

| You type | Resolves to | Example |
|---|---|---|
| Node id | that exact node | `n_33da0d609a5ca954` |
| Qualified name | that exact node | `config.parse_config`, `handlers.base.BaseHandler.handle`, `ts/src/index.run` |
| Unique short name | the only symbol with that name | `parse_config`, `BaseHandler` |
| Unique suffix | the only symbol ending in `.name` or `::name` | `GraphResolver.run` |
| Case-insensitive name | the only match ignoring case | `basehandler` → `handlers.base.BaseHandler` |

If a name matches several symbols, skein refuses to guess and lists the candidates:

```text
$ skein path main write_graph
error: Symbol 'main' is ambiguous (4 matches): examples.sample_repo.py.app.main [function], examples::sample-repo::rust::main [function], extras.ci.graph_diff.main [function], skein.cli.main [function]. Use a qualified name or node id.
```

Re-run with the qualified name (`skein path skein.cli.main skein.storage.write_graph`). For `outline` and `file`, the selector is a path: repo-relative path, unique suffix (`resolver.py`), or unique filename. Errors go to stderr and exit with code `2`; `path` exits `1` when no route exists.

## Appendix B — SQLite schema quick reference

Open `.skein/graph.db` with any SQLite client. Schema version is stored in `meta` (`schema_version = 1`). Do not write to the database while a `skein watch` or MCP server is running; open it read-only if your client supports it (`file:.skein/graph.db?mode=ro`).

```sql
-- meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)
--   schema_version, skein_version, last_indexed_at, stats_json, file_count, files_by_lang_json

-- files(path TEXT PRIMARY KEY, hash TEXT, lang TEXT, size INTEGER, mtime REAL,
--       line_count INTEGER, node_count INTEGER, edge_count INTEGER,
--       indexed_at TEXT, error TEXT, facts TEXT)          -- facts = cached JSON for incremental runs

-- nodes(id TEXT PRIMARY KEY, kind TEXT, name TEXT, qualified_name TEXT,
--       file TEXT, line_start INTEGER, line_end INTEGER, lang TEXT)
--   kind: file | module | class | function | method | struct | trait | doc

-- edges(src TEXT, dst TEXT, kind TEXT, file TEXT, line INTEGER,
--       resolution TEXT, target TEXT)
--   kind: contains | defines | imports | calls | inherits | references
--   resolution: exact | name_match | unresolved
--   dst is NULL only for unresolved edges; target then holds the raw callee/import text
```

Indexes exist on `nodes(name)`, `nodes(qualified_name)`, `nodes(file)`, `nodes(kind)`, `nodes(lang, name)`, `files(lang)`, and on `edges(src)`, `edges(dst)`, `edges(kind)`, `edges(file)`, `edges(src, dst, kind)`, `edges(resolution)` — so the queries above stay fast on large graphs.

Handy one-liners:

```sql
-- Every distinct call target the resolver could not bind, with site counts
SELECT target, COUNT(*) AS sites FROM edges
WHERE kind = 'calls' AND resolution = 'unresolved'
GROUP BY target ORDER BY sites DESC LIMIT 20;

-- All edges of one kind for one file
SELECT src, dst, line, resolution FROM edges
WHERE file = 'config.py' AND kind = 'imports' ORDER BY line;

-- Snapshot counts by resolution and edge kind
SELECT kind, resolution, COUNT(*) FROM edges GROUP BY kind, resolution ORDER BY kind, resolution;
```

Remember that node ids are deterministic hashes of `(file, kind, qualified_name)` prefixed with `n_`, so the same symbol in the same file keeps its id across re-indexes and across machines.
