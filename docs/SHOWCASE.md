# Showcase: five real questions, answered from the graph

Every output on this page was produced by running **skein 0.1.0** on real code. Nothing is mocked up.

Two codebases are used:

- **threaddesk** — [`docs/demo/threaddesk/`](demo/threaddesk/), a small support-ticket service: 12 Python files (972 lines) covering config parsing, signed-token auth, SQLite persistence, and a handler class hierarchy. Reproduce any query with `cd docs/demo/threaddesk && skein index .`.
- **skein itself** — the `skein/` package in this repository, used for the "900-line module" question because it contains a real 1,195-line module.

> **Reading the output.** Only one cosmetic change was made to the captured text: absolute repository paths printed by `skein index` are shortened to `…/threaddesk`. Counts, line numbers, and edge resolutions are verbatim; timings vary from run to run.

## Start here: build the graph (one command)

```console
$ cd docs/demo/threaddesk
$ skein index .
Indexed …/threaddesk
  files: 14 scanned, 14 parsed, 0 skipped, 0 removed (+14 new, ~0 changed)
  graph: 105 nodes, 475 edges
  edges: contains 37, defines 54, imports 67, calls 309, inherits 6, references 2  (exact 238, name_match 12, unresolved 225)
  graph db: …/threaddesk/.skein/graph.db  [243.8 ms]
```

14 files is 12 Python modules plus `README.md` and `threaddesk.json` (docs are indexed as `doc` nodes). The graph fits in a 303 KB SQLite file. Run `skein index .` again with no edits and it skips all 14 files in a few milliseconds.

---

## Question 1 — "Who calls `parse_config`, and what breaks if I rename it?"

**Direct callers**

```console
$ skein callers parse_config
Callers of config.parse_config [function] — 2
  api.create_app  [function]  api.py:21  (exact)
  cli.load_settings  [function]  cli.py:62  (exact)
```

**Blast radius** (the default depth is 3 reverse hops)

```console
$ skein impact parse_config
Impact of config.parse_config [function] (depth 3) — 6 impacted
  d1  api.create_app  [function]  api.py:19
      via calls (exact) from config.parse_config — api.py:21
  d1  cli.load_settings  [function]  cli.py:60
      via calls (exact) from config.parse_config — cli.py:62
  d2  api.run_local  [function]  api.py:81
      via calls (exact) from api.create_app — api.py:83
  d2  cli.run_command  [function]  cli.py:99
      via calls (exact) from cli.load_settings — cli.py:101
  d2  cli.show_ticket  [function]  cli.py:112
      via calls (exact) from cli.load_settings — cli.py:114
  d3  cli.main  [function]  cli.py:138
      via calls (exact) from cli.run_command — cli.py:150
```

**What the graph says**

- Two call sites break immediately if the name changes: `api.create_app` (`api.py:21`) and `cli.load_settings` (`cli.py:62`). Both are `exact` edges — the resolver followed the `from config import parse_config` bindings, not a text match.
- Transitive dependents climb through `cli.run_command`, `cli.show_ticket`, `api.run_local`, and the CLI entry point `cli.main`.
- The `cli` module itself joins at distance 4 because its `if __name__ == "__main__"` block calls `main` (`skein impact parse_config --depth 5` reports 7 impacted).
- If you change the **signature** rather than the name, the same six functions are the ones that must be re-checked; `skein callees parse_config` shows what it calls in turn (`merge_defaults`, `load_env`, `_coerce_port`, `ConfigError`).

A rename is contained to two files if you keep the signature, and to the callers above if you do not. There are no `name_match` edges into `parse_config`, so nothing depends on it by coincidence.

---

## Question 2 — "What is the shortest path from the CLI entry point to a DB write?"

Every write in threaddesk funnels through `db.run_sql`, which executes and commits the statement. Ask the graph how the CLI reaches it:

```console
$ skein path main run_sql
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

The same question aimed at the ticket INSERT is one hop shorter:

```console
$ skein path main insert_ticket
Shortest call/import path: cli.main -> db.insert_ticket (5 hops)
  1. cli.main [function] --calls (exact)--> cli.run_command [function]
     explained by cli.py:150  (cli.py:138)
  2. cli.run_command [function] --calls (exact)--> cli.dispatch [function]
     explained by cli.py:105  (cli.py:99)
  3. cli.dispatch [function] --calls (exact)--> handlers.tickets.run_ticket_command [function]
     explained by cli.py:91  (cli.py:86)
  4. handlers.tickets.run_ticket_command [function] --calls (name_match)--> handlers.tickets.TicketHandler.create_ticket [method]
     explained by handlers/tickets.py:67  (handlers/tickets.py:61)
  5. handlers.tickets.TicketHandler.create_ticket [method] --calls (exact)--> db.insert_ticket [function]
     explained by handlers/tickets.py:33  (handlers/tickets.py:30)
