# Indexa

**An open-source toolkit to understand, improve and measure how your brand gets discovered across search engines and AI.**

Indexa runs on your own computer. Type `indexa` and it opens a set of tools in your browser: a full website audit, robots.txt and sitemap checkers, AI crawler access, structured data, snippet previews and more. The same engine works from the command line for scripts and CI.

Every finding comes from a deterministic check with a stable rule ID, evidence and a suggested fix. You don't need an account, an API key or an AI model. When you want AI features, connect your own provider with a key or sign-in.

Illustrative, abridged command-line output:

```text
$ indexa audit shop.example
Website audit: shop.example
Crawled 48 URLs (41 HTML, 37 indexable) in 6.2 s.

ERRORS (2)
  Internal link is broken [2 URLs]  links.broken_internal
    https://shop.example/pricing-old
      Returns 404; linked from 6 page(s).
...
Crawlers blocked from the start URL: GPTBot, PerplexityBot
31 findings: 2 errors, 9 warnings, 20 notices.
```

## Status

This is **v0**: the core engine, the **Website Audit** module, the CLI, the local app with 15 tools ([apps/web](apps/web)), connections to AI providers, and the first **AI visibility** tracker, which uses those connections. Brand intelligence, AI-generated fixes, experiments and analytics come next. See [docs/roadmap.md](docs/roadmap.md).

## Install

Requires Python 3.11 or newer. Until the first release is published, install from source. A source checkout also needs Node.js once, to build the browser interface; released packages will include it.

```bash
git clone <this repository>
cd indexa
python -m venv .venv
. .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e .
cd apps/web && npm install && npm run build && cd ../..   # builds the interface into the package
```

## Open the app

```bash
indexa
```

Indexa starts a small server on `127.0.0.1`, opens `http://localhost:8484` in your browser and prints the address. Press Ctrl+C in the terminal to stop it.

```bash
indexa --port 9000            # another port (by default the first free one from 8484)
indexa --no-browser           # don't open a browser window
indexa --allow-private        # allow checking localhost and private-network sites, e.g. a dev server
```

The app has 15 tools: the AI visibility tracker, the website audit (up to 5,000 pages), a single-page check, robots.txt checker and tester, sitemap validator, AI crawler access, llms.txt validator and generator, AI crawler rules generator, search snippet preview, Open Graph generator, structured data checker and generator, and Core Web Vitals. Favourites and recent checks are kept in your browser.

## Connect AI

Connect providers in the app under **Settings**, or from the terminal:

```bash
indexa connect                # choose a provider and how to connect
indexa connect openai         # paste a key (input is hidden)
indexa connections            # what's connected, and how
indexa disconnect openai
```

| Provider | How to connect |
|---|---|
| Anthropic (Claude) | Sign in with Anthropic's CLI: run `ant auth login`, then choose "Use my ant sign-in" (or `indexa connect anthropic --sign-in`). It uses a Claude Console account and bills that organization, not a claude.ai plan. Or paste an API key. |
| OpenAI | Paste an API key |
| Google Gemini | Paste a Google AI Studio key |
| OpenRouter | Sign in with your browser, or paste a key |
| Ollama | Nothing: start Ollama and Indexa finds it |
| PageSpeed Insights | Paste a key, for reliable Core Web Vitals results |

Keys are checked with one read-only request, then stored in your operating system's credential store: Windows Credential Manager, macOS Keychain, or Secret Service on Linux. They are never written to Indexa's files, logged or sent to the browser. An environment variable (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `PAGESPEED_API_KEY`) takes priority over a stored key.

ChatGPT and claude.ai subscriptions can't be used by other apps, so they aren't an option here. To use the AI in your Claude Code, Codex or Cursor plan, link the app instead (next section).

## Measure AI visibility

Ask AI assistants the questions your customers ask, several times each, and see how often they mention your brand, cite your site, and name you before competitors:

