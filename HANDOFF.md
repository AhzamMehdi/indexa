# Handoff: where to pick up

Last updated 2026-12-19. Read this first when resuming work on Indexa.

## What Indexa is now

An open-source SEO and AI-visibility toolkit that **runs on the user's own computer**. Typing `indexa` starts a local server on `127.0.0.1` and opens a tools hub in the browser (like Jupyter). It also has:

- a full command line (`indexa audit …`) for scripts and CI;
- **AI connections** (bring your own key or sign-in) for Anthropic, OpenAI, Gemini, OpenRouter, Ollama, and a PageSpeed key;
- an **MCP server** (`indexa mcp`) that Claude Code, Codex, Cursor and Gemini CLI can link to (`indexa link <app>`), so their AI runs Indexa's checks under the user's own plan with that app.

The product brief is the PRD "Open-source Growth Toolkit: SEO, AI Visibility & Brand Intelligence". It isn't in the repo yet (see open items). Requirement IDs (`V0-xxx`) are tracked in [docs/roadmap.md](docs/roadmap.md).

## Get running

```bash
python -m venv .venv
.venv\Scripts\activate                 # macOS/Linux: . .venv/bin/activate
pip install -e ".[dev]"
cd apps/web && npm install && npm run build && cd ../..   # builds the UI into src/indexa/ui/static
indexa                                  # opens http://localhost:8484
```

Checks to run before committing:

```bash
pytest -q                               # 215 tests, all passing at handoff
cd apps/web && npm run lint && npm run build
```

## Where things live

| Path | What |
|---|---|
| `src/indexa/crawler/`, `audit/`, `report/`, `net/` | The engine: crawler, 67 audit rules, versioned JSON report, SSRF-safe fetcher |
| `src/indexa/toolkit.py` | The checks behind each tool, shared by the app server and the MCP server |
| `src/indexa/server/app.py` | Local server: API, Host check, `X-Indexa` header check, serves the built UI |
| `src/indexa/server/launch.py` | `indexa` / `indexa ui`: picks a port, opens the browser |
| `src/indexa/ai/providers.py`, `credentials.py`, `verify.py`, `openrouter.py` | AI connections: provider list, OS keychain storage, key checks, OpenRouter OAuth (PKCE) |
| `src/indexa/ai/links.py` | `indexa link`: registers the MCP server with Claude Code, Codex, Cursor, Gemini CLI |
| `src/indexa/mcp_server.py` | `indexa mcp`: 9 read-only MCP tools |
| `src/indexa/cli.py` | All commands |
| `apps/web/` | Next.js 16 interface, static export, copied into the package by `npm run build` |
| `tests/` | pytest. `conftest.py` swaps in an in-memory keyring and a fake home folder for every test |

## State at handoff

- **Git:** branch `main`, remote `origin` = github.com/AhzamMehdi/indexa (**private**). See the last section for whether the latest push went through.
- **Done:** phase 1 audit engine and CLI, local app with 14 tools, Settings page, AI connections, MCP server and app linking. Details: [docs/roadmap.md](docs/roadmap.md).
- **Styling is a placeholder**: plain Tailwind in `apps/web/src/components/ui.tsx`. The user said they will change the visuals later.

## Open items, in rough priority order

1. **Push access.** If pushing fails with "refusing to allow an OAuth App to create or update workflow … without `workflow` scope", run `gh auth refresh -h github.com -s workflow`, then `git push -u origin main`.
2. **Try app linking in real sessions.** Tests cover the config edits, a stdio round trip and a live audit over MCP, but no real Claude Code, Codex, Cursor or Gemini session has used it yet. Run `indexa link claude-code`, start a new Claude Code session, and ask it to audit a site with Indexa.
3. **Use the AI connections.** Nothing uses them yet. Phase 2 (V0-022 to V0-028) is next: a provider abstraction that sends requests, repeated sampling, citation extraction, brand matching, and prompt packs. Use the official `anthropic` SDK for Claude, with model `claude-opus-5-5` by default.
4. **Release packaging.** The wheel must include the built UI (`src/indexa/ui/static`, git-ignored). Add a release workflow that runs `npm run build` before `python -m build`. Check that the name "indexa" is free on PyPI.
5. **Unverified live path:** PageSpeed Insights has only been tested with mocked responses. It needs a run with a real key (`indexa connect pagespeed`).
6. **Decisions to confirm with the user:**
   - AGPL-3.0-or-later vs AGPL-3.0-only.
   - The single Python package layout instead of separate `packages/*`.
   - Whether the repo should become public.
7. **Put the PRD in the repo** (e.g. `docs/prd.md`) if the user agrees.
8. **Visual design** once the user chooses a direction.

## Things that will trip you up

- **Next.js 16 differs from older versions.** Read `apps/web/AGENTS.md` and the docs in `apps/web/node_modules/next/dist/docs/` before changing the web app. Static export (`output: "export"`) rules out rewrites, the proxy file, cookies and `dynamicParams: true`. `next.config.ts` switches to dev-only rewrites through `PHASE_DEVELOPMENT_SERVER`.
- **MCP SDK v2:** use `from mcp.server.mcpserver import MCPServer`, not `FastMCP`, which is the v1 name. Called in-process, tools raise `ToolError`; over the protocol it becomes an error result. `indexa mcp` must never print to stdout.
- **Keys:** handle them only through `indexa.ai.credentials`. Never log them, put them in error messages or return them from an endpoint. Environment variables take priority over stored keys.
- **Subscription sign-ins:** don't make Indexa call `claude -p`, `codex exec` or `cursor-agent` to power its own features. Anthropic's terms forbid routing requests through Pro, Max or Ultra plan credentials in third-party apps; OpenAI and Cursor have similar limits. Linking runs the other way, with the apps calling Indexa over MCP.
- **Tests must not touch real settings.** `conftest.py` redirects `indexa.ai.links._home` and `_which`. Keep new code going through those seams.
- **Windows:** the user develops on Windows, with Git Bash and PowerShell. `.gitattributes` normalises line endings to LF.
