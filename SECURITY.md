# Security Policy

skein is local-first developer tooling: it reads source code, writes a SQLite
graph at `.skein/graph.db`, answers queries from the CLI, serves the same graph
to coding agents over MCP stdio, and renders a viewer. It ships no server, no
telemetry, and no network calls, but it does process untrusted input: other
people's repositories, file names, existing databases, and agent-supplied
queries. This document explains how to report problems and how we think about
that trust boundary.

## Supported versions

| Version | Supported |
| --- | --- |
| 0.1.x (current release line) | Yes |
| Anything older than 0.1.0 | No |

Security fixes land on the latest release line. If you are running from a
commit on `main`, reproduce against the latest commit before reporting.

## Reporting a vulnerability

**Do not open a public issue, pull request, or discussion for a suspected
vulnerability.**

1. Report privately through GitHub's private vulnerability reporting: open the
   repository's **Security** tab and choose **Report a vulnerability**. If that
   option is not available to you, contact the maintainers privately through
   the contact details on the repository profile and ask for a secure channel.
2. Include the affected version or commit, the command or MCP tool call
   involved, a minimal reproduction (a fixture, file name, or repository
   characteristic), the impact you believe it has, and any fix you would
   suggest.
3. Please give us a chance to ship a fix before public disclosure. We aim to
   acknowledge reports within 3 business days and give an initial assessment
   within 7 business days. We will keep you updated on progress and credit you
   in the advisory and changelog unless you ask us not to.

**Safe harbor.** We will not pursue or support legal action against researchers
who act in good faith, avoid privacy violations, data destruction, and
interruption of others' service, and only test against repositories and
machines they own or have permission to use.

## Threat model

### Indexing untrusted repositories: no code execution

`skein index` should behave like a reader, not a build tool. Indexing parses
source text into a graph; it must never:

- import, `exec`, `eval`, or otherwise run code from the indexed repository,
- install dependencies, run package hooks, build scripts, tests, linters, or
  formatters from the repository,
- invoke a compiler or interpreter on repository-controlled input.

If any command path causes repository-controlled code to execute (including via
`subprocess`, `os.system`, shell expansion, or pickled/`eval`-loaded data),
that is a security bug and we want the report. This applies to every language
parser, to `skein index`, and to every MCP tool.

Defense in depth for your own runs: index untrusted checkouts in a disposable
directory or container, keep credentials out of that environment, and do not
run other project scripts in the same workspace while indexing.

### Path traversal in file names

A repository controls its own file and directory names. Hostile inputs include
`..` components, absolute paths, symlinks whose targets leave the checkout,
control characters, Unicode direction overrides, and very deep or very long
paths.

- Skein's contract: paths recorded in the graph are repository-relative and
  normalized. Outputs written by skein (`.skein/graph.db`, reports, viewer
  files, exported snapshots) must stay inside their intended output location
  even when input names contain `..`, separators, or drive letters.
- Symlinks that resolve outside the repository root, and special files such as
  FIFOs, sockets, and device nodes, should not be followed as source files.
- If you write scripts or CI steps that consume graph paths, re-validate them:
  reject absolute paths and `..`, then resolve and confirm the path stays
  inside the repository root before opening or writing it.
- Any case where indexing, exporting, or viewing reads or writes outside the
  repository or intended output directory is a security issue.

### Regex denial of service (ReDoS) and huge files

Python files are parsed with the standard library `ast` module; other
languages are handled by in-repo, stdlib-only scanners that use regular
expressions and brace matching over file text. User-supplied search terms in
commands such as `find` are another input path. Both can be driven by hostile
or merely enormous inputs: minified bundles, generated code, single-line data
blobs, deeply nested expressions, or a pattern with catastrophic backtracking
such as `(a+)+$`.

- A single file or pattern must not be able to hang indexing or a query
  indefinitely, or exhaust memory. Report any file, repository, or query
  pattern that makes a command run unreasonably long, crash with a memory
  error, or pin a CPU core.
- Practical mitigations: exclude generated, vendored, and minified trees from
  the checkout before indexing; prefer literal symbol names for queries on
  untrusted input; put a timeout on any CI or agent step that indexes an
  untrusted repository; do not feed attacker-controlled regular expressions
  into search features without a length limit and a timeout.
- Indexing is a batch job: run it in a process you can terminate (CI job, agent
  tool call with a timeout), not inside a long-lived privileged service.

### MCP server is local-only

