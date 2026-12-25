# skein — Pitch Kit

Copy for README headers, launch posts, social cards, and directory listings. Everything here is plain English, no hype adjectives that need asterisks.

## Taglines

1. **Stop grepping. Start asking who calls this.**
2. Any codebase, unknotted into a queryable graph.
3. Your call graph fits in one SQLite file.
4. No vectors. No server. No guesswork. Just the graph.
5. Who calls this? skein knows.
6. Give your coding agent a map, not a grep loop.
7. Rename with receipts.
8. From `skein index .` to "what breaks?" in one query.
9. Every symbol, every caller, every file:line.
10. Local-first code intelligence that speaks MCP.

## Blurbs (each ≤ 280 characters)

### A. General / repository description

> skein turns any codebase into a deterministic graph of files, symbols, calls, imports and inheritance in `.skein/graph.db`. Ask who calls a function, what breaks if you rename it, or how the CLI reaches the DB. Pure Python stdlib, CLI, MCP server, viewer. No vector store.

### B. Agent and MCP angle

> Stop feeding your coding agent grep output. skein indexes any codebase into a local SQLite graph, then answers callers, callees, impact and path with file:line evidence over MCP or the CLI. Deterministic, stdlib-only Python, no embeddings, no cloud, no daemon.

### C. Refactor safety angle

> Before you rename a function, ask skein who calls it. One command indexes Python, JS/TS, Go, Rust, C and C++ into a local graph; callers, impact and path show what breaks, with file:line and how each edge was resolved. Pure stdlib, works offline, refresh with `skein index`.

## Usage notes

- **Primary tagline:** #1 is the default everywhere — README first screen, `assets/banner.svg`, `assets/social-preview.svg`, and the demo voiceover.
- **Short-form bio (≤ 100 chars):** "Any codebase → SQLite graph → callers, impact, path. CLI + MCP. Python stdlib, no vectors."
- **Show HN title pair:** "Show HN: skein – Stop grepping, ask who calls this (local code graph, MCP)" with the general blurb as the body opener.
- **Character counts:** verify blurbs programmatically before pasting into a registry that enforces a hard 280-character limit.
