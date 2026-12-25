# skein vs. everything else that claims to understand your codebase

An honest comparison. skein is small on purpose, and in several rows below it loses outright. Those rows are marked and explained rather than hidden.

Competitor facts are from their public repositories and docs as of **December 2026**:

- **graphify** — [Graphify-Labs/graphify](https://github.com/Graphify-Labs/graphify), Apache-2.0, ~164k stars. Code/PDF/image/video → knowledge graph, tree-sitter parsers, optional LLM pass for prose and media, agent skill + CLI + MCP, plus a hosted team product.
- **archify** — [tt-a1i/archify](https://github.com/tt-a1i/archify), Apache-2.0, ~106k stars. Agent skill that turns ideas or repositories into validated interactive diagrams, with a built-in Architecture Diagnosis mode (module coupling, import cycles, complexity hotspots).
- **LSP / IDE call hierarchy** — the "Call Hierarchy" / "Find All References" features in VS Code, JetBrains, Neovim, etc., powered by language servers (Pyright, gopls, rust-analyzer, clangd, tsserver, jdtls).
- **tree-sitter / ctags + grep** — the universal building blocks: `ctags`, `grep`/`rg`, `tree-sitter query`, or a few hundred lines of glue.
- **Sourcegraph** — enterprise code search and code intelligence platform (SCIP-based precise navigation, cross-repo search, batch changes), self-hosted or cloud.

## The matrix

Legend: ✅ first-class · 🟡 partial / with caveats · ❌ not offered · — not applicable.

| | **skein** | graphify | archify | LSP / IDE | ctags + grep | Sourcegraph |
|---|---|---|---|---|---|---|
| **Primary output** | SQLite graph of files, symbols, edges | Knowledge graph (`graph.json`, `graph.html`, report) | Interactive diagrams (HTML) + diagnosis findings | Live editor navigation | Tag index + text hits | Search index + code intel |
| **Unit of the graph** | File, class, function, method, struct, trait, call site | Concept / symbol / document, clustered into communities | Component / module / file dependencies | Symbols and references | Definitions (ctags) | Symbols, references, repos |
| **Call graph (caller → callee)** | ✅ `calls` edges with file:line | ✅ functions, classes, imports, calls | ❌ module/file import graph only; its docs say it has no separate call graph | ✅ outgoing/incoming call hierarchy | ❌ | 🟡 precise with SCIP indexers, otherwise search-based |
| **Persistent, scriptable store** | ✅ `.skein/graph.db`, plain SQLite | ✅ JSON files on disk | 🟡 JSON IR + result files per run | ❌ ephemeral editor session | 🟡 `tags` file only | ✅ server-side indexes |
| **SQL access** | ✅ any SQLite client | ❌ JSON | ❌ | ❌ | ❌ | 🟡 GraphQL API, not SQL |
| **Built-in MCP server** | ✅ stdio, `skein mcp` | ✅ stdio or HTTP | ❌ agent skill instead | ❌ (varies by client) | ❌ | ❌ MCP is not the product; separate tooling needed |
| **CLI queries without an LLM** | ✅ `find`, `callers`, `callees`, `outline`, `impact`, `path`, `file`, `export`, `stats` | ✅ `query`, `path`, `explain`, `extract`, `update` | 🟡 via Node CLI, mostly generation/validation | ❌ | ✅ grep/rg | 🟡 `src` CLI, API |
| **Edge provenance** | `exact`, `name_match`, `unresolved` (+ raw `target` name) | `EXTRACTED`, `INFERRED`, `AMBIGUOUS` | Evidence links on diagram nodes | Compiler-grade where server is good | none | Precise vs. search-based |
| **Languages / inputs** | Python (full AST), JS/TS, Go, Rust, C, C++ (brace/regex scanners), 7 code languages | ~40 languages via tree-sitter; SQL, Terraform, Liquid; docs, PDFs, images, audio, video | 8 adapters (JS/TS, Python, Java, Kotlin, Go, Rust, C, C++), one per run; also diagrams from pure descriptions | Depends on installed servers; often excellent per-language | Any text file | Many via SCIP indexers + search |
| **Non-code content (docs, PDFs, media)** | ❌ Markdown/JSON/YAML files are indexed as file nodes only | ✅ optional LLM extraction | 🟡 diagram-from-description mode | ❌ | 🟡 text search only | 🟡 repo search across any file |
| **Semantic clustering / reports** | ❌ no community detection or narrative report | ✅ Leiden/Louvain communities, god nodes, suggested questions | ✅ diagnosis findings: cycles, coupling, hotspots, layer rules | ❌ | ❌ | 🟡 search insights, not clustering |
| **Visualization** | Single-file HTML viewer, canvas force layout, filters, click-to-inspect | `graph.html` interactive graph | ✅ Best-in-class: 10+ diagram types, stories, 3D, video | Editor-native UI | ❌ | Web UI |
| **Incremental refresh** | Content-hash incremental parse: unchanged files are skipped, changed ones reparsed; resolver + SQLite rewrite run only when something changed | ✅ manifest + AST cache; `update`, `watch`, hooks | Re-run analysis | Live, in-memory | Instant, per query | ✅ continuous indexing |
| **Install footprint** | 1 pip install, **zero third-party deps**, Python 3.10+ | `uv tool install graphifyy`, tree-sitter wheels, optional extras/LLM keys; needs uv or pipx | Node.js + `npx skills`; skill package | One language server per language; editor | ctags/grep + glue | Server/cloud account, indexers |
| **Works fully offline** | ✅ | ✅ for code; semantic pass needs a model | ✅ for rendering/analysis | ✅ | ✅ | 🟡 self-hosted needs infrastructure |
| **Cross-repo / monorepo** | One index root at a time; monorepo folders work; no cross-repo merge | ✅ multi-repo merged graph; hosted cross-repo | 🟡 one repo per run | Per workspace | Trivial to grep many roots | ✅ its home turf |
| **Team / hosted offering** | None. Local file. | ✅ hosted Memory, Wiki, PR review, connectors | Sharing via HTML artifacts | IDE vendor features | None | ✅ enterprise platform |
| **License** | MIT | Apache-2.0 | Apache-2.0 | Various (servers) | Various | Commercial |

## Where skein honestly loses

- **Language breadth and parse fidelity.** Python is parsed with the standard library `ast` module, so its graph is precise. JS/TS, Go, Rust, C and C++ go through regex and brace scanners. They catch declarations, imports and call-shaped expressions well, but they are not compilers. graphify's tree-sitter grammars (and LSP servers, on their best languages) will beat skein on those languages, especially generics, macros and decorators.
- **Non-code inputs.** If your knowledge lives in PDFs, design docs, screenshots or call recordings, graphify ingests it; skein does not.
- **Architecture storytelling.** archify produces diagrams and diagnosis views a human wants to present; skein's viewer is functional, not keynote-ready, and it has no community detection or report generation.
- **Editor integration.** LSP gives you live, type-aware navigation while you type. skein is a batch index that can go stale until you run `skein index` again. It does not resolve overloads or inferred types.
- **Cross-repo scale and org-wide search.** Sourcegraph searches thousands of repos across an org. skein indexes one directory tree into one local file.

## Where skein wins

- **Zero dependencies, zero ceremony.** Pure Python standard library. No tree-sitter wheels, no Node runtime, no server, no API key, no `uv`. `pip install` and `skein index .` work on Windows, macOS and Linux the same way.
- **One file you can open with `sqlite3`.** `.skein/graph.db` is a normal SQLite database with documented tables. Any language, notebook, CI job or agent runtime that can open SQLite can query the graph without skein installed.
- **Call-level questions, not just dependency bubbles.** "Who calls `parse_config`?" and "what breaks if I rename it?" are answered with caller lists, transitive impact radius and hop-by-hop shortest paths, each edge carrying file, line and resolution kind.
- **Agent-native by default.** The MCP server ships inside the same binary/module as the CLI and exposes the same queries. No separate server package, no config file explosion.
- **Deterministic and auditable.** Same tree in, same graph out. Every edge says whether it was resolved exactly, matched by name, or left unresolved with the raw target text. No embeddings, no fuzzy similarity scores, no silent guesses.
- **Tiny and fast.** Indexing is a linear pass over source files; typical repos finish in about a second (see `docs/SHOWCASE.md` for measured numbers on real trees).

## Pick the right tool

| If you need… | Use |
|---|---|
| A local, zero-dependency call graph your coding agent can query over MCP, plus raw SQL access | **skein** |
| The broadest language coverage and ingestion of docs, PDFs and media into one graph | **graphify** |
| A presentation-ready architecture diagram or a diagnosis report (cycles, coupling, hotspots) | **archify** |
| Rename/refactor driven from your editor with compiler-accurate symbol resolution | **LSP / IDE** |
| A five-second lookup in a repo with no setup | **ripgrep / ctags** |
| Org-wide search and precise navigation across hundreds of repositories | **Sourcegraph** |

They compose more often than they compete: use skein for the call-level questions your agent asks mid-task, graphify or archify when you want a map to show people, and your language server while you actually type.

## Correctness notes

- Feature descriptions of graphify, archify, Sourcegraph and LSP are summaries of public documentation at the date above; these projects ship often, so verify current details before quoting this page.
- skein's language coverage, table names and CLI output are documented from this repository at version 0.1.0. See `docs/FAQ.md` for what "best-effort" means in practice and `docs/QUERY_COOKBOOK.md` for copy-paste checks on your own repo.
