# skein — launch kit

Everything below is ready to copy, paste, and lightly adapt. Replace `{{REPO_URL}}` with the published repository URL. Numbers come from the bundled `examples/sample-repo` (17 files, 74 nodes, 128 edges, 107 exact / 5 name_match / 16 unresolved) and from the repository's own test suite. Don't add growth claims you can't link to.

---

## 5 title hooks

Use one per channel; don't cross-post the same title everywhere in the same hour.

1. **Stop grepping. Start asking who calls this.** *(primary hook — README, X, Show HN opener)*
2. **Show HN: skein – a local code graph in one SQLite file for your coding agent (no embeddings)**
3. **Who calls this? A deterministic call graph for Python, TypeScript, Go, Rust, and C/C++ over MCP**
4. **Your call graph fits in one SQLite file. Here's the schema, the CLI, and the MCP server.**
5. **I stopped feeding my agent grep output and gave it a graph instead**

Short alt hooks for X/replies:

- "Rename with receipts."
- "No vectors. No server. No guesswork. Just the graph."
- "From `skein index .` to 'what breaks?' in one query."

---

## Show HN

**Title:** `Show HN: skein – Stop grepping, ask who calls this (local code graph, MCP)`

**URL:** `{{REPO_URL}}`

**Body / first comment:**

> Hi HN — I built **skein**, a small Python tool that parses a repository into a deterministic graph of files, symbols, calls, imports, inheritance and docs, stores it in one SQLite file (`.skein/graph.db`), and answers structural questions through a CLI, an MCP stdio server, and a single-file HTML viewer.
>
> The question I kept wanting my coding agent to answer before editing was simple: *who calls this, and what breaks if I change it?* Grep gives you noise. LSP gives you live navigation in one editor but isn't a persistent queryable artifact. Graph knowledge-base tools are great for maps and reports, but many are broad and often need a model in the loop. I wanted a narrow, boring, offline tool: `skein callers normalize_sku`, `skein impact ...`, `skein path main db.run_sql`.
>
> How it works:
> - **Indexer** walks the repo honoring `.gitignore` basics and `--exclude`. Unchanged files are skipped by SHA-256 content hash. Cached per-file parse facts are reused, then all edges are re-resolved globally so removing a callee can flip an untouched caller's edge to `unresolved`.
> - **Parsers** are stdlib only: Python uses `ast`; JS/TS, Go, Rust and C/C++ use lexical masking plus regex/brace scanners; Markdown/JSON/YAML become doc nodes.
> - **No embeddings and no LLM.** Every edge has `file:line` and a resolution: `exact` (import/scope-qualified), `name_match` (unique candidate or unknown receiver), or `unresolved` (external/ambiguous — kept with `dst: null` and a `target` label, never hidden and never presented as fact).
> - **Interfaces:** `skein find/callers/callees/outline/impact/path/file/export/stats`, `skein mcp` (seven tools over JSON-RPC 2.0 stdio), and `skein viz` (one HTML file, canvas force layout, search, kind filters, click-to-inspect with edges and file:line; no CDN).
> - **Pure Python 3.10+, zero runtime dependencies, MIT.**
>
> Try it:
> ```bash
> pip install -e .
> cd examples/sample-repo
> skein index && skein callers py.util.normalize_sku
> skein path py.app.main py.util.normalize_sku
> ```
>
> What it is not: the JS/Go/Rust/C scanners are not compilers, local variable types aren't inferred, and `name_match` is a clue rather than a guarantee. It's one repo per index and there are no fancy semantic communities or narrated reports. I wrote an honest comparison with graphify, archify, LSP, ctags and Sourcegraph in `docs/COMPARISON.md`; happy to hear where it's wrong.
>
> Things I'd love feedback on: (1) is the `exact` / `name_match` / `unresolved` split the right contract for agent tools? (2) what breaks first when you point it at your repo? (3) which language parser should get the next round of precision?

---

## X / Twitter thread

9 posts. Attach the `assets/social-preview.svg` or a screenshot of the viewer on post 1 and post 7.