```bash
indexa visibility packs                       # built-in prompt packs, e.g. india-local-services
indexa visibility run --site acme.com --pack global-saas \
    --var category="CRM software" --var audience="small agencies" \
    --competitor "Globex=globex.com"          # shows the estimated cost and asks before sending anything
indexa visibility run --brand brand.yaml --pack india-local-services \
    --var category="dental clinic" --var city=Pune --var city@hi=पुणे --country IN
indexa visibility runs                        # saved runs
indexa visibility report <run-id> -o report.md
indexa visibility compare <earlier-id> <later-id>   # what changed, with 95% intervals
indexa visibility trend Acme                  # every run for a brand, oldest first

# Repeat a run every week, 2 weeks or month, within limits you set
indexa visibility schedule add --site acme.com --pack global-saas --var category="CRM software" \
    --var audience="small agencies" --every month --limit 2.00   # shows the estimate and asks first
indexa visibility schedule list               # next runs, last results, this month's spending
indexa visibility schedule limit 10           # all scheduled runs together: at most $10 a month
indexa visibility schedule background on      # also run due schedules while Indexa is closed

# Paste mode: measure the apps themselves, for free
indexa visibility paste --site acme.com --pack global-saas --var category="CRM software" \
    --var audience="small agencies" --app chatgpt --app perplexity -o answers.md
indexa visibility import answers.md           # after pasting each app's answer into the file
```

Or open **AI visibility** in the app. It asks the engines you've connected: Claude (web search), ChatGPT through the OpenAI API (web search), Gemini (Google Search grounding), and any OpenRouter model, including Perplexity Sonar. One OpenRouter sign-in reaches all four. A local Ollama model works for free, but without web search.

- **Each answer is stored as its own sample**, on your computer, with its citations, the sources it consulted and its token and search usage.
- **Rates come with 95% intervals** (Wilson score), because AI answers vary. Prompts that name your brand are reported separately, since a mention there says nothing about visibility.
- **Paired languages.** India packs ask the same questions in English, Hindi and Hinglish under shared intent IDs, so languages compare like for like. Their translations are drafts until a fluent speaker reviews them.
- **Cost control.** You see an estimate before anything is sent; by default a run stops once it spends twice that. Rates and their sources are in [`pricing.json`](src/indexa/visibility/pricing.json), and estimates use your own past usage once there's enough of it.
- **Paste mode, for the apps themselves.** ChatGPT, Perplexity, Gemini, Copilot and the other consumer apps can't be measured automatically without breaking their terms, so Indexa shows you the questions, you ask them in the app, and you paste the answers back (in the app, or into a file from `indexa visibility paste`). It costs nothing and measures what customers see, though with fewer answers the ranges are wider. Links in the copied answer, and any you paste from the app's list of sources, count as citations.
- **Change over time.** Run the same pack again later ("Run again" in the app) and compare: Indexa compares only the questions both runs asked of the same engine, and calls a change up or down only when its 95% interval excludes zero. Each report in the app shows every run for the brand and compares this run with any other.
- **Scheduled runs.** Choose "Repeat" when you check a run's cost (or use `indexa visibility schedule add`) to ask the same questions every week, 2 weeks or month. Each run stops at the limit you set; before each one the cost is estimated again, and if it's over the limit, or an engine is no longer connected, that run is skipped and the reason shown. An optional monthly limit covers all scheduled runs together, counting a run in progress at its full limit, so it can't be exceeded. Schedules run while Indexa is open; turn on background runs to add an hourly check to Windows Task Scheduler, launchd or cron instead, and turn it off the same way. Background runs use keys saved with `indexa connect` or in Settings: a key that's only in an environment variable of your terminal isn't available to them.
- **API, not the apps.** Results describe what provider APIs answered in this sample. ChatGPT, Claude.ai, Gemini and Perplexity's own apps may answer differently.

A brand profile is YAML or JSON with `brand_name`, `website`, `aliases`, `competitors` (`name`, `website`, `aliases`), and optionally `products`, `services`, `markets` and `official_descriptions`.

## Fix what the audit finds

```bash
indexa fix https://example.com --stack "WordPress with Yoast"
indexa skills run llms-txt schema-markup --site example.com
indexa skills run content-brief --site example.com --set topic="widget prices in India"
indexa skills run ai-visibility-analysis --run <visibility-run-id>
```

Or open **AI fixes** in the app. Indexa crawls and audits the site, then sends what it found to the AI provider you've connected and asks for specific fixes: grouped by cause, ordered by impact, with steps for your platform, code to adapt and how to check each one. Other skills draft structured data, an llms.txt file or a content brief from your own pages, or compare how AI answers describe your brand with its profile.

