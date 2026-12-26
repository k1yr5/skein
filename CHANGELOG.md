# Changelog

All notable changes to skein are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- **C/C++ digit separators no longer hide the rest of the file.** A single quote
  was always read as the start of a character literal, so C++14 digit separators
  such as `1'000'000` paired with the next apostrophe anywhere in the file and
  blanked the code in between: closing braces, later functions and their calls
  disappeared from the graph. Single quotes now open a character literal only for
  real literals (`'a'`, `'\n'`, `'\x41'`); everything else, including stray
  apostrophes outside literals, is an ordinary character.
- **Markdown doc titles no longer come from fenced code.** The first `# ...` line
  inside a fenced code block, such as a shell snippet starting with
  `# install deps`, was used as the document title instead of the real heading
  after the fence. Fenced blocks using backticks or tildes are skipped now, and
  closing hashes only strip when a space precedes them, so `## C#` keeps its
  final hash while `# Title ###` becomes `Title`.
- **`this.method()` and `super.method()` calls in JS/TS.** The call scanner
  skipped any call whose receiver started with a reserved word, so calls in
  class methods that went through `this.` or `super.` never became `calls`
  edges even though the resolver already maps them to the enclosing class.
  Direct calls like `this.prepare()` and `super.start()` are now recorded
  (resolving through the method's class), while bare keyword calls (`super()`)
  and field chains (`this.cache.get(...)`) are still skipped.
- **Single-line C++ templates and trailing return types.** A definition written on
  one line as `template <typename T> T max(T a, T b) { ... }` was skipped because
  the line started with `template`, and `auto add(int a, int b) -> int { ... }` was
  not matched because the pattern expected the body brace right after the parameter
  list. Both forms are now indexed, and calls in their bodies attach to the function.
- **Rust functions returning array types.** A signature like `fn blank() -> [u8; 4] {`
  or `-> Result<(), [u8; 4]>` was treated as a body-less declaration because the
  scanner stopped at the `;` inside the brackets, so the function and every call in
  its body were missing from the graph (impl methods got a header-only node).
  Semicolons inside `[...]` no longer end the signature.
- **`.gitignore` character classes now follow git's wildmatch.** `[^a]` was
  read as a literal `^` instead of a negated class, POSIX sets such as
  `[[:digit:]]` and `[[:xdigit:]]` were not expanded, and a reversed range
  like `[z-a]` raised `re.error` while walking the repo. Bracket expressions
  are now translated the way `wildmatch.c` reads them: a leading `!` or `^`
  negates, `[:name:]` expands to its ASCII set, a reversed range keeps only
  its start character, and an unknown class name makes the pattern match
  nothing.
- **C/C++ functions behind attributes or `extern "C"`.** A definition whose
  declaration line started with a C++ attribute (`[[nodiscard]] int f() { ... }`),
  a GNU `__attribute__((...))` or an MSVC `__declspec(...)` was skipped because
  the function pattern only accepted a plain return type, so the function and
  every call in its body were missing from the index. Definitions inside
  `extern "C" { ... }` blocks were skipped as nested for the same reason.
  Attribute syntax is now blanked out before matching (offsets and line numbers
  are preserved) and top-level `extern "C"` blocks are scanned; methods inside
  classes or structs declared in such a block stay unindexed as before.
- **Related links in the README.** `../binlens-mcp` and `../fleetdeck` were
  resolved by GitHub against `/k1yr5/skein/blob/<name>` and returned 404. Both
  now use the absolute repository URLs.
- **`.gitignore` negation under wildcard directory rules.** The repo walker
  now skips a directory only when the directory itself is ignored, so a file
  re-included by a later negation (`build/*` followed by `!build/keep.py`) is
  indexed instead of being pruned along with its siblings.
- **Piping output into a reader that closes early.** `BrokenPipeError` is an
  `OSError`, so the CLI's generic `OSError` handler caught it before the
  dedicated `BrokenPipeError` branch: `skein export | head` printed
  `error: BrokenPipeError: [Errno 32] Broken pipe` and exited 2. It now exits
  0 without printing anything.
- **Generic Go types.** `type Set[T comparable] struct { ... }` and
  `type Cache[K comparable, V any] interface { ... }` were not indexed because
  the Go type patterns required `struct`/`interface` directly after the name.
  Methods on a generic receiver such as `func (s *Set[T]) Add(...)` now attach
  to the struct instead of floating as an unmatched receiver.
- **Escaped and bracketed `.gitignore` globs.** Backslash-quoted characters
  (`\*`, `\[abc\]`, `foo\#bar`, a trailing escaped space) were matched as raw
  characters instead of quoted ones, and a class such as `[!]a]` raised
  `re.error` while walking the repo. Globs now follow git's wildmatch rules
  for escapes and character classes, an unterminated `[` matches nothing, and
  `**` only crosses directories as a whole path segment (`a/**b` no longer
  matches `a/x/b`).

## [0.1.0] - 2026-12-25

First public release: "Stop grepping. Start asking who calls this."

### Added

- **Code graph indexer.** `skein index` parses a repository with pure-Python,
  stdlib-only parsers into a deterministic SQLite graph at `.skein/graph.db`:
  files, symbols, calls, imports, and inheritance, with `file:line` evidence and
  how each edge was resolved. Supported languages: Python, JavaScript and
  TypeScript, Go, Rust, and C/C++; Markdown, JSON, and YAML files are indexed
  as document nodes. No vector store, no embeddings, no daemon.
- **CLI.** `skein index` builds or refreshes the graph; `stats` summarizes it;
  `find` locates symbols; `outline` lists what a file or symbol defines; `file`
  shows a file's symbols, outgoing imports, and incoming importers; `callers`
  and `callees` show incoming and outgoing calls; `impact` returns the
  transitive blast radius of a change; `path` shows how one symbol reaches
  another; `export` dumps the graph as JSON, Mermaid, or Graphviz DOT; `viz`
  renders a graph viewer; `mcp` starts the MCP server; `watch` polls the
  repository and re-indexes when files change.
- **MCP server.** `skein mcp` speaks the Model Context Protocol over stdio so
  coding agents can query the graph directly (find, outline, callers, callees,
  impact, path, stats) without grepping or shelling out. Local-only: no network
  listener, no authentication layer, no cloud calls.
- **Viewer.** `skein viz` renders an interactive HTML view of the graph for
  exploring files, symbols, and edges in a browser.
- **Agent integrations** in `extras/integrations/`: paste-ready instruction
  snippets, MCP configuration, and example prompts for Claude Code, OpenAI
  Codex, OpenCode, Cursor, Gemini CLI, and Windsurf.
- **VS Code tasks** in `extras/vscode/`: run `skein index`, `skein impact`, and
  `skein find` from the editor with a prompted symbol.
- **CI graph diff** in `extras/ci/`: a recipe and stdlib-only `graph_diff.py`
  that index base and head in separate checkouts, export JSON snapshots, diff
  symbol counts and edges, and fail the job when a change introduces a new
  cycle.
- **Community files:** bug report, feature request, and language request issue
  forms; a pull request template; this changelog; the Contributor Covenant 2.1
  Code of Conduct; and a security policy covering untrusted-repository
  indexing.

### Security

- Documented the threat model and reporting process in
  [`SECURITY.md`](SECURITY.md): no execution of indexed repository code, path
  handling for hostile file names, ReDoS and oversized-file guidance, local-only
  MCP server, XSS-safe rendering of symbol names in the viewer, and handling of
  shared SQLite databases and snapshots.
