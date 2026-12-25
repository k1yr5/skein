# skein tasks for VS Code

Run skein without leaving the editor: index the workspace, inspect a symbol's
blast radius, and look up symbols in the graph. Three tasks, no extension
required.

## Install

Copy `tasks.json` into your project's `.vscode/` folder (merge the `tasks` and
`inputs` arrays if you already have one):

```powershell
New-Item -ItemType Directory -Force .vscode | Out-Null
Copy-Item extras\vscode\tasks.json .vscode\tasks.json
```

On macOS or Linux use `mkdir -p .vscode && cp extras/vscode/tasks.json .vscode/tasks.json`.

Task commands run in `${workspaceFolder}`, so open the repository root (the
folder containing `.skein/` or the code you want to index) in VS Code.

## Tasks

| Task | Command | What it does |
|---|---|---|
| `skein: index` | `skein index` | Parses the workspace and (re)builds `.skein/graph.db`. Set as the default build task. |
| `skein: impact` | `skein impact <symbol>` | Prompts for one symbol and prints everything that depends on it. |
| `skein: find` | `skein find <query>` | Prompts for a name or fragment and lists matching symbols with locations. |

## Run them

- **Command Palette:** `Tasks: Run Task` → pick `skein: index`,
  `skein: impact`, or `skein: find`.
- **Default build shortcut:** `Ctrl+Shift+B` (`Cmd+Shift+B` on macOS) runs
  `skein: index`.
- **From the terminal:** `Tasks: Run Task` can also be bound to a key in
  **File → Preferences → Keyboard Shortcuts**.

`skein: impact` and `skein: find` read the existing `.skein/graph.db`. Run
`skein: index` at least once after cloning, and again after pulling changes,
switching branches, or adding files. If a lookup surprises you, re-index first.

## Make queries depend on a fresh index (optional)

If you would rather re-index every time, add a `dependsOn` entry to the query
tasks in `.vscode/tasks.json`:

```json
"dependsOn": ["skein: index"],
```

Leave it out for large repositories where indexing takes more than a few
seconds and instead re-index deliberately.

## Troubleshooting

- **`skein: command not found` / not recognized:** VS Code runs tasks in the
  default integrated terminal shell. Install skein so `skein` is on `PATH`
  (for example with `pipx install .` or a project virtualenv), or replace
  `"command": "skein"` with the absolute path to the launcher
  (`.venv\Scripts\skein.exe` on Windows, `.venv/bin/skein` elsewhere). When
  using a virtualenv's `python` instead, use `"args": ["-m", "skein", "index"]`
  and let the interpreter be the venv one.
- **PowerShell blocks the launcher (`.ps1`):** select the virtualenv
  interpreter, call `skein.exe` on Windows, or set `"options": {"shell": {"executable": "cmd.exe", "args": ["/d", "/c"]}}`
  on the task.
- **Empty results:** run `skein: index` and check that the terminal's working
  directory is the repository root. The next task run will use the rebuilt
  database.

## Related

- Agent integration snippets: `extras/integrations/`
- CI graph diffing: `extras/ci/graph-diff.md`