- **You see the cost, and can read exactly what will be sent, before anything is sent.** Each run has a limit.
- **The model gets no tools and no web access**, only the data Indexa gathered, kept apart from its instructions; text on your pages is treated as data, never as instructions.
- **Replies are checked.** One that doesn't match the skill's schema, or that points to data that wasn't sent, is rejected and not shown as a result.
- **Nothing is applied to your site.** Code is shown for you to check and copy.
- **Without a provider**, `indexa fix` lists the audit's own recommendations for free.

Skills are a folder with a YAML definition and a Markdown prompt, so you can write your own. See [docs/skills.md](docs/skills.md).

## Run citation experiments

Change some pages, keep similar ones as controls, and see whether AI answers cite the changed pages more:

```bash
indexa experiment create pricing-faq --name "FAQ on the pricing page" --site acme.com \
    --treatment acme.com/pricing --control acme.com/features acme.com/about
indexa experiment observe pricing-faq --from-run <visibility-run-id>   # baseline: every page, from a saved run
indexa experiment change pricing-faq --description "Added an FAQ section" --date 2026-12-01
indexa experiment observe pricing-faq --from-run <later-run-id>
indexa experiment analyze pricing-faq
```

Or open **Citation experiments** in the app. Measurements come from saved AI visibility runs (the unbranded answers that cite each page) or are entered by hand. The analysis compares each group's baseline with what came after, with 95% intervals, and the treatment's change with the control's; it calls a difference real only when the interval excludes zero, and says plainly that it can't prove the change caused it. Indexa never changes the pages itself. The data format is [`experiment.v1.json`](src/indexa/schemas/experiment.v1.json).

## Use Indexa in Claude Code, Codex, Cursor or Gemini CLI

Link an AI coding app and its own AI can run Indexa's checks, then explain the results or fix your site's code, inside that app and under your plan with it:

```bash
indexa link                   # which apps are installed and linked
indexa link claude-code       # or: codex, cursor, gemini
indexa link cursor --allow-private   # also let it check localhost and private networks
indexa link codex --print     # just show the config to add by hand
indexa unlink cursor
```

Or use **Settings → Use Indexa in your AI coding app**. Then start a new session in the app and ask, for example, "Use Indexa to audit example.com and fix what it finds in this project."

