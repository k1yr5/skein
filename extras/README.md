# skein extras

Copy-paste add-ons for the tools around skein: agent instruction snippets, MCP
configs, VS Code tasks, and a CI recipe for diffing the graph between branches.
Nothing here is required to use skein; everything is plain text you can paste
into your own repository.

## What is here

| Path | What it gives you |
|---|---|
| [`integrations/claude-code.md`](integrations/claude-code.md) | 20-line `CLAUDE.md` snippet, `.mcp.json` / `claude mcp add` config, 3 agent prompts |
| [`integrations/codex.md`](integrations/codex.md) | 20-line `AGENTS.md` snippet, `~/.codex/config.toml` config, 3 agent prompts |
| [`integrations/opencode.md`](integrations/opencode.md) | 20-line `AGENTS.md` snippet, `opencode.json` MCP config, 3 agent prompts |
| [`integrations/cursor.md`](integrations/cursor.md) | 25-line `.cursor/rules/skein.mdc` rule, `.cursor/mcp.json` config, 3 agent prompts |
| [`integrations/gemini-cli.md`](integrations/gemini-cli.md) | 19-line `GEMINI.md` snippet, `~/.gemini/settings.json` MCP config, 3 agent prompts |
| [`integrations/windsurf.md`](integrations/windsurf.md) | 23-line `.windsurf/rules/skein.md` rule, `mcp_config.json`, 3 agent prompts |
| [`vscode/tasks.json`](vscode/tasks.json) + [`vscode/README.md`](vscode/README.md) | VS Code tasks for `skein index`, `skein impact <symbol>`, and `skein find <query>` |
| [`ci/graph-diff.md`](ci/graph-diff.md) + [`ci/graph_diff.py`](ci/graph_diff.py) | Index base and head in CI, export JSON, diff symbol counts, fail on new cycles |

## Before you start

1. Install skein and make sure `skein` is on `PATH` (or note the interpreter
   that can run `python -m skein`).
2. From your repository root, build the graph once:

   ```bash
   skein index
   ```

   This writes `.skein/graph.db`. Re-run it after pulling, switching branches,
   or adding files. Do not commit `.skein/` unless your team explicitly wants
   to share a database (see [`SECURITY.md`](../SECURITY.md) first).
3. Try a query to confirm the graph has content:

   ```bash
   skein stats
   skein find <name>
   ```

The snippets all teach the same three habits, in the words each agent expects:

- **Before editing a function or method:** `callers` + `impact`.
- **Onboarding or exploring:** `stats` + `outline`.
- **Before a refactor, rename, or move:** `path` (and `callees` for the hops).

## Commands used across the extras

```bash
skein index                 # parse the repo into .skein/graph.db
skein stats                 # graph size and language/kind breakdown
skein find <query>          # locate symbols by name
skein outline <file-or-symbol>  # symbols defined in a file or under a symbol
skein callers <symbol>      # direct callers of a symbol
skein callees <symbol>      # what a symbol calls
skein impact <symbol>       # transitive blast radius of changing a symbol
skein path <from> <to>      # how one symbol reaches another
skein mcp                   # start the MCP stdio server
```

Extras use these positional forms. If your installed version names a flag or
argument differently, run `skein <command> --help`; the flags there are
authoritative. In the VS Code tasks and agent snippets, replace a command once
and every caller follows.

## Picking an integration

- **Claude Code** reads `CLAUDE.md`; add the MCP server with `claude mcp add`.
- **Codex** reads `AGENTS.md`; add the server in `~/.codex/config.toml`.
- **OpenCode** reads `AGENTS.md` and `opencode.json`; MCP is configured under
  the `mcp` key.
- **Cursor** applies `.cursor/rules/*.mdc`; MCP lives in `.cursor/mcp.json`.
- **Gemini CLI** reads `GEMINI.md`; MCP lives in `~/.gemini/settings.json`.
- **Windsurf** applies `.windsurf/rules/*.md`; MCP lives in
  `~/.codeium/windsurf/mcp_config.json`.
- **No agent, just an editor:** use the VS Code tasks.
- **CI gate:** use the graph diff recipe and `graph_diff.py`.

Using more than one agent on the same repo is fine: keep the short snippet in
`AGENTS.md`, and let tools that do not read `AGENTS.md` (Claude Code, Gemini
CLI, Windsurf) point at or duplicate the same text.

## Keeping snippets honest

These snippets are suggestions for your agent, not a sandbox. An agent can
still ignore them or run other commands, so review tool permissions in each
client and keep the blast-radius habit in code review too. MCP configs in these
guides start the local stdio server `skein mcp`; see
[`SECURITY.md`](../SECURITY.md) for the trust model when indexing untrusted
repositories.

## Contributing an extra

New extras are welcome when they are small, self-contained, and tested against
a real repository:

- one topic per file, with copy-pasteable blocks and no placeholders,
- commands that work with the current CLI (or a one-line note on flags),
- no new runtime dependencies; stdlib Python is preferred for scripts,
- no secrets, credentials, or machine-specific absolute paths.

Open a pull request using the repository template and mention which agent or
tool version you tested with.
