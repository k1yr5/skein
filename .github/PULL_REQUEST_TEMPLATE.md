# Pull request

## Summary

<!-- What does this change, and why? One or two sentences a reviewer can hold in their head. -->

## Related issue

<!-- "Closes #123" or "Refs #123". If there is no issue, say why this can land without one. -->

## Type

- [ ] Bug fix (graph accuracy, CLI, MCP, viewer)
- [ ] New feature or query
- [ ] Parser or language support
- [ ] Docs, extras, or community files
- [ ] Tests or CI only
- [ ] Refactor with no behavior change

## What changed

<!-- Bullet the important parts. Mention user-visible behavior changes and any output format changes explicitly. -->

-

## How it was tested

<!-- Commands you ran and what you saw. Paste relevant output or describe fixtures. -->

```text
skein index
python -m unittest discover -s tests
```

- [ ] New or updated tests cover the change (or this is docs-only)
- [ ] Verified on a real repository larger than the test fixtures, if this touches parsing or graph queries

## Checklist

- [ ] The change stays inside skein's scope: deterministic, local-first, stdlib-only Python, no vector store, no network calls at query time
- [ ] No new runtime dependencies (or they were agreed in an issue first)
- [ ] `CHANGELOG.md` has an entry under `Unreleased` for user-visible changes
- [ ] Docs and `extras/` snippets still match the CLI and MCP tools
- [ ] No `.skein/graph.db`, secrets, private source, or machine-specific absolute paths are committed
- [ ] I ran the relevant checks locally; no tests were disabled or skipped without an explanation below

## Breaking changes or migration notes

<!-- Renamed commands, changed JSON fields, MCP tool signature changes. Write "None" if not applicable. -->

None

## Security

<!-- Does this change how untrusted repositories are indexed, what the viewer renders, what the MCP server exposes, or how the database is handled? If yes, describe the impact. Security issues go through SECURITY.md, not a public PR. -->

None