```

**What the graph says**

- Both paths start with the same three `exact` hops: `main` → `run_command` → `dispatch`, then branch to the handler module that owns the command.
- Hop 4 in each path is labelled `name_match`. It is the one place the resolver had to work without a type: `handler` is a local variable holding a `TicketHandler` (or `AdminHandler`), and skein does not infer local variable types. It matches because exactly one method in the graph has that name — and here the match happens to be right. `skein path` prints the resolution on every hop precisely so you can judge this yourself.
- `insert_ticket` then calls `db.run_sql` (the `INSERT`) and `db.write_audit` (its own `INSERT`); `purge_closed` calls `db.run_sql` directly.
- If you want the audit write specifically, `skein path main write_audit` returns a 6-hop route through `AdminHandler.purge` → `db.purge_closed`.

---

## Question 3 — "Which files import `auth`?"

`auth.py` is the module-level answer; `skein file` shows its symbols, its outgoing imports, and its importers.

```console
$ skein file auth.py
auth.py  [python]  93 lines, 10 symbols
Symbols:
  module   auth  [auth]  L1-93
    class    AuthError  [auth.AuthError]  L22-23
    function _sign  [auth._sign]  L26-28
    function issue_token  [auth.issue_token]  L31-40
    function _decode_body  [auth._decode_body]  L43-53
    function verify_token  [auth.verify_token]  L56-66
    function require_role  [auth.require_role]  L69-75
    function current_user  [auth.current_user]  L78-83
    function has_role  [auth.has_role]  L86-88
    function list_roles  [auth.list_roles]  L91-93
Imports (7):
  auth.py:8  unresolved -> __future__  (external/unresolved)
  auth.py:10  unresolved -> base64  (external/unresolved)
  auth.py:11  unresolved -> hashlib  (external/unresolved)
  auth.py:12  unresolved -> hmac  (external/unresolved)
  auth.py:13  unresolved -> json  (external/unresolved)
  auth.py:14  unresolved -> time  (external/unresolved)
  auth.py:15  unresolved -> typing  (external/unresolved)
Imported by (4):
  api  api.py:12  (exact)
  cli  cli.py:18  (exact)
  handlers.admin  handlers/admin.py:7  (exact)
  middleware  middleware.py:8  (exact)