**1/**
Stop grepping. Start asking who calls this.

skein turns any codebase into a deterministic graph in one SQLite file, then answers callers / callees / impact / path with file:line evidence — from the CLI or over MCP.

No embeddings. No LLM. Pure Python stdlib.

{{REPO_URL}}

**2/**
The question every coding agent hits mid-task:

"I'm about to change this function. Who calls it? What breaks?"

Grep gives noise. LSP is per-editor. A graph gives an answer:

$ skein callers py.util.normalize_sku
→ py.core.validate_order  py/core.py:13  (exact)

**3/**
$ skein impact py.util.normalize_sku

d1 validate_order
d2 price_order
d3 app.main + reporting.build_report

Every impacted node comes with the exact edge that pulled it in: file, line, resolution. `--depth N` controls the blast radius.

**4/**
$ skein path py.app.main py.util.normalize_sku
→ 3 hops, each with file:line and why the resolver believed it.

exact = import/scope-qualified
name_match = unknown receiver, unique name (labeled!)
unresolved = kept with dst:null + target, never faked

**5/**
Incremental by content hash:

- unchanged files: cached parse facts reused
- changed files: reparsed
- deleted files: purged
- edges: re-resolved globally, so untouched callers flip to unresolved when a callee disappears

`watch --interval 3` polls cheaply.

**6/**
Your agent can query the same graph over MCP:

skein mcp → 7 tools (find, callers, callees, impact, outline, path, stats) over stdio JSON-RPC.

Concise text + structured JSON. Works in Claude Code, Codex, OpenCode, Cursor.

Config blocks: {{REPO_URL}}#mcp-server-give-your-agent-the-graph

**7/**
`skein viz` writes one self-contained HTML file.

Canvas force layout (Barnes–Hut), search, kind filters, click a node → highlight neighbors + inspector with every in/out edge and file:line.

No CDN. No server. No network. Open it from disk.

**8/**
No vector store, by design:

- reproducible: same tree → same graph
- auditable: open .skein/graph.db with any SQLite client
- tiny: sample graph is ~160 KB for 74 nodes / 128 edges
- honest limits: regex/brace scanners for non-Python languages, no type inference

Honest comparison: {{REPO_URL}}/blob/main/docs/COMPARISON.md

**9/**
skein 0.1.0 is MIT, zero runtime deps, Python 3.10+.

If it saves you a grep: star the repo, try it on your repo, and tell me what edge it got wrong → {{REPO_URL}}

**Stop grepping. Start asking who calls this.**

---

## Reddit — r/LocalLLaMA

**Title:** `I built a local, zero-dependency code graph MCP server so my agent stops grepping (no embeddings, one SQLite file)`

**Body:**

> I've been using local coding agents more and more, and the thing that keeps wasting context is structural search: the agent greps for a function name, reads five files, and still isn't sure who calls what. I wanted a local tool that answers those questions deterministically, without a vector DB or an API call in the loop.
>
> **skein** indexes a repo into `.skein/graph.db` (SQLite: nodes, edges, files, meta) and exposes seven MCP tools over stdio:
>
> - `skein_find` — fuzzy symbol/file/doc search
> - `skein_callers` / `skein_callees` — direct call edges with `file:line` + resolution
> - `skein_impact` — reverse-reachable blast radius (calls, imports, inherits, references), depth-limited, with the explaining edge per node
> - `skein_outline` — symbols + line ranges for a file
> - `skein_path` — shortest directed call/import path, hop-by-hop
> - `skein_stats` — graph shape and edge-resolution breakdown
>
> Each tool returns a short text summary plus a JSON object in `structuredContent` (and `isError: true` with a readable message on failures, without killing the server).
>
> A few deliberate choices for local/offline use:
>
> - **No embeddings, no LLM in the core.** Every edge says `exact`, `name_match`, or `unresolved`. Unresolved calls/imports are kept with `dst: null` and a `target` label, so the agent can see what the index doesn't know. `name_match` is labeled because unique-name matches can be wrong.
> - **Pure Python 3.10+ stdlib, zero runtime deps.** No tree-sitter wheels, no Node, no server daemon. Python uses `ast`; JS/TS, Go, Rust, and C/C++ use comment/string-aware regex/brace scanners. Markdown/JSON/YAML are doc nodes.
> - **Incremental by SHA-256.** Unchanged files reuse cached parse facts; changed files reparse; removed files purge; all edges re-resolve globally.
> - **Graphic without a server:** `skein viz` writes a single self-contained HTML file with a canvas force layout, search, kind filters, and a click-to-inspect side panel listing edges with `file:line` and resolution badges (`exact` / `name_match` / `unresolved`). No CDN/network.
>
> MCP configs for Claude Code, Codex, OpenCode and Cursor are in the README. Example for OpenCode:
>
> ```json
> {
>   "mcp": {
>     "skein": {
>       "type": "local",
>       "command": ["skein", "mcp"],
>       "enabled": true
>     }
>   }
> }
> ```
>
> Honest limitations: it's not a compiler, doesn't infer local variable types, and for dynamic calls may give `name_match` (unique candidate) or `unresolved` (ambiguous). It's one repo per index. Rust enums map to `struct` nodes and Go/TS interfaces map to `trait`. If you need 40 languages or PDFs, graphify is the better fit; if you want an auditable call graph your agent can query offline, this is aimed at you.
>
> Repo (MIT): {{REPO_URL}}
>
> I'd especially like feedback on the MCP tool schemas — is "concise text + structuredContent" the shape your local agent harnesses consume best, or do you prefer JSON-only text? And if you point it at a repo, I'd love the worst false-positive/false-negative edge you find.

---

## Reddit — r/ClaudeAI

**Title:** `I gave Claude Code a local call graph over MCP instead of more grep — here's the setup and what it returns`

**Body:**

> I've been refining how I ask Claude Code to do refactors safely. The pattern that stuck: before touching a function, ask *who calls it* and *what breaks*; before moving code, ask *how the entry point reaches it*. Doing that with grep burns context and misses aliases. So I built **skein**, a small local MCP server that answers those from a deterministic SQLite graph.
>
> **Claude Code setup**
>
> ```bash
> cd /path/to/your/repo
> skein index                 # writes .skein/graph.db
> claude mcp add skein -- skein mcp
> ```
>
> Or commit `.mcp.json`:
>
> ```json
> {
>   "mcpServers": {
>     "skein": {
>       "command": "skein",
>       "args": ["mcp"]
>     }
>   }
> }
> ```
>
> **Tools Claude gets:** `skein_find`, `skein_callers`, `skein_callees`, `skein_impact`, `skein_outline`, `skein_path`, `skein_stats`. Each returns a concise text result plus structured JSON.
>
> **Why it works well in practice**
>
> - The answers carry evidence: `py.core.validate_order [function] py/core.py:13 (exact)`. Claude can cite file:line and check the source only where needed.
> - `impact` gives a depth-limited blast radius and shows which edge pulled each node in, so the model can say "this also touches `app.main` and `build_report`" *before* editing.
> - Resolution is labeled: `exact` when an import/scope pins it, `name_match` when the receiver type is unknown but the method name is unique, `unresolved` for external/ambiguous calls. Ambiguous short names error with candidate list instead of guessing.
> - `skein_path` explains every hop; nice for "how does the CLI reach the DB write?" onboarding questions.
> - Local and boring: Python stdlib only, no network, no telemetry, no embeddings/LLM calls, one SQLite file. Re-run `skein index` after switching branches; the MCP server reopens the DB per call so you don't need to restart it.
> - There's also a self-contained HTML viewer (`skein viz`) with search, kind filters, and click-to-inspect when I want to see the graph myself.
>
> **Example prompt that has worked for me** (also in `extras/integrations/claude-code.md`, along with a `CLAUDE.md` snippet):
>
> > "Before editing `price_order`, call `skein_callers` and `skein_impact` on it. List every affected function with file:line, then propose the smallest signature-compatible change."
>
> **Caveats:** Python is parsed with `ast`; TS/JS, Go, Rust and C/C++ are scanner-based. It won't infer local variable types; dynamic calls are labeled `name_match` or `unresolved`. Rust enums appear as `struct`, Go/TS interfaces as `trait`. Don't treat unresolved edges as "no callers" — the viewer/MCP output shows unresolved targets where recorded. It's one repo per index.
>
> Repo (MIT, zero runtime deps): {{REPO_URL}}
>
> If you try it with Claude Code, I'd love to know which MCP tool gets used most and whether the text+structuredContent output shape works cleanly for you. Other clients' configs (Codex, OpenCode, Cursor, Gemini CLI, Windsurf) are in `extras/integrations/`.

---

## Reddit — r/programming

**Title:** `skein: a deterministic code graph in one SQLite file (pure Python, no vectors) — and where regex scanners honestly fall short`

**Body:**

> I built **skein**, an MIT, stdlib-only Python tool that indexes a repository into `.skein/graph.db` and answers callers/callees/impact/path queries from the CLI or an MCP server. It's aimed at refactor safety and coding agents, not at replacing compilers or enterprise code search.
>
> **Design**
>
> - **Four tables:** `nodes`, `edges`, `files`, `meta`, plus indexes on names, files, kinds and edge endpoints. `files` caches each file's parse *facts* keyed by SHA-256.
> - **Incremental:** unchanged files are hashed and skipped, changed files reparsed, removed files purged. Edges are then re-resolved globally from cached facts, so deleting a callee in `b.py` flips callers in untouched `a.py` from `exact` to `unresolved`.
> - **Stable ids:** `n_` + first 16 hex of `SHA-1(path + "\0" + kind + "\0" + qualified_name)`. Deterministic ordering and deduped edges make repeated runs diffable.
> - **Edges explained:** `exact` (import binding, lexical scope, module/package qualification, explicit `self`/base), `name_match` (unknown receiver but unique candidate in the relevant language/package/crate, or globally unique bare name), `unresolved` (external, builtin, ambiguous — kept with `dst: null` and a `target` string). No fake external nodes.
> - **Parsers:** Python uses `ast` (classes with bases, methods, decorators as `references`, imports incl. relative/aliases/star, call sites). JS/TS, Go, Rust, C/C++ use comment/string-aware lexical masks plus regex/brace scanners. Markdown/JSON/YAML become doc nodes with local link/`$ref` references.
> - **Outputs:** text and `--json` for every query; JSON/Mermaid/DOT export; a single-file HTML canvas viewer (Barnes–Hut layout, search, kind filters, inspector with edges and file:line); an MCP stdio server exposing seven tools.
> - **`skein path`** is a directed BFS over `calls` + `imports`; **`skein impact`** is a reverse BFS over `calls` + `imports` + `inherits` + `references`, with the explaining edge per reached node.
>
> **Sample output** on the included polyglot fixture (Python, TypeScript, Go, Rust, docs):
>
> ```text
> $ skein path py.app.main py.util.normalize_sku
> Shortest call/import path: py.app.main -> py.util.normalize_sku (3 hops)
>   1. py.app.main [function] --calls (exact)--> py.core.price_order [function]
>      explained by py/app.py:9  (py/app.py:7)
>   2. py.core.price_order [function] --calls (exact)--> py.core.validate_order [function]
>      explained by py/core.py:23  (py/core.py:21)
>   3. py.core.validate_order [function] --calls (exact)--> py.util.normalize_sku [function]
>      explained by py/core.py:13  (py/core.py:11)
> ```
>
> **Where it honestly loses**
>
> - Non-Python languages are scanned, not compiled. No type inference, limited generics/macros/templates, partial C++ class handling, no JSX component tree. Dynamic dispatch becomes `name_match` if the name is unique and `unresolved` if ambiguous — `name_match` can be wrong and is labeled so you can judge it.
> - Rust enums use node kind `struct`; Go/TS interfaces use `trait`. Eight fixed kinds, no per-language schema zoo.
> - No cross-repo index, no semantic clustering, no natural-language summaries. graphify/archify/Sourcegraph/LSP each beat it at their job; I wrote `docs/COMPARISON.md` instead of pretending otherwise.
>
> **Why no embeddings?** Reproducibility and auditability: same tree in, same graph out; any SQLite client can read it; zero model drift; tiny footprint. The trade-off is fuzzy intent search — this answers structural questions, not "where is retry logic handled?".
>
> Repo: {{REPO_URL}} (MIT, Python 3.10+, zero runtime deps; the stdlib `unittest` suite covers parsers, incremental reindexing, all queries, exports, viewer generation, and real MCP pipe round-trips).
>
> I'd appreciate critique from people who've built call graphs at scale: is the resolution taxonomy right? Where would you draw the line between a scanner and pulling in tree-sitter? What's the worst false `name_match` case you'd expect in Go or Rust?

---

## Launch checklist

- [ ] CI is green on `main` (Ubuntu/Windows/macOS × Python 3.10/3.12/3.13 + wheel install job).
- [ ] `python -m unittest discover -s tests -v` passes locally.
- [ ] `README.md`: replace or verify CI badge/repo links, `assets/banner.svg` renders, `{{REPO_URL}}` replaced in launch posts only.
- [ ] `python -m skein index examples/sample-repo --force && python -m skein viz` sanity check; do not commit `.skein/` or `graph.html`.
- [ ] `git status` has no generated files; tag `v0.1.0`.
- [ ] Post Show HN first, then X thread; stagger Reddit posts across a day or two and stay to answer comments.
- [ ] Pin an issue asking for "worst edge this got wrong" with a minimal repro template (`.github/ISSUE_TEMPLATE/bug_report.yml` exists).
- [ ] Never claim a star count, benchmark, or integration you can't link to.
