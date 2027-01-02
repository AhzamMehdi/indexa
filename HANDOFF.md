# Handoff: where to pick up

Last updated 2027-01-02. Read this first when resuming work on Indexa.

## What Indexa is now

An open-source SEO and AI-visibility toolkit that **runs on the user's own computer**. Typing `indexa` starts a local server on `127.0.0.1` and opens a tools hub in the browser (like Jupyter). It also has:

- a full command line (`indexa audit …`, `indexa visibility …`, `indexa fix …`, `indexa skills …`, `indexa experiment …`) for scripts and CI;
- **AI connections** (bring your own key or sign-in) for Anthropic, OpenAI, Gemini, OpenRouter, Ollama, and a PageSpeed key;
- an **AI visibility tracker** that asks the connected engines a prompt pack several times and measures how often they mention and cite the brand, with 95% intervals;
- **AI skills and fixes** (`indexa fix`, `indexa skills`, the **AI fixes** page): one task for the connected AI, run on data Indexa gathered itself (fixes for audit findings, structured data, llms.txt, content briefs, an analysis of a visibility run), with the reply checked against a JSON schema before it's shown;
- **citation experiments** (`indexa experiment`, the **Citation experiments** page): treatment and control pages measured before and after a change;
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
pytest -q                               # 369 tests, all passing at handoff
cd apps/web && npm run lint && npm run build
python -m build && python scripts/check_dist.py dist   # only when changing packaging
```

## Where things live

| Path | What |
|---|---|
| `src/indexa/crawler/`, `audit/`, `report/`, `net/` | The engine: crawler, 67 audit rules, versioned JSON report, SSRF-safe fetcher |
| `src/indexa/toolkit.py` | The checks behind each tool, shared by the app server and the MCP server |
| `src/indexa/server/app.py` | Local server: API, Host check, `X-Indexa` header check, serves the built UI |
| `src/indexa/server/visibility_api.py` | `/api/visibility/*`: packs, engines, estimate, runs (needs the accepted estimate), progress, reports |
| `src/indexa/server/skills_api.py`, `experiments_api.py` | `/api/skills/*` (prepare, then start exactly what was prepared, once; progress, stop, Markdown) and `/api/experiments/*` |
| `src/indexa/server/launch.py` | `indexa` / `indexa ui`: picks a port, opens the browser |
| `src/indexa/ai/` | AI connections: provider list, OS keychain storage, key checks, OpenRouter OAuth (PKCE), app linking |
| `src/indexa/visibility/` | AI visibility: `packs` (YAML loader), `brand` (profiles, matching), `engines` (one adapter per provider), `runner` (sampling, retries, budget), `manual` (paste mode: answers pasted from the apps, and the answers file), `schedule` (scheduled runs, limits, the OS scheduler entry), `analysis` (mentions, citations, report), `compare` (change between runs, trend), `stats` (Wilson intervals), `costs` + `pricing.json`, `store` (runs and usage ledger), `report` (Markdown), `commands` (CLI) |
| `src/indexa/skills/` | AI skills: `spec` (skill folders, checks), `inputs` (the fetchers, evidence IDs, size limits), `runner` (prompts, estimates, runs within a limit, job history), `validate` (schema and evidence checks), `render` (one view for any skill, Markdown, the no-AI recommendations), `commands` (CLI). Built-in skills in `skills/builtin/<id>/`; the format is in [docs/skills.md](docs/skills.md) |
| `src/indexa/experiments/` | `model` (the format in `schemas/experiment.v1.json`, observations from visibility runs, storage), `analysis` (baseline against after, treatment against control), `commands` (CLI) |
| `src/indexa/prompt_packs/` | Built-in packs (CC BY 4.0): `global-saas`, `global-local-services`, `india-local-services`, `india-d2c` |
| `src/indexa/mcp_server.py` | `indexa mcp`: 16 read-only MCP tools |
| `src/indexa/cli.py` | All commands (`visibility`, `skills`/`fix` and `experiment` live in their packages' `commands.py`) |
| `scripts/check_dist.py`, `docs/releasing.md` | Release checks and steps; the version lives only in `src/indexa/__init__.py` |
| `src/indexa/paths.py` | `config_dir()` (settings, your own skills in `skills/`) and `data_dir()` (runs, skill jobs, experiments, usage ledger); `INDEXA_HOME` overrides both |
| `apps/web/` | Next.js 16 interface, static export, copied into the package by `npm run build`. The tracker is `src/components/tools/visibility-tools.tsx`; AI fixes `skills-tools.tsx`; experiments `experiment-tools.tsx` |
| `tests/` | pytest. `conftest.py` swaps in an in-memory keyring, a fake home folder, a temporary `INDEXA_HOME`, and blocks live price lookups for every test |

## State at handoff

- **Git:** branch `main`, remote `origin` = github.com/AhzamMehdi/indexa (**public**), everything pushed. Another session works on `apps/site/` (the public command site): leave it alone, and commit with `git commit -- <paths>` so its staged work isn't swept in.
- **Done:** phase 1 audit engine and CLI, local app with 15 tools, Settings page, AI connections, MCP server and app linking, and all of phase 2: AI visibility (V0-022 to V0-028), including comparing runs over time, a paste mode for the consumer apps and scheduled runs; skills with output validation (V0-019, V0-020); fix generation (V0-021); and experiments (V0-029). Details: [docs/roadmap.md](docs/roadmap.md).
- **Styling is a placeholder**: plain Tailwind in `apps/web/src/components/ui.tsx`. The user said they will change the visuals later.

## Open items, in rough priority order

1. **Run AI visibility against the real APIs.** Every engine adapter is tested against the provider's documented request and response format (checked 2026-12-20), and the whole app flow was run against a fake OpenRouter, but no real key has been used. The user needs to connect a provider first. Start small: `indexa visibility run --site <site> --pack global-saas --var category=... --var audience=... --samples 1 --engine <one engine>`. Then check: the Gemini Interactions API response (only its documented sample was available, and its usage fields beyond total input/output tokens are unknown), Gemini's citation URLs (redirect or direct), OpenRouter's annotations for `perplexity/sonar`, and how far the estimates are from real usage. **Skills too:** `Engine.generate` (system instruction, no tools, output cap; Gemini's `system_instruction` and `generation_config.max_output_tokens` were checked against its docs on 2026-12-28) has only run against fakes. Try `indexa fix <site> --estimate`, then one real run, and check how often replies pass validation, how the token estimate compares with real usage (thinking tokens count towards the output cap on Claude Opus 5.5 and OpenAI's reasoning models), and whether 14,000 output tokens is enough for `seo-remediation` on a large site.
2. **Background runs: a due schedule hasn't run from them yet.** With the user's yes (2026-12-28), "Indexa scheduled runs" was added to their Windows Task Scheduler: hourly, only while signed in, normal rights, running `.venv\Scripts\pythonw.exe -m indexa visibility schedule run-due --quiet` from this checkout. It ran hourly with result 0, but the user has no schedules (no provider connected), so a real scheduled run from it is untested. launchd and cron are tested only with fakes. `schtasks` defaults also apply: it won't start on battery and stops if the laptop is unplugged; creating the task from XML would allow both, if that matters. Remove it with `indexa visibility schedule background off`.
3. **Try app linking in real sessions.** Tests cover the config edits, a stdio round trip and a live audit over MCP, but no real Claude Code, Codex, Cursor or Gemini session has used it yet. `indexa link claude-code` changes the user's Claude Code settings, so ask first.
4. **Hindi and Hinglish prompts need a fluent speaker's review** (`india-*` packs, marked draft). Then mark them `reviewed`.
5. **First release: needs the user.** Packaging is done: [`release.yml`](.github/workflows/release.yml) builds the interface, the packages, checks them (`scripts/check_dist.py`), runs the tests against the installed wheel and publishes on a `v*` tag; see [docs/releasing.md](docs/releasing.md). A local build was checked the same way, and a manual run on GitHub passed its build job (publishing runs only on a tag). Still needed: the user deciding to publish to PyPI at all, and their PyPI trusted-publisher setup. No PyPI project was called `indexa` on 2026-12-28.
6. **What's next: ask the user.** Phase 2 is done. The PRD's phase 3 (landing page, anonymous audits, sign-in, projects, ownership verification) assumes a hosted web app, and the user chose a local app instead, so confirm before building any of it. Items that fit the local app: Google Search Console and GA4 imports (PRD phase 4; the `gsc-analysis` and `ga4-referrals` skills in the PRD catalogue need them as inputs), a contribution guide and community prompt packs and skills (phase 5), and Perplexity directly (its new Agent API) if the user wants it; OpenRouter covers it now. The **AI fixes** and **Citation experiments** pages were walked through in headless Chrome on 2027-01-02 (desktop and phone width, fake site and fake OpenRouter); the problems it found are fixed.
7. **Unverified live path:** a real PageSpeed Insights result. A live call on 2027-01-02 without a key got HTTP 429 (Google's shared daily quota was used up) and the error was reported properly, but parsing a real result is tested only with mocked responses. It needs the user to connect a PageSpeed key.
8. **Decisions to confirm with the user:**
   - AGPL-3.0-or-later vs AGPL-3.0-only.
   - The single Python package layout instead of separate `packages/*`.
   - Default models (Claude `claude-opus-5-5`, OpenAI `gpt-6.3-astra`, Gemini `gemini-helium`, OpenRouter `perplexity/sonar`) and the default budget of twice the estimate.
9. **Put the PRD in the repo** (e.g. `docs/prd.md`) if the user agrees.
10. **Visual design** once the user chooses a direction.

## Things that will trip you up

- **Next.js 16 differs from older versions.** Read `apps/web/AGENTS.md` and the docs in `apps/web/node_modules/next/dist/docs/` before changing the web app. Static export (`output: "export"`) rules out rewrites, the proxy file, cookies and `dynamicParams: true`. `next.config.ts` switches to dev-only rewrites through `PHASE_DEVELOPMENT_SERVER`.
- **Interfaces built on Windows:** Next 16.5.3's export names the router's prefetch files wrongly on Windows (folders instead of dots), so every link prefetch got a 404. `apps/web/scripts/copy-to-package.mjs` renames them in the packaged copy; `apps/web/out` itself stays wrong. Linux builds (CI, releases, Vercel) aren't affected.
- **YAML `yes` and `no` are booleans:** quote them in a skill's `enum` (`["yes", "no"]`), or every such reply is rejected. `parse_skill` now reports it.
- **MCP SDK v2:** use `from mcp.server.mcpserver import MCPServer`, not `FastMCP`, which is the v1 name. Called in-process, tools raise `ToolError` and return a `CallToolResult`; over the protocol an error becomes an error result. `indexa mcp` must never print to stdout.
- **Anthropic SDK 2.x runs on `httpx2`**, not `httpx`: test transports for it must be `httpx2.MockTransport`. It sends the key in an `Authorization` header, and API version `2026-10-21`.
- **Paste runs are `status: "open"`** until finished, so `store.mark_interrupted()` (which only touches `"running"`) leaves them alone. Their samples are rewritten whole on each save (`store.save_samples`), because an answer can be edited or removed. Don't automate the consumer apps (browser automation or scraping of ChatGPT and the like): their terms forbid it, which is why paste mode exists.
- **Scheduled runs spend money unattended.** Every schedule has a per-run limit (required, set when the person saw the estimate); the cost is re-estimated before each run and the run skipped if it's over. The monthly limit is checked inside `schedule.claim`, under the `schedules.lock` file, which also saves the run record so other processes count it at its full limit. Keep new ways of starting scheduled runs going through `prepare` and `claim`. Runs from the background check run in another process: the app shows them as running (`store.running_elsewhere`, record changed in the last 15 minutes) and Stop leaves a `stop` file the runner checks before each question. Tests replace `schedule._run` (`FakeScheduler` in `conftest.py`): never let a test or demo call the real `schtasks`, `launchctl` or `crontab`.
- **Measurement integrity:** don't add the server-side `fallbacks` parameter to Claude requests. A fallback model would answer instead of the one being measured; refusals are recorded as outcomes. Web search is called directly (`allowed_callers: ["direct"]`) so every consulted result is in the response.
- **Keys:** handle them only through `indexa.ai.credentials`. Never log them, put them in error messages or return them from an endpoint. Environment variables take priority over stored keys.
- **Subscription sign-ins:** don't make Indexa call `claude -p`, `codex exec` or `cursor-agent` to power its own features. Anthropic's terms forbid routing requests through Pro, Max or Ultra plan credentials in third-party apps; OpenAI and Cursor have similar limits. Linking runs the other way, with the apps calling Indexa over MCP.
- **Reports are Markdown built from outside text** (AI answers, skill output, crawled addresses, error messages). Insert anything new through `report._escape` (skills use `render._one_line`), so links, images and HTML stay inert. Code from skills goes only inside fences longer than any backtick run in it.
- **Spending money:** visibility runs must always show an estimate and get a yes first. The app endpoint refuses a run costing more than 1.25× the accepted estimate; keep it that way. Skill jobs start only from a preparation the person was shown (sent at most once, expiring after 30 minutes), and skip any skill whose worst case would go over the limit. MCP tools only read runs and results.
- **Skills (PRD §7.1, §9.5):** the model gets only what `skills/inputs.py` gathers, never raw HTML or keys, with no tools or web search (`Engine.generate`; OpenRouter models that always search, such as `perplexity/sonar` or `:online`, are refused). Keep the data inside the random `<data-…>` element in the message and the rules in the system instruction. A reply is accepted only through `validate.validate_output`; never show or act on a rejected reply except as text, and never apply or run anything from an accepted one. The crawler now keeps `PageData.text_excerpt` (the first 6,000 characters of visible text) for skills; it must stay out of audit reports.
- **Tests must not touch real settings or the network.** `conftest.py` redirects `indexa.ai.links._home` and `_which`, sets `INDEXA_HOME`, replaces `costs.refresh_openrouter_rates` and the OS scheduler commands (`schedule._run`). Keep new code going through those seams.
- **Windows:** the user develops on Windows, with Git Bash and PowerShell. `.gitattributes` normalises line endings to LF. The CLI reconfigures stdout to UTF-8, so Hindi prints without crashing.
- **Pushing:** git pushes with its own stored credential. The `gh` token lacks the `workflow` scope, so if a push that changes `.github/workflows/` is ever refused, run `gh auth refresh -h github.com -s workflow`.
