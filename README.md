# indexa

**An open-source toolkit to understand, improve and measure how your brand gets discovered across search engines and AI.**

> `indexa` is a working name. The final project and package name is still open.

indexa crawls a website and reports what stops search engines and AI systems from finding, reading and describing it correctly. Every finding comes from a deterministic check with a stable rule ID, evidence and a suggested fix. You don't need an account, an API key or an AI model to use it.

Illustrative, abridged output:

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

This is **v0, phase 1**: the core engine, the **Website Audit** module, the CLI, and a free web tools hub built on the same engine ([apps/web](apps/web)). AI visibility tracking, brand intelligence, AI-generated fixes, experiments and analytics are planned next. See [docs/roadmap.md](docs/roadmap.md).

## Install

Requires Python 3.11 or newer. Until the first release is published, install from source:

```bash
git clone <this repository>
cd indexa
python -m venv .venv
. .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e .              # CLI only
pip install -e ".[web]"       # CLI plus the API server behind the web interface
```

## Usage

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

## Web interface

[apps/web](apps/web) is a free, no-sign-up hub of 14 tools: the full website audit, a single-page check, robots.txt checker and tester, sitemap validator, AI crawler access, llms.txt validator and generator, AI crawler rules generator, search snippet preview, Open Graph generator, structured data checker and generator, and Core Web Vitals. Tools that check a live URL call the API; generators run entirely in the browser. Favourites and recent checks stay in the browser's local storage.

```bash
indexa serve                       # API on http://127.0.0.1:8000
cd apps/web && npm install && npm run dev   # site on http://localhost:3000
```

The API (`indexa serve`) wraps the same engine functions as the CLI. It always uses the strict network policy, which can't be relaxed, and it stores nothing. Anonymous use is capped and rate-limited per client address:

| Variable | Default | Meaning |
|---|---|---|
| `INDEXA_MAX_PAGES` | 20 | Page cap for a web audit |
| `INDEXA_AUDITS_PER_HOUR` | 10 | Audits and PageSpeed runs per client per hour |
| `INDEXA_TOOLS_PER_HOUR` | 120 | Other tool calls per client per hour |
| `INDEXA_MAX_CONCURRENT_AUDITS` | 4 | Audits running at once, server-wide |
| `INDEXA_AUDIT_TIMEOUT` | 90 | Seconds before an audit is abandoned |
| `INDEXA_TRUST_PROXY` | 0 | Number of reverse proxies in front of the API (see below) |
| `INDEXA_CORS_ORIGINS` | none | Comma-separated origins allowed to call the API from a browser |
| `PAGESPEED_API_KEY` | none | Enables the Core Web Vitals tool with your own quota |

### Deploying

Put one reverse proxy in front of both processes. It serves HTTPS and sends `/api/` straight to the API, not through Next.js. For example, with Caddy:

```caddyfile
tools.example.com {
    handle /api/* {
        reverse_proxy 127.0.0.1:8000
    }
    handle {
        reverse_proxy 127.0.0.1:3000
    }
}
```

Then:

- Run the API with `INDEXA_TRUST_PROXY=1`, so rate limits apply to the address your proxy saw.
- Build the site with `SITE_URL=https://tools.example.com`, which is used for canonical URLs and the sitemap.

Don't send production API traffic through the Next.js `/api` rewrite. It passes a client's own `X-Forwarded-For` header through unchanged and doesn't add the real address. Through that path, all visitors appear to come from the Next.js server and share one rate limit; with `INDEXA_TRUST_PROXY` set, each visitor could pick their own. The rate limiter keeps counts in memory, so run a single API process, or put a shared limit in your proxy.

## Configuration

Settings come from, in increasing priority: defaults, `indexa.toml` (in the working directory, or `--config FILE`), environment variables, and command-line flags. See [indexa.example.toml](indexa.example.toml).

Secrets are read **only** from environment variables, so config files are safe to commit:

| Variable | Used for |
|---|---|
| `PAGESPEED_API_KEY` | PageSpeed Insights. Optional, but the keyless quota is shared and often exhausted. |

## The report format

`--format json` produces the canonical report. Markdown and terminal output are rendered from it. The format is versioned (`schema_version`), described by a JSON Schema in [`src/indexa/schemas/audit-report.v1.json`](src/indexa/schemas/audit-report.v1.json), and designed to be imported into other tools:

- Rule IDs are stable and never reused.
- Each finding has a `fingerprint` that stays the same across runs, so reports can be diffed.
- `provenance` records the tool version, timestamps and crawl settings.
- Reports never contain page HTML, page text or credentials.

Within version 1, fields may be added but are never removed or renamed.

## Safety and privacy

- **Nothing is uploaded.** The CLI talks only to the site being audited, plus Google PageSpeed Insights if you pass `--pagespeed`.
- **The web API keeps nothing.** Reports go back to the browser and aren't stored. The API can't be configured to reach private addresses.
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

Tests run without network access except for a local HTTP server on 127.0.0.1. To add an audit rule or a web tool, see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

AGPL-3.0-or-later. See [LICENSE](LICENSE) and [LICENSES.md](LICENSES.md).
