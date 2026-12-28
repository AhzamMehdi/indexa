# Roadmap and status

Tracks the v0 requirements from the product requirements document (IDs `V0-xxx`).

## Phase 1: foundation (done)

| ID | Requirement | Status |
|---|---|---|
| V0-001 | CLI installation | Done (`pip install -e .`; not yet published to PyPI) |
| V0-002 | URL validation, unsafe targets rejected | Done: scheme, credentials, ports, internal names, IP ranges, per-redirect re-validation, connect-time DNS-rebinding guard |
| V0-003 | Crawler with configurable limits | Done: pages, depth, concurrency, timeout, page size, redirects |
| V0-004 | Robots analysis | Done: RFC 9309 parser (wildcards, longest match), search and AI crawler access |
| V0-005 | Sitemap analysis | Done: XML, index, gzip, text; listed-URL checks |
| V0-006 | Metadata audit | Done |
| V0-007 | Heading audit | Done |
| V0-008 | Canonical audit | Done (HTML and `Link` header) |
| V0-009 | Indexability audit | Done (meta robots, `X-Robots-Tag`, robots.txt, meta refresh) |
| V0-010 | Schema audit | Done: JSON-LD parse errors, `@context`, Google-required properties for 7 rich result types. Not full schema.org validation. |
| V0-011 | llms.txt audit | Done |
| V0-012 | Internal links | Done (link graph, inlinks, orphans) |
| V0-013 | Broken link detection | Done for internal links |
| V0-014 | PageSpeed integration | Done, opt-in. Tested with mocked responses; the live path still needs a run with `PAGESPEED_API_KEY`. |
| V0-015 | CrUX field data | Done, via PageSpeed Insights; URL- vs origin-level data labelled |
| V0-016 | Findings engine | Done: rule ID, severity, evidence, recommendation, stable fingerprint |
| V0-017 | JSON reports | Done: versioned JSON Schema |
| V0-018 | Markdown reports | Done |
| V0-030 | CLI configuration | Done for auditing and provider connections (`indexa connect`) |
| V0-031 | Documentation | Done: README, [rules.md](rules.md), [skills.md](skills.md), [releasing.md](releasing.md) |
| V0-032 | Automated tests | Done for crawler, parsers, rules, reports, CLI, local server, connections, AI visibility, skills and experiments |

## Local app (done, placeholder styling)

`indexa` starts a server on 127.0.0.1 and opens a tools hub in the browser, laid out like a typical online tools directory: search, categories, favourites and recent checks. The interface (`apps/web`, Next.js) is a static export bundled into the Python package; the server (`src/indexa/server`) calls the engine's own functions.

| Tool | Runs | Engine |
|---|---|---|
| Website audit (up to 5,000 pages), single-page check | Server | `audit_async` |
| robots.txt checker, AI crawler access | Server | `fetch_robots`, RFC 9309 matcher |
| robots.txt tester | Server (no fetch) | RFC 9309 matcher |
| Sitemap validator | Server | `load_sitemaps` |
| llms.txt validator | Server | `llms_txt_problems` |
| Structured data checker | Server | `missing_required_properties` |
| Core Web Vitals | Server | PageSpeed Insights (a key from Settings gives a reliable quota) |
| llms.txt generator, AI crawler rules, snippet preview, Open Graph, structured data generator | Browser | none |

## AI connections (done)

Anthropic (`ant auth login` sign-in or API key), OpenAI, Gemini, OpenRouter (browser sign-in with OAuth PKCE, or key) and Ollama, plus a PageSpeed Insights key. Connect from Settings or with `indexa connect`. Keys are checked with one read-only request and stored in the OS credential store via `keyring`; environment variables take priority.

## Linking AI coding apps (done)

`indexa mcp` is an MCP server (official `mcp` SDK, v2) with 9 read-only tools built on the same `indexa.toolkit` functions as the app. `indexa link` registers it with Claude Code (`claude mcp add --scope user`), Codex (`config.toml`), Cursor (`mcp.json`) and Gemini CLI (`settings.json`), also from Settings. Verified: stdio round trip and a live audit over MCP; Claude Code's flags against the installed CLI. Not yet verified: a real session in each app.

Still to do: final visual design, saved reports, an end-to-end browser test suite, and the release build that bundles the interface into the wheel.

## Phase 2: intelligence engine (done)

AI visibility: `indexa visibility`, the **AI visibility tracker** in the app and read-only MCP tools; code in `src/indexa/visibility/`, packs in `src/indexa/prompt_packs/`. Skills and fixes: `indexa skills`, `indexa fix` and **AI fixes**; code in `src/indexa/skills/`. Experiments: `indexa experiment` and **Citation experiments**; code in `src/indexa/experiments/`.