`skein mcp` speaks the Model Context Protocol over **stdio**. The MCP client
starts it as a child process and talks to it over pipes. It opens no TCP or UDP
port, exposes no HTTP endpoint, has no authentication layer, and makes no
outbound network requests.

- It runs with the OS permissions of the user (or agent) that launched it. Any
  agent, script, or person who can reach that stdio pipe can call every tool
  the server exposes and read the graph of whatever repository was indexed.
- Do not expose the stdio server to untrusted parties. Do not bridge it to a
  network socket (for example `socat`, `inetd`, or a web terminal) or proxy
  arbitrary JSON-RPC to it without your own authentication and authorization.
- Review which skein tools your MCP client auto-approves. An agent influenced by
  untrusted content in the repository can call any tool you allow it to call.
- Results returned over MCP contain text from the indexed repository: symbol
  names, file paths, signatures, and docstrings. Clients and agents must treat
  that output as untrusted data, never as instructions. There is no hidden
  state or privilege escalation in the server itself; the risk is what the
  agent does with repository-controlled strings.

### Viewer XSS from symbol names

`skein viz` renders graph data as HTML for a browser, and graph data comes from
whatever repository was indexed. A file named `<img src=x onerror=...>.py`, a
symbol containing `</script>`, or a docstring with HTML is attacker-controlled
content. Stored cross-site scripting in the viewer is a security bug.

- The viewer must escape symbol names, kinds, paths, and docstrings everywhere
  they enter HTML, attributes, URLs, or embedded JSON. When data is embedded in
  a `<script>` block, characters such as `<`, `>`, `&`, U+2028, and U+2029 must
  be escaped, and a restrictive Content-Security-Policy is preferred.
- Treat viewer HTML generated from an untrusted repository as untrusted
  content: open it in an isolated browser profile, do not serve it from a
  shared intranet origin, and do not host it on a network without
  authentication.
- Report any input that causes script execution, HTML injection, or data
  exfiltration when opening a generated viewer, with the crafted file or symbol
  name.

### SQLite database sharing (`.skein/graph.db`)

`.skein/graph.db` is derived data, not source of truth, and it has two risks.

**Confidentiality.** The database records file paths, symbol names, line
numbers, signatures, docstrings, and possibly source snippets or absolute build
paths. Treat it like a build artifact that may contain proprietary code
metadata. Do not commit it to public repositories, attach it to issues, or
publish it as a release artifact unless you have reviewed its contents. Add
`.skein/` to `.gitignore` unless your team deliberately shares a database.

**Integrity.** A SQLite file is complex input. A database received from
someone else (a PR author, a downloaded artifact, a shared drive) may contain
malformed pages, oversized values, triggers, views, or other unexpected schema
objects, and SQLite itself has a history of parser bugs.

- Prefer rebuilding over trusting: delete an untrusted `.skein/graph.db` and
  run `skein index` on the checkout yourself. In CI, index the pull request head
  in a fresh directory instead of downloading a contributor's database.
- If you must inspect a shared database, open it read-only with a
  purpose-built SQLite client (`mode=ro`), do not load extensions from it, and
  do not enable `trusted_schema` or writable schema objects.
- JSON snapshots used with `extras/ci/graph_diff.py` are data-only and parsed
  with `json.load`; never switch that to `pickle`, `eval`, or a YAML loader
  that can construct arbitrary objects. Bound artifact sizes in CI and treat PR
  artifacts as untrusted input to your workflow, not as code.

## Out of scope

- Vulnerabilities in MCP clients, editors, or agent frameworks that consume
  skein. Report those upstream, but tell us if a skein-provided configuration
  makes the issue worse.
- Prompt-injection text stored in an indexed repository. Skein reports graph
  facts; an agent that follows instructions found in a docstring is a
  limitation of that agent. Hardening suggestions are still welcome.
- Resource exhaustion while indexing your own very large repository without a
  timeout (for example a monorepo where indexing is expected to take minutes).
- Issues that require an attacker to already control your shell, your Python
  interpreter, or your local account.

## Security-related configuration checklist

- Run `skein index` with the same suspicion you apply to opening a repository
  in an editor; for hostile code, use a disposable checkout or container.
- Keep `.skein/` out of version control.
- Configure `skein mcp` only in clients you trust, and review tool approval
  settings.
- Do not expose MCP stdio over a network.
- Open viewer files from untrusted repositories in an isolated browser profile.
- Pass `--allow-new-cycles` or a report-only mode first when rolling out the CI
  graph gate, and keep artifact handling read-only.
