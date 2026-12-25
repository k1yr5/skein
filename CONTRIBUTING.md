# Contributing to skein

Thanks for helping unknot codebases. skein is intentionally small: Python 3.10+, **stdlib only** at runtime, deterministic output, and every graph edge explained.

## Quick start

```bash
git clone <your-fork-or-this-repo>
cd skein
python -m unittest discover -s tests -v     # whole suite, no pip install required
pip install -e .                            # optional: gives you the `skein` command
skein index examples/sample-repo
cd examples/sample-repo && skein callers py.util.normalize_sku
```

No runtime dependencies will be accepted. `ast`, `sqlite3`, `json`, `re`, `http.server`-free viewer output, and the rest of the standard library are all skein needs.

## Project map

| Path | Responsibility |
|---|---|
| `skein/model.py` | Node/edge shapes, kind lists, colors, stable id hash (`sha1(path + kind + qualname)[:16]`), deterministic sort keys |
| `skein/parsers/` | One module per language family: `python.py` (stdlib `ast`), `js.py` (lexical mask + regex/brace scanner), `go.py`, `rust.py`, `c.py`, `docs.py` (Markdown/JSON/YAML), `common.py` |
| `skein/resolver.py` | Cross-file resolution: import bindings, lexical scopes, package scopes, unknown-receiver fallback, and unresolved edges |
| `skein/storage.py` | SQLite schema (`nodes`, `edges`, `files`, `meta`), indexes, atomic whole-graph replacement, cached facts |
| `skein/ignore.py` | Repository walk, `.gitignore` basics, `--exclude` globs |
| `skein/indexer.py` | Content-hash incremental index (skip unchanged, reparse changed, purge removed, re-resolve globally) |
| `skein/queries.py` | `find`, `callers`, `callees`, `outline`, `impact` (reverse BFS), `path` (forward BFS), `file`, text renderers |
| `skein/export.py` | JSON, Mermaid, Graphviz DOT exports and node limiting |
| `skein/mcp.py` | Newline-delimited JSON-RPC 2.0 MCP server over stdio |
| `skein/viz.py` | Self-contained single-file HTML viewer (canvas, Barnes-Hut force layout, search, kind filters, inspector) |
| `skein/cli.py`, `watch.py` | Argument parsing and polling watcher |
| `tests/` | `unittest` suite covering parsers, incremental indexing, queries, exports, viewer, and MCP pipes |
| `examples/sample-repo/` | Polyglot fixture (Python, TypeScript, Go, Rust, Markdown, JSON, YAML) with real cross-file calls |
| `docs/`, `extras/`, `assets/` | Showcase, comparison, agent integrations, CI graph diff, brand assets |
| `launch/LAUNCH.md` | Launch copy (Show HN, X thread, Reddit posts, title hooks) |

## The rules that keep the graph honest

1. **Every edge has provenance.** `file` + `line` say where it came from and `resolution` says how sure we are:
   - `exact` — import binding, lexical scope, module/package qualification, explicit `self`/base relationship.
   - `name_match` — receiver type unknown but a method name is unique in the relevant language/package/crate, or a bare name is globally unique.
   - `unresolved` — external, builtin, or ambiguous. The edge is still stored with `"dst": null` and a `"target"` label. Never drop it and never invent a fake node.
2. **Determinism is a feature.** Same tree in, same graph out. Do not iterate over sets/dicts without sorting; ids are stable hashes of `(path, kind, qualified_name)`; edges are deduplicated then sorted.
3. **No fake symbols.** `kind` is one of `file`, `module`, `class`, `function`, `method`, `struct`, `trait`, `doc`. Rust enums and Go interfaces are mapped to `struct` and `trait` respectively; document any similar mapping in the parser and tests.
4. **Incremental means cached facts, global resolution.** Unchanged files are not re-read or re-parsed; their cached facts are reused, but all edges are re-resolved whenever anything changes, so deleting a callee turns callers' call edges into `unresolved` edges.
5. **Zero network in the viewer.** No CDN, fonts, fetch, telemetry, or external images. Everything is inline in one HTML file. Escape embedded JSON (`<`, `>`, `&`, U+2028/2029) and escape all dynamic strings before putting them in `innerHTML`.

## Adding or improving a language parser

1. Add an extension to `LANG_BY_EXT` in `skein/model.py` (or use an existing language id).
2. Implement `parse_<lang>(path, text) -> fact` in `skein/parsers/`. Start from `base_fact(path, lang, line_count)`. At minimum return:
   - `nodes`: file node (from `base_fact`) + module/symbol nodes built with `make_node`
   - `local_edges`: `contains` / `defines` edges built with `make_edge`
   - `imports`, `calls`, `inherits`, `refs`: raw records described by existing parsers
   - `error`: a string instead of raising on malformed source
3. Add resolution rules in `skein/resolver.py` (`resolve_<lang>`) and wire it into `GraphResolver.run`.
4. Add parser tests in `tests/test_parsers.py` with realistic positive and negative cases (strings/comments must not create calls; prototypes must not become calls; unresolved external calls should stay unresolved).
5. Add a small file to `examples/sample-repo/` if the feature deserves a place in the showcase, then update README counts/output.

Regex and brace scanners are preferred over adding dependencies. If a scanner masks comments and strings, preserve **character offsets and newlines** so line numbers stay correct (see `_mask_js` and `mask_c_like`).

## Tests and checks

Run everything with the standard library:

```bash
python -m unittest discover -s tests -v
```

Useful focused runs:

```bash
python -m unittest tests.test_parsers -v
python -m unittest tests.test_indexer -v
python -m unittest tests.test_queries -v
python -m unittest tests.test_export -v
python -m unittest tests.test_viewer -v
python -m unittest tests.test_mcp -v
```

Tests use temporary directories, copies of `examples/sample-repo`, and real subprocess pipes for MCP. Do not commit `.skein/` or `graph.html` generated during manual testing (both are gitignored).

Before opening a PR:

- [ ] Tests pass on your platform.
- [ ] `python -m skein index examples/sample-repo --force` works and `skein viz` runs.
- [ ] New behavior has tests; changed fixture output is reflected in README/docs.
- [ ] No runtime dependencies added; no network calls added.
- [ ] Public output remains deterministic (run twice, diff).

## Style

- Python 3.10+ syntax, type hints where they help, `from __future__ import annotations`.
- Keep modules focused; prefer small pure helpers over classes with hidden state.
- Comments explain *why* (especially resolution precedence and scanner masking), not *what*.
- CLI text output is plain and scannable; JSON output is stable and complete. Errors go to stderr with exit code `2`; `path` with no route exits `1` after printing a clear "No call/import path" result.

## Commit and PR conventions

- Small, focused commits. A good subject says what changed: `parser(js): handle template interpolation calls` or `queries: explain via edge in impact output`.
- PR description: what problem, how the graph changes, which tests cover it, and any new unresolved-edge behavior.
- By contributing you agree your work is released under the MIT License (see `LICENSE`). Be decent; see `CODE_OF_CONDUCT.md`. Security reports follow `SECURITY.md`.