| ID | Requirement | Status |
|---|---|---|
| V0-022 | Provider abstraction with capability profiles | Done: Claude (Messages API, `web_search_20260318`), OpenAI (Responses API, `web_search`), Gemini (Interactions API, `google_search`), OpenRouter (`web` plugin, any model including Perplexity Sonar), Ollama (no search). Capabilities and prices in `pricing.json`. |
| V0-023 | Repeated sampling, each sample stored independently | Done: interleaved, JSONL per run, usage ledger per call (PRD §8.6). Retries 3× with backoff and jitter; credential and quota errors stop that engine. |
| V0-024 | Citation extraction (URLs and domains) | Done: cited sources and consulted sources kept apart; Gemini redirect URLs resolved to the titled site. |
| V0-025 | Brand name and alias matching | Done: whole-word, case-insensitive, Unicode-normalised; brand domain counts too. |
| V0-026 | Brand representation against the brand profile | Done: reports collect the sentences naming the brand beside the official descriptions, and the `ai-visibility-analysis` skill compares them: each claim the answers make, whether it matches the profile, what they leave out, with evidence references to the answers. |
| V0-027 | Prompt pack loader (YAML, validated) | Done: every problem reported at once; four built-in packs, CC BY 4.0. |
| V0-028 | Paired-language prompts sharing intent IDs | Done: packs declare languages and every intent must have each one; per-language variable values (`city@hi`). Hindi and Hinglish translations are drafts awaiting a fluent speaker's review. |
| (§ AI visibility) | Paste mode for the consumer apps | Done: `indexa visibility paste` / `import` and "The apps" in the app. The person asks each question in ChatGPT, Perplexity, Gemini, Copilot and others and pastes the answers; they're stored as samples (`app:<name>`), so reports, comparisons and trends work unchanged. Free, nothing sent anywhere. |
| (§ AI visibility) | Change over time | Done: `indexa visibility compare` and `trend`, the app's Change over time panel and an MCP tool. Only questions both runs asked of the same engine are compared; changes carry 95% intervals (Newcombe's method from Wilson intervals) and are called up or down only when the interval excludes zero. |
| (§ AI visibility) | Scheduled runs | Done: "Repeat" in the app's cost step, a Schedules panel, and `indexa visibility schedule add/list/pause/resume/remove/limit/run-due/background`. Every week, 2 weeks or month; a required limit per run; the cost re-estimated before each run (skipped if over the limit or an engine isn't connected); an optional monthly limit across schedules, checked under a lock with runs in progress counted at their limit. Runs while the app is open, or from an hourly Task Scheduler / launchd / cron entry the person turns on. |
| V0-019, V0-020 | Skill execution on pre-fetched data, with output validation | Done: `indexa skills run` and **AI fixes** in the app. Skills are a folder (`skill.yaml` with inputs, fields, output cap and JSON Schema; `instructions.md`), versioned, five built in, your own in the skills folder. Inputs come only from Indexa's fetchers, with evidence IDs; the model gets no tools or web access, the data is fenced off from the instructions (PRD §9.5); at most 20 skills a request; estimate, a yes and a limit first. Replies must match the schema and cite only IDs that were sent, or they're rejected. See [skills.md](skills.md). |
| V0-021 | AI-generated fixes | Done: `indexa fix <site>` and the `seo-remediation` skill: fixes grouped by cause and ordered by impact, steps for the person's platform, code to adapt, how to check each, caveats and decisions left to the person. Never applied automatically. Without a provider, the audit's own recommendations, grouped by rule. |
| V0-029 | Experiment data format | Done: `indexa experiment` and **Citation experiments** in the app. Treatment and control pages, a change log, and dated observations (k of n answers citing the page) from saved visibility runs or by hand, in [`experiment.v1.json`](../src/indexa/schemas/experiment.v1.json). The analysis compares baseline with after per group and page, with 95% intervals, and the treatment's change with the control's. |

Not verified against live APIs yet: every adapter is tested against each provider's documented request and response format (checked 2026-12-20; the skill calls, with a system instruction, no tools and an output cap, on 2026-12-28), but no real key has been used. Perplexity's own API is not used directly: it retired Sonar chat completions on 2026-09-27 for a newer Agent API, so Perplexity goes through OpenRouter for now.

## Known gaps in the audit module

- No JavaScript rendering. Pages are audited as served, which is what most AI crawlers see. Optional Playwright rendering is planned.
- External links aren't checked.
- hreflang annotations are extracted but not yet validated.
- When a redirect and its target fall into the same concurrent batch, the target can be fetched twice. Results are unaffected.

## Decisions made while building phase 1

These resolve open questions in the requirements document. They can be revisited.

- **One Python package** (`src/indexa`) with subpackages for crawler, audit engine, reports and CLI, instead of separate `packages/*` distributions. This means less release overhead for one maintainer, and modules can be split out later without changing imports.
- **The CLI is distributed with pip**, not npm, so the CLI and engine share one language and one implementation (PRD §8.3).
- **AGPL-3.0-or-later** (the FSF's recommended form) rather than AGPL-3.0-only.
- **PageSpeed Insights is opt-in**, because it sends the audited URL to Google.
- **A local app, not a hosted website.** `indexa` serves the interface on 127.0.0.1, like Jupyter. There's no server of ours, no rate limiting and no accounts; users bring their own AI keys or sign-ins. The server answers only requests addressed to `localhost` (DNS rebinding) and requires an `X-Indexa` header on anything that changes state (cross-site requests).
- **The server lives in the Python package** (`src/indexa/server`), not in a separate `apps/api`, so it can import the engine directly and is tested by the same suite.
- **The interface has no checks of its own.** Browser-only tools are limited to generators and previews; anything that inspects a site goes through the server.
- **Keys live in the OS credential store** (`keyring`), never in Indexa's files. The only thing Indexa writes to its settings folder is whether Anthropic uses the `ant` sign-in.
- **No ChatGPT or claude.ai subscription sign-in.** Those subscriptions can't be used by third-party apps; Anthropic's `ant auth login` (Claude Console) and OpenRouter's OAuth are the supported sign-ins.
- **AI coding apps link to Indexa, not the other way round.** Anthropic's terms forbid third-party apps from routing requests through Free, Pro, Max or Ultra plan credentials, and OpenAI and Cursor restrict sharing plan usage similarly, so Indexa doesn't drive `claude -p`, `codex exec` or `cursor-agent` for its own features. Instead those apps use Indexa as an MCP server, inside their own sessions.
- **No component library yet.** Plain Tailwind classes, collected in `apps/web/src/components/ui.tsx`, until the visual design is chosen; shadcn/ui can be added then.
