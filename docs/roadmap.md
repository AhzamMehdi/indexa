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
| V0-030 | CLI configuration | Done for auditing; provider settings arrive with phase 2 |
| V0-031 | Documentation | Done for auditing |
| V0-032 | Automated tests | Done for crawler, parsers, rules, reports, CLI and API |

## Web interface (done, placeholder styling)

A free tools hub in `apps/web` (Next.js), laid out like a typical online tools directory: search, categories, favourites and recent checks. It runs on the API in `src/indexa/server`, which reuses the engine's own functions.

| Tool | Runs | Engine |
|---|---|---|
| Website audit, single-page check | API | `audit_async` |
| robots.txt checker, AI crawler access | API | `fetch_robots`, RFC 9309 matcher |
| robots.txt tester | API (no fetch) | RFC 9309 matcher |
| Sitemap validator | API | `load_sitemaps` |
| llms.txt validator | API | `llms_txt_problems` |
| Structured data checker | API | `missing_required_properties` |
| Core Web Vitals | API | PageSpeed Insights (needs `PAGESPEED_API_KEY` for a reliable quota) |
| llms.txt generator, AI crawler rules, snippet preview, Open Graph, structured data generator | Browser | none |

Still to do: final name and visual design, accounts and saved reports (V1), a shared rate-limit store for running more than one API process, and an end-to-end browser test suite.

## Phase 2: intelligence engine (next)

| ID | Requirement |
|---|---|
| V0-022 | Provider abstraction with capability profiles (answers, grounding, citations, location, model IDs) |
| V0-023 | Repeated AI sampling, each sample stored independently |
| V0-024 | Citation extraction (URLs and domains) |
| V0-025 | Brand name and alias matching |
| V0-026 | Brand representation compared with a user-supplied brand profile |
| V0-027 | Prompt pack loader (YAML, validated) |
| V0-028 | Paired-language prompts sharing intent IDs (English / Hindi / Hinglish) |
| V0-019, V0-020 | Skill execution on pre-fetched data, with output validation |
| V0-021 | AI-generated fixes. Each audit rule already includes a deterministic recommendation. |
| V0-029 | Experiment data format |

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
- **The API lives in the Python package** (`src/indexa/server`, `indexa serve`), not in a separate `apps/api`, so it can import the engine directly and is tested by the same suite.
- **The web app has no checks of its own.** Browser-only tools are limited to generators and previews; anything that inspects a site goes through the API.
- **No component library yet.** Plain Tailwind classes, collected in `apps/web/src/components/ui.tsx`, until the visual design is chosen; shadcn/ui can be added then.