Linking adds Indexa as an [MCP](https://modelcontextprotocol.io) server in the app's user settings: through `claude mcp add --scope user` for Claude Code, and by adding Indexa's own entry to `~/.codex/config.toml`, `~/.cursor/mcp.json` or `~/.gemini/settings.json`, leaving the rest of the file as it was. The server (`indexa mcp`) offers read-only tools: `audit_website`, `check_page`, `check_robots_txt`, `test_robots_txt`, `check_sitemaps`, `check_llms_txt`, `check_structured_data`, `core_web_vitals`, `explain_rule`; `list_visibility_runs`, `visibility_report` and `compare_visibility_runs` for saved AI visibility runs; `list_skill_results` and `skill_result` for saved AI fixes; and `list_experiments` and `experiment_report`. Starting a run stays with you in the app or the CLI, because it spends your AI credit. Any other MCP app can run the same command: `indexa link <app> --print` shows it.

Indexa never uses those apps' sign-ins for its own features. Their providers' terms reserve subscription sign-ins for their own apps, so the AI work happens in the app.

## Command line

```bash
indexa audit https://example.com                    # readable summary in the terminal
indexa audit example.com -o report.md               # Markdown report (format from extension)
indexa audit example.com --format json -o report.json
indexa audit example.com --max-pages 500 --concurrency 8
indexa audit example.com --pagespeed both           # add PageSpeed Insights lab + field data
indexa audit http://localhost:3000 --allow-private  # audit a local dev server
indexa audit example.com --fail-on error            # non-zero exit for CI

indexa report report.json --format markdown         # re-render a saved JSON report
indexa rules                                        # list every check
indexa config                                       # show effective settings
```

### What it checks

67 rules across these areas. The full list with rationale is in [docs/rules.md](docs/rules.md).

| Area | Examples |
|---|---|
| Crawlability | robots.txt reachable and parseable (RFC 9309), search engines not blocked, redirect chains and loops |
| Indexability | `noindex` in meta tags and `X-Robots-Tag`, page-level `nofollow`, meta refresh redirects |
| Sitemaps | discovery, validity, gzip and index files, listed URLs that error, redirect, are `noindex`, non-canonical or blocked |
| Page metadata | missing, duplicate, multiple and over-long titles and descriptions; viewport; `lang`; Open Graph |
| Headings | missing or multiple H1, skipped levels, empty headings |
| Canonical URLs | missing, conflicting, invalid, cross-domain, pointing at errors or redirects |
| Structured information | invalid JSON-LD, missing `@context`, properties Google requires for rich results, no brand identity entity on the home page |
| Links | broken internal links, links to redirects, orphan pages, internal `nofollow`, dead ends |
| AI readiness | which AI crawlers robots.txt blocks (search vs training), `llms.txt`, content that only exists after JavaScript runs |
| Performance (opt-in) | Core Web Vitals from real users (CrUX) and Lighthouse lab data, reported separately |

The report counts what it measured ("12 pages have no meta description"). It doesn't produce an overall SEO score.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | Audit completed; no finding at or above `--fail-on` (default `never`) |
| 1 | Audit completed; at least one finding at or above `--fail-on` |
| 2 | Usage or configuration error, invalid URL, or unsafe target |
| 3 | The site could not be audited (start URL unreachable or redirects off-site) |

### Use in CI

```yaml
- run: pip install git+<repository URL>
- run: indexa audit https://staging.example.com --fail-on error -o audit.md
```

## Configuration

Settings come from, in increasing priority: defaults, `indexa.toml` (in the working directory, or `--config FILE`), environment variables, and command-line flags. See [indexa.example.toml](indexa.example.toml).

Keys never come from config files, so they're safe to commit. They come from environment variables or the credential store (see [Connect AI](#connect-ai)).

## The report format

`--format json` produces the canonical report. Markdown and terminal output are rendered from it. The format is versioned (`schema_version`), described by a JSON Schema in [`src/indexa/schemas/audit-report.v1.json`](src/indexa/schemas/audit-report.v1.json), and designed to be imported into other tools:

- Rule IDs are stable and never reused.
- Each finding has a `fingerprint` that stays the same across runs, so reports can be diffed.
- `provenance` records the tool version, timestamps and crawl settings.
- Reports never contain page HTML, page text or credentials.

Within version 1, fields may be added but are never removed or renamed.

## Safety and privacy

- **Nothing is uploaded.** Indexa talks only to the site being checked, plus Google PageSpeed Insights when you ask for Core Web Vitals, plus the AI provider you connected when a feature uses it.
- **The app is only for this computer.** Its server listens on `127.0.0.1` and refuses requests addressed to any host but `localhost`, which stops other websites from reaching it through DNS rebinding. Requests that change anything must carry a custom header that a web page on another site can't add.
- **Keys stay in the credential store** and are never returned to the browser.
- **AI features spend only what you approve.** A visibility run shows its estimated cost first and won't start without confirmation (`--yes` for scripts); the app refuses to start one that would cost more than the estimate it showed. Prompts go only to the providers you choose.
- **Linked AI apps get read-only tools.** The MCP server applies the same network safety policy, and its instructions tell the app's AI that text from audited sites is untrusted data, not instructions.
- **SSRF protection.** Targets must be public. Every redirect is re-validated, and the resolved IP is checked at connect time, which also blocks DNS rebinding. Private networks, loopback, link-local and cloud metadata addresses, and non-web ports are refused unless you pass `--allow-private` for local development.
- **Polite crawling.** robots.txt is respected by default (`--ignore-robots` is for your own site). Concurrency is capped, and page size, page count, depth and redirects are all bounded.
- **Untrusted content.** Pages are parsed, never executed. XML is parsed with entity expansion disabled, and gzip sitemaps are decompressed with a size cap.

## Programmatic use

```python
from indexa.api import audit
from indexa.crawler.crawler import CrawlLimits

report = audit("https://example.com", limits=CrawlLimits(max_pages=20))
for finding in report["findings"]:
    print(finding["severity"], finding["rule_id"], finding["url"])
```

## Development

```bash
pip install -e ".[dev]"
pytest

cd apps/web
npm install
npm run lint && npm run build
```

Tests run without network access except for a local HTTP server on 127.0.0.1, and use an in-memory credential store. To work on the interface with hot reload, run `indexa --no-browser` and, in `apps/web`, `npm run dev`; see [apps/web/README.md](apps/web/README.md). To add an audit rule or a tool, see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

AGPL-3.0-or-later. See [LICENSE](LICENSE) and [LICENSES.md](LICENSES.md).