```

**What the graph says**

- Exactly four modules import `auth`: `api` (`api.py:12`), `cli` (`cli.py:18`), `handlers.admin` (`handlers/admin.py:7`), and `middleware` (`middleware.py:8`). All four edges are `exact`.
- `auth.py` itself imports only standard-library modules (`base64`, `hashlib`, `hmac`, `json`, `time`, `typing`). Those stay in the graph as `unresolved` import edges with their names recorded, so external dependencies are visible instead of silently dropped.
- To see *what* each importer pulls in, `skein callers verify_token` lists every call site of the token check (`auth.require_role`, `auth.current_user`, `cli.whoami`, `middleware.authenticate`), and `skein callers require_role` shows that only `api.py` (`api.handle_admin_request`) and `handlers/admin.py` (`AdminHandler.authorize`) enforce roles.
- Because import edges are part of `impact`, changing `auth.py` as a file (it is a module node too) pulls in those four modules: `skein impact auth --depth 2` reports 5 impacted — `api`, `cli`, `handlers.admin`, `middleware`, and `handlers` behind `handlers.admin`.

---

## Question 4 — "Give me the outline of a 900-line module"

`skein/resolver.py` in this repository is 1,195 lines and 32 symbols. Its full outline fits on one screen:

```console
$ skein outline skein/resolver.py
skein/resolver.py  [python]  1195 lines, 32 symbols
  module   resolver  [skein.resolver]  L1-1195
    function _common_dir_depth  [skein.resolver._common_dir_depth]  L32-40
    function _is_under  [skein.resolver._is_under]  L43-46
    class    GraphResolver  [skein.resolver.GraphResolver]  L49-1190
      method   __init__  [skein.resolver.GraphResolver.__init__]  L50-98
      method   add_edge  [skein.resolver.GraphResolver.add_edge]  L101-134
      method   find_module  [skein.resolver.GraphResolver.find_module]  L137-163
      method   find_symbol_in_module  [skein.resolver.GraphResolver.find_symbol_in_module]  L165-185
      method   unique_symbol  [skein.resolver.GraphResolver.unique_symbol]  L187-205
      method   find_symbol_by_qn  [skein.resolver.GraphResolver.find_symbol_by_qn]  L207-226
      method   resolve_python  [skein.resolver.GraphResolver.resolve_python]  L229-435
        function module_prefix_lookup  [skein.resolver.GraphResolver.resolve_python.module_prefix_lookup]  L299-309
        function resolve_expr  [skein.resolver.GraphResolver.resolve_python.resolve_expr]  L311-396
      method   resolve_js_spec  [skein.resolver.GraphResolver.resolve_js_spec]  L452-475
      method   js_default_symbol  [skein.resolver.GraphResolver.js_default_symbol]  L477-485
      method   resolve_js  [skein.resolver.GraphResolver.resolve_js]  L487-641
        function resolve_expr  [skein.resolver.GraphResolver.resolve_js.resolve_expr]  L532-615
      method   resolve_go  [skein.resolver.GraphResolver.resolve_go]  L644-780
        function find_go_package  [skein.resolver.GraphResolver.resolve_go.find_go_package]  L667-681
        function resolve_expr  [skein.resolver.GraphResolver.resolve_go.resolve_expr]  L736-770
      method   resolve_rust  [skein.resolver.GraphResolver.resolve_rust]  L783-1048
        function crate_info  [skein.resolver.GraphResolver.resolve_rust.crate_info]  L792-801
        function expand_path  [skein.resolver.GraphResolver.resolve_rust.expand_path]  L803-821
        function find_rust_module  [skein.resolver.GraphResolver.resolve_rust.find_rust_module]  L823-828
        function find_rust_symbol  [skein.resolver.GraphResolver.resolve_rust.find_rust_symbol]  L830-838
        function lookup_path  [skein.resolver.GraphResolver.resolve_rust.lookup_path]  L840-853
        function resolve_type_name  [skein.resolver.GraphResolver.resolve_rust.resolve_type_name]  L913-945
        function resolve_expr  [skein.resolver.GraphResolver.resolve_rust.resolve_expr]  L947-1028
      method   resolve_c  [skein.resolver.GraphResolver.resolve_c]  L1051-1111
      method   resolve_docs  [skein.resolver.GraphResolver.resolve_docs]  L1114-1139
      method   run  [skein.resolver.GraphResolver.run]  L1142-1190
    function resolve_graph  [skein.resolver.resolve_graph]  L1193-1195
```

**What the graph says**

- 1,195 lines collapse to 33 lines of outline without opening the file. One class, `GraphResolver`, carries almost everything; nested helpers (`resolve_expr`, `crate_info`, `lookup_path`) are indented under the method that defines them.
- The reading order writes itself: `run` (L1142) drives `resolve_python` (L229), `resolve_js` (L487), `resolve_go` (L644), `resolve_rust` (L783), `resolve_c` (L1051), `resolve_docs` (L1114), all sharing `add_edge` (L101) and `find_module` (L137).
- If you only need a single function's span, `skein find GraphResolver.run` ranks `skein.resolver.GraphResolver.run [method] skein/resolver.py:1142` first (the span is `L1142-1190`); `skein outline` also accepts a unique suffix (`skein outline resolver.py`) and `--json` for tooling.

**Reproduce it.** Index a scratch copy of the package, `extras/`, and `examples/` so the database does not land in your checkout:

```bash
mkdir -p /tmp/skein-self && cp -r skein extras examples /tmp/skein-self/ && cd /tmp/skein-self
skein index . && skein outline skein/resolver.py
```

On that tree (this repository's `skein/` package, `extras/`, and `examples/`: 50 files, 9,312 lines) the index run reported **330 nodes, 2,719 edges**, and **1.27 MB** (1,265,664 bytes) of SQLite in about 0.7 s. Line numbers and counts were captured with skein 0.1.0; re-run the two commands to refresh them on a later checkout.

---

## Question 5 — "What is the impact radius of a base class?"

`BaseHandler` in `handlers/base.py` is the base class for every handler. Ask for four hops:

```console
$ skein impact BaseHandler --depth 4
Impact of handlers.base.BaseHandler [class] (depth 4) — 8 impacted
  d1  handlers.admin.AdminHandler  [class]  handlers/admin.py:13
      via inherits (exact) from handlers.base.BaseHandler — handlers/admin.py:13
  d1  handlers.export.ExportHandler  [class]  handlers/export.py:14
      via inherits (exact) from handlers.base.BaseHandler — handlers/export.py:14
  d1  handlers.tickets.TicketHandler  [class]  handlers/tickets.py:13
      via inherits (exact) from handlers.base.BaseHandler — handlers/tickets.py:13
  d2  handlers.admin.run_admin_command  [function]  handlers/admin.py:55
      via calls (exact) from handlers.admin.AdminHandler — handlers/admin.py:59
  d2  handlers.export.run_export_command  [function]  handlers/export.py:49
      via calls (exact) from handlers.export.ExportHandler — handlers/export.py:53
  d2  handlers.tickets.run_ticket_command  [function]  handlers/tickets.py:61
      via calls (exact) from handlers.tickets.TicketHandler — handlers/tickets.py:65
  d3  cli.dispatch  [function]  cli.py:86
      via calls (exact) from handlers.admin.run_admin_command — cli.py:93
  d4  cli.run_command  [function]  cli.py:99
      via calls (exact) from cli.dispatch — cli.py:105
