# 45-Second Demo Script

**Title:** skein — Stop grepping. Start asking who calls this.
**Length:** 45 seconds (hard cut; every VO line fits with room to breathe).
**Format:** 1920×1080 or 2560×1440, 30 or 60 fps, 16:9 landscape.
**Demo repo:** `docs/demo/threaddesk` copied to a short path so the prompt and `Indexed …` line look clean.

Everything on screen is real output from skein 0.1.0 — no mockups, no fake terminals. The commands and outputs below match [`SHOWCASE.md`](SHOWCASE.md).

---

## Prep checklist (do this before you hit record)

1. **Stage the demo repo** so no build artifacts or absolute temp paths appear:

   ```bash
   mkdir -p ~/code && cp -r docs/demo/threaddesk ~/code/threaddesk && cd ~/code/threaddesk
   rm -rf .skein graph.html
   ```

2. **Warm the caches, then reset:** run `skein index .` once so Python is warm, delete `.skein/`, and clear the terminal. The first on-camera `skein index .` is then a genuine first run (~0.25 s).
3. **Terminal look:** dark background `#0B1526`, foreground `#E2E8F0`, teal accent `#2DD4BF` (same palette as `assets/banner.svg`). Use a Nerd-font-free monospace such as Cascadia Code, JetBrains Mono, or SF Mono at 16–18 px. Window 1440×810 or larger, font size large enough that the 6-hop `path` output fits without scrolling.
4. **Pre-type the commands** as shell history or paste them with bracketed paste so typing does not eat the clock. Keep the prompt short: `~/code/threaddesk $`.
5. **Browser tab (Shot 5):** run `skein viz --out graph.html` once in prep and open the file in a browser tab. In the take, re-run the command, then switch to the tab and press reload.
6. **Agent window (Shot 6):** have Claude Code, Codex, OpenCode, or Cursor open in `~/code/threaddesk` with the skein MCP server configured (`skein mcp`, see [`MCP_SETUP.md`](MCP_SETUP.md)). Pre-run the prompt once so the answer is cached in the session, or have the terminal fallback ready (below).
7. **End card:** `assets/banner.svg` (1280×320) centred on the `#070B14` background, or rebuild the card from `assets/logo.svg`.

---

## Timeline

| Time | Shot | On screen | Voiceover |
|---|---|---|---|
| 0:00–0:04 | 1. Hook | Terminal prompt, cursor blinking | "Stop grepping. Start asking: who calls this?" |
| 0:04–0:11 | 2. Index + callers | `skein index .` output, then `skein callers parse_config` | "One command builds a SQLite graph of the repo. Who calls parse_config? Two exact call sites — file and line." |
| 0:11–0:19 | 3. Impact | `skein impact parse_config` output | "What breaks if I rename it? Six functions, three hops out — before you touch a line of code." |
| 0:19–0:26 | 4. Path | `skein path main run_sql` output | "How does the CLI reach a database write? Shortest path — six hops, every one explained." |
| 0:26–0:32 | 5. Viewer | Browser: `graph.html`, search `parse_config`, click node | "The whole graph opens in one HTML file. No server, no CDN, no network." |
| 0:32–0:39 | 6. MCP agent | Agent calls `skein_impact` (or `skein_callers`), answers | "Your agent asks the same questions over MCP — callers, impact, path — instead of grepping." |
| 0:39–0:45 | 7. End card | Banner, wordmark, tagline, footer | "Pure Python standard library. One SQLite file. Stop grepping. Start asking who calls this." |

Voiceover total: 103 words — about 2.3 words per second, leaving room for pauses and the on-screen action.

---

## Shot-by-shot

### Shot 1 — Hook (0:00–0:04)

**Visual:** Black-to-`#0B1526` fade in on a clean terminal. Prompt: `~/code/threaddesk $`. Nothing typed yet.

**Voiceover:** "Stop grepping. Start asking: who calls this?"

**On-screen text (lower third, 0:00.5–0:04):** `skein` · *Stop grepping. Start asking who calls this.*

**Cut** on the word "this".

---

### Shot 2 — Index + callers (0:04–0:11)

**Visual:** Paste and run `skein index .`, then `skein callers parse_config`.

```console
$ skein index .
Indexed /home/you/code/threaddesk
  files: 14 scanned, 14 parsed, 0 skipped, 0 removed (+14 new, ~0 changed)
  graph: 105 nodes, 475 edges
  edges: contains 37, defines 54, imports 67, calls 309, inherits 6, references 2  (exact 238, name_match 12, unresolved 225)
  graph db: /home/you/code/threaddesk/.skein/graph.db  [243.8 ms]

$ skein callers parse_config
Callers of config.parse_config [function] — 2
  api.create_app  [function]  api.py:21  (exact)
  cli.load_settings  [function]  cli.py:62  (exact)
```

**Voiceover:** "One command builds a SQLite graph of the repo. Who calls parse_config? Two exact call sites — file and line."

**Edit notes:** Speed-ramp the index output if it types too slowly; hold 1.5 s on the `callers` result. Highlight the two caller lines (teal underline animation).

---

### Shot 3 — Impact (0:11–0:19)

**Visual:** Run `skein impact parse_config`.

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

**Voiceover:** "What breaks if I rename it? Six functions, three hops out — before you touch a line of code."

