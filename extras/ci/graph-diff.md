# Graph diff in CI

Gate pull requests on the shape of the code graph, not just tests: how many
symbols were added or removed, which call edges appeared, and whether the PR
introduced a new dependency cycle. Everything here is stdlib-only and runs
offline against two JSON snapshots of `.skein/graph.db`.

The diff tool lives beside this recipe: [`graph_diff.py`](graph_diff.py)
(Python 3.9+).

## 1. What a snapshot looks like

`graph_diff.py` accepts any JSON document that exposes symbols as a list, plus
optional edges and cycles:

```json
{
  "symbols": [
    {"name": "parse_file", "kind": "function"},
    {"name": "build_graph", "kind": "function"}
  ],
  "edges": [
    ["build_graph", "parse_file"]
  ],
  "cycles": []
}
```

Flexible field names are detected automatically so you can feed it a raw skein
export without reshaping it:

| Concept | Accepted top-level fields | Item shapes |
|---|---|---|
| Symbols | `symbols`, `nodes`, `definitions` (or a bare JSON list) | `{"name"|"qualname"|"qualified_name", "kind"|"type", "id"}` or a plain string; a mapping keyed by id also works |
| Edges | `edges`, `calls`, `links` | `{"source"|"from"|"caller", "target"|"to"|"callee"}` or `["src", "dst"]`; an adjacency mapping `{"caller": ["callee", ...]}` also works |
| Cycles | `cycles` | list of node names, or `{"nodes": [...]}`, or a path with a repeated closing node such as `["a", "b", "a"]` |

**Where the JSON comes from:** use the JSON export your skein build provides
(an export command or flag, an MCP tool result, or a small serializer over your
own `.skein/graph.db`). Run `skein --help` for the exact command in your
version. If your export nests the graph under a wrapper key, unwrap it first
(for example `jq '.graph' raw.json > graph.json`) or pass the inner object
through a three-line Python step.