```

**What the graph says**

- **d1 — the class contract.** Three subclasses inherit from `BaseHandler`: `AdminHandler`, `ExportHandler`, `TicketHandler` (`inherits`, exact).
- **d2 — their constructors.** Each `run_*_command` function instantiates one subclass; these are the call sites that would break if `BaseHandler.__init__` changed.
- **d3–d4 — the CLI core.** All three command modules are called from `cli.dispatch` (d3), which is called from `cli.run_command` (d4). Raise the depth to 6 and `cli.main` plus the `cli` module join: **10 impacted** in total.
- **What is deliberately not in this list:** the `handle()` method that subclasses inherit is a separate node. Changing `BaseHandler.handle` is a different question — `skein impact BaseHandler.handle` currently returns 3 impacted symbols through the API layer (`api.handle_admin_request` → `api.dispatch_json` → `api.run_local`) and *not* the CLI's `run_ticket_command` path, because those functions call concrete methods (`create_ticket`, `mark_closed`) directly rather than `handle`. The graph shows you exactly which code reaches which method; it does not assume virtual dispatch it cannot see.

---

## What this showcase does not prove

- **`name_match` is a lead, not a proof.** Hop 4 of each `path` above is a name match. It is right here, but on a larger codebase with several `create` or `purge` methods, the same call would stay `unresolved` instead of guessing. Check the label before you trust an edge.
- **Virtual dispatch stops at the base class.** `self.run(...)` inside `BaseHandler.handle` resolves to `BaseHandler.run`, not to the three subclass overrides. For dispatch-heavy code, pair `impact` with `skein find` on the method name.
- **The graph goes stale like any index.** Re-run `skein index` after editing (it only reparses changed files; see `docs/FAQ.md`).
- **Non-Python precision is lower.** threaddesk is pure Python and gets the AST-backed resolver. JS/TS, Go, Rust and C/C++ are handled by regex and brace scanners; see `docs/COMPARISON.md` for an honest comparison with tree-sitter and LSP tools.

Try the same queries on the bundled four-language sample (`examples/sample-repo`): `skein index examples/sample-repo && skein path run formatLabel` finds the two-hop TypeScript route `ts/src/index.run → Greeter.greet → formatLabel`.

## Reproduce everything

```bash
# the five questions on threaddesk
cd docs/demo/threaddesk
skein index .
skein callers parse_config
skein impact parse_config
skein path main run_sql
skein file auth.py
skein impact BaseHandler --depth 4

# the base-class follow-up and the commit-level path
skein impact BaseHandler.handle
skein path main insert_ticket

# question 4, on a scratch copy of this repository
mkdir -p /tmp/skein-self && cp -r ../../../skein ../../../extras ../../../examples /tmp/skein-self/ && cd /tmp/skein-self
skein index . && skein outline skein/resolver.py
```

More copy-paste patterns live in [`QUERY_COOKBOOK.md`](QUERY_COOKBOOK.md); MCP wiring is in [`MCP_SETUP.md`](MCP_SETUP.md).