**Edit notes:** Zoom 105% on the `d1 / d2 / d3` column if legible, or animate three teal brackets marking d1, d2, d3. Hold on the last line.

---

### Shot 4 — Path (0:19–0:26)

**Visual:** Run `skein path main run_sql`. The six-hop path fills the screen.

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

**Voiceover:** "How does the CLI reach a database write? Shortest path — six hops, every one explained."

**Edit notes:** If the terminal is small, zoom to 90% so hop 4 does not wrap. A thin teal line tracing hops 1→6 in sync with the VO sells the "thread" motif — keep it subtle.

---

### Shot 5 — Viewer (0:26–0:32)

**Visual:** Type `skein viz --out graph.html` (output: `Wrote …/graph.html (136.9 KB) — 105/105 nodes, 250/475 resolved edges`). Hard cut to the browser tab showing `graph.html`. Type `parse_config` in the **Search symbols** box; press Enter; the canvas centres on `config.parse_config`. Click the node: the inspector shows its kind, `config.py:68`, and its edges. Click `Fit` if needed.

**Voiceover:** "The whole graph opens in one HTML file. No server, no CDN, no network."

**Edit notes:** Keep the browser cursor movement short and deliberate. If the force layout is still drifting, hit **Relayout** or wait half a second before the search. Close the shot on the inspector panel.

---

### Shot 6 — Agent over MCP (0:32–0:39)

**Visual (preferred):** Cut to your agent (Claude Code, Codex, OpenCode, or Cursor) in the same repo. Prompt:

```text
What breaks if I rename parse_config? Use skein.
```

The agent calls `skein_impact` (the tool call line is visible) and answers from the six impacted symbols. Highlight the tool call and the answer.

**Voiceover:** "Your agent asks the same questions over MCP — callers, impact, path — instead of grepping."

**Terminal fallback (if agent latency is unpredictable):** record a terminal running the MCP server directly:

```bash
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"demo","version":"1.0"}}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"skein_callers","arguments":{"symbol":"parse_config"}}}' \
  | skein mcp
```

The second line of output is the real tool result:

```json
{"jsonrpc":"2.0","id":2,"result":{"content":[{"type":"text","text":"Callers of config.parse_config [function] — 2\n  api.create_app  [function]  api.py:21  (exact)\n  cli.load_settings  [function]  cli.py:62  (exact)"}], ... "isError":false}}
```

For the recording, pipe through `python -m json.tool` and crop to the `text` field, or pre-format the same output. Full raw transcript: [`MCP_SETUP.md`](MCP_SETUP.md#raw-json-rpc-transcript).

---

### Shot 7 — End card (0:39–0:45)

**Visual:** Full-frame `#070B14` background. `assets/banner.svg` fades in (or the knot from `assets/logo.svg` above the wordmark). Tagline sits under the wordmark:

```text
skein
Stop grepping. Start asking who calls this.
Python 3.10+  ·  zero dependencies  ·  MIT  ·  works offline
```

**Voiceover:** "Pure Python standard library. One SQLite file. Stop grepping. Start asking who calls this."

**Edit notes:** End on a 0.5 s hold of the wordmark. Do not add a URL you cannot verify — put links in the post description.

---

## Post-production notes

- **Music:** low-key synth pulse, ducked −18 dB under the voiceover; a soft tick on each command paste.
- **Captions:** burn in or upload SRT; the six commands and all output text should be selectable/copyable in the description.
- **Color:** teal `#2DD4BF` for highlights only; keep everything else slate and near-black so the terminal output stays the hero.
- **Pacing check:** if the cut runs over 45 s, shorten the `index` screen time first (speed-ramp it), never the `impact` or `path` holds.

### Post description (copy-paste)

```text
skein turns any codebase into a deterministic SQLite graph of files, symbols, calls, imports and inheritance — then answers who calls what, what breaks, and how one thing reaches another.

In this 45-second demo (python service "threaddesk", 12 files):
  skein index .                      # 105 nodes, 475 edges, 0.30 MB, ~0.25 s
  skein callers parse_config         # 2 exact callers
  skein impact parse_config          # 6 impacted, 3 hops
  skein path main run_sql            # 6-hop path to the DB write, every hop explained
  skein viz --out graph.html         # one self-contained HTML viewer
  skein mcp                          # same queries for Claude Code, Codex, OpenCode, Cursor

Pure Python stdlib · Python 3.10+ · MIT · no vector store, no server, no telemetry.
Install from the repo: pip install -e .  (or pipx install .), then: skein index .

Stop grepping. Start asking who calls this.
```

## Shot list at a glance

| # | Time | Command / surface | VO keyword |
|---|---|---|---|
| 1 | 0:00–0:04 | Terminal prompt | Stop grepping |
| 2 | 0:04–0:11 | `skein index .` → `skein callers parse_config` | Two exact call sites |
| 3 | 0:11–0:19 | `skein impact parse_config` | Six functions |
| 4 | 0:19–0:26 | `skein path main run_sql` | Six hops, explained |
| 5 | 0:26–0:32 | `skein viz --out graph.html` → browser | No server, no network |
| 6 | 0:32–0:39 | Agent + `skein_impact` over MCP | Instead of grepping |
| 7 | 0:39–0:45 | End card (`assets/banner.svg`) | Ask who calls this |