> **Edge data matters.** The cycle gate only works when the snapshots carry
> call edges (or an explicit, accurate `cycles` list). Many JSON exports are
> summary-shaped and contain symbols only; see
> [When the export has no edges](#when-the-export-has-no-edges).

## 2. Index both refs in separate checkouts

Never diff a database against itself. Index the base commit and the PR head in
two directories, each with its own `.skein/graph.db`:

```bash
# BASE_SHA is the merge-base (or the target branch tip); HEAD is the PR checkout.
git fetch --no-tags origin "$BASE_REF"
BASE_SHA="$(git merge-base "origin/$BASE_REF" HEAD)"
git worktree add --detach "$RUNNER_TEMP/skein-base" "$BASE_SHA"

(cd "$RUNNER_TEMP/skein-base" && skein index)
skein index   # in the PR checkout ($GITHUB_WORKSPACE in Actions)
```

Both commands must exit non-zero on failure (`set -euo pipefail` in scripts,
the default in GitHub Actions `run:` steps).

## 3. Export a JSON snapshot from each checkout

Export from each directory after indexing. The example below assumes your
build exposes a JSON export; swap in the real command from `skein --help` (or
the matching MCP tool) and keep the shape from step 1:

```bash
(cd "$RUNNER_TEMP/skein-base" && skein export --format json) > base-graph.json
skein export --format json > head-graph.json
```

If your export already emits `symbols` and `edges` (or `nodes` and `calls`),
nothing else is needed. If it emits a summary only, the next step still diffs
symbol counts and names and tells you the cycle gate was skipped.

## 4. Run the diff

```bash
python extras/ci/graph_diff.py base-graph.json head-graph.json \
  --report graph-diff-report.json
```

Console output shows totals, per-kind deltas, added and removed symbols, edge
deltas, and cycles. `--report` writes the full machine-readable summary for
artifacts or PR comments; `--max-list N` caps console lists (default 40, the
report is never truncated).

| Exit code | Meaning |
|---|---|
| `0` | No new cycles, cycle gate disabled (`--allow-new-cycles`), or snapshots not comparable |
| `1` | At least one cycle exists in the head snapshot that is not in the base snapshot |
| `2` | Bad arguments, unreadable file, invalid JSON, or missing symbol list |

## 5. Fail on new cycles

Cycles are compared in this order:

1. **Explicit cycles.** If both snapshots have a top-level `cycles` list, that
   list is authoritative. Keep it accurate; an empty list means "no cycles".
2. **Derived from edges.** Otherwise, if both snapshots have edges,
   `graph_diff.py` computes strongly connected components (Kosaraju, iterative
   so large graphs do not hit recursion limits). A component with two or more
   nodes counts as one cycle, as does a self-loop `a -> a`. This is a
   whole-component view, not every elementary cycle, which keeps it linear and
   stable across trivial reorderings.
3. **Not comparable.** If either snapshot lacks both cycle sources, the gate is
   skipped with a notice and the step exits `0`.

A cycle counts as *new* when its node set is present in the head and absent
from the base. Anything already cyclic on the base branch is accepted, so the
gate ratchets: existing debt does not block PRs, new debt does.

### Shadow mode first

Roll the gate out in report-only mode, then make it blocking once the base
branch is clean enough:

```bash
python extras/ci/graph_diff.py base-graph.json head-graph.json \
  --allow-new-cycles --report graph-diff-report.json
```

`--allow-new-cycles` still lists new cycles and sets `"failed": true` in the
report, but exits `0`.

## 6. GitHub Actions example

```yaml
name: graph-diff

on:
  pull_request:

permissions:
  contents: read

jobs:
  graph-diff:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0

      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Install skein
        run: python -m pip install -e .

      - name: Index base and head
        run: |
          set -euo pipefail
          git fetch --no-tags origin "${{ github.base_ref }}"
          BASE_SHA="$(git merge-base "origin/${{ github.base_ref }}" HEAD)"
          git worktree add --detach "$RUNNER_TEMP/skein-base" "$BASE_SHA"
          (cd "$RUNNER_TEMP/skein-base" && skein index)
          skein index

      - name: Export snapshots
        run: |
          set -euo pipefail
          (cd "$RUNNER_TEMP/skein-base" && skein export --format json) > base-graph.json
          skein export --format json > head-graph.json

      - name: Diff graphs and gate on new cycles
        run: |
          python extras/ci/graph_diff.py base-graph.json head-graph.json \
            --report graph-diff-report.json

      - name: Upload graph diff report
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: graph-diff-report
          path: graph-diff-report.json
          if-no-files-found: ignore
```

Two things to adjust for your repository:

- **Install step:** replace `python -m pip install -e .` with however your CI
  installs skein (a different package path, `pipx`, or a pinned release).
- **Export step:** replace `skein export --format json` with the actual JSON
  export command in your skein version, and export from the matching
  directory. If you maintain a thin serializer yourself, keep it in the
  workflow or in `extras/ci/` and call it identically for both checkouts.

Paths to base and head artifacts differ from a local run only in location; the
diff step is the same.

## When the export has no edges

If the JSON export from your skein build contains symbols and counts only,
`graph_diff.py` still works as a **generic JSON symbol diff**:

- totals and per-kind counts (`function`, `class`, `method`, ...),
- added and removed symbol names,
- exit code `0`, with `Cycles: not comparable (snapshots expose no edges or
  cycles); cycle gate skipped`.

That is useful on its own: it catches accidental API removals and noisy symbol
growth. It cannot detect new cycles, and you should not try to infer edges from
text search or grep, which is exactly the guesswork skein exists to remove.

To turn the cycle gate on later, include call edges in the snapshot under
`edges` (or `calls`), for example `{"edges": [["caller", "callee"]]}`, or
export the `cycles` list directly. Once both base and head snapshots carry
edges, the same command starts gating with no workflow changes. If your
snapshots are bare lists of symbol names, the tool still diffs added and
removed entries.

## Keep in mind

- Index in a clean checkout of each ref; uncommitted or generated files in the
  PR workspace show up as graph noise.
- Symbol keys are matched by `id` when present, otherwise by qualified name.
  Compare like-for-like exports (same options, same ignore rules) or expect
  churn in the added/removed lists.
- Generated, vendored, and minified files dominate symbol counts. Exclude them
  from indexing consistently on both refs.
- The cycle gate is a regression check, not proof of a deadlock: a cycle in
  the call graph can be legitimate (mutual recursion, event handlers). Use an
  allowlist or `--allow-new-cycles` for repos where cycles are expected.
