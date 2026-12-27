# Contributing

Thanks for helping. The most useful contributions right now are **audit rules**, **test fixtures from real-world sites**, and **bug reports with a URL that reproduces them**.

## Set up

```bash
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

## Adding an audit rule

Rules live in `src/indexa/audit/rules/`, one module per category. A rule is a function that receives an `AuditContext` and yields `Issue`s:

```python
from indexa.audit.models import Issue
from indexa.audit.registry import rule


@rule(
    id="metadata.title.missing",          # stable, dotted, lower-case; never rename or reuse
    title="Page has no title",            # short, no trailing full stop
    category="metadata",                  # one of CATEGORIES in audit/models.py
    severity="error",                     # error | warning | notice
    description="What is checked and why it matters.",
    recommendation="What to change.",
    references=("https://link-to-primary-documentation",),
)
def _(ctx):
    for page in ctx.html_pages():
        if not any(page.data.titles):
            yield Issue("No non-empty <title> element.", url=page.url, evidence={})
```

Every rule must:

1. **Be backed by evidence.** Cite primary documentation (a standard, or the search engine's own docs) in `references`. Where a threshold is a guideline rather than a rule (such as title length), say so in the description.
2. **Measure, not score.** Messages state what was observed ("Title is 72 characters"), not judgements or invented scores.
3. **Avoid false positives.** Only flag what the crawl can actually prove. For example, `links.orphan` is skipped when the crawl was truncated.
4. **Include tests.** Add a case to `tests/test_rules.py` that triggers the rule, and check that `test_clean_site_has_no_findings` still passes.
5. **Regenerate the docs.** Run `indexa rules --format markdown > docs/rules.md`. A test fails if it is out of date.

Evidence goes in `evidence` as small JSON values. Never put page HTML or body text in a finding.

## Adding a tool to the app

The interface in `apps/web` presents results; it never re-implements checks (PRD §8.3).

1. **Logic goes in the engine.** If the tool checks a live URL, put the check in `src/indexa/toolkit.py` and expose it twice: as a `POST /api/tools/<name>` endpoint in `src/indexa/server/app.py`, and as a read-only tool in `src/indexa/mcp_server.py` for linked AI apps. Validate URLs with `target()` in each, which applies the network safety policy. Add tests to `tests/test_server.py` and `tests/test_mcp.py`. Keep MCP output compact: summaries and evidence, never whole pages. Generators that only transform what the user types can run entirely in the browser.
2. **Register the tool** in `apps/web/src/lib/tools.ts` with a slug, name, one-line summary, category and an honest `runsIn` privacy label:
   - `live`: Indexa fetches a URL.
   - `api`: Indexa checks pasted input and fetches nothing.
   - `browser`: nothing leaves the page.
3. **Write the component** in `apps/web/src/components/tools/` and add it to the map in `index.tsx`. For URL tools, use `UrlForm`, `useRun` and `addRecent` from `shared.tsx`, so `?url=` links and recent checks work. Call the server with `api()` from `src/lib/api.ts`, which adds the `X-Indexa` header the server requires.
4. **Check it:** run `npm run lint && npm run build`. The build copies the interface into `src/indexa/ui/static`, so restarting `indexa` serves it.

## Adding an AI provider

Providers are listed in `src/indexa/ai/providers.py`. Add a cheap, read-only credential check to `src/indexa/ai/verify.py` (for Anthropic, use the official `anthropic` SDK). Keys are only ever handled through `src/indexa/ai/credentials.py`: never log them, put them in error messages, or return them from an endpoint. Add tests to `tests/test_connections.py`; they run against an in-memory credential store.

## Adding a prompt pack

Packs are YAML files in `src/indexa/prompt_packs/<region>/`, licensed CC BY 4.0; the format is described in `src/indexa/visibility/packs.py` and the guidance in `src/indexa/prompt_packs/README.md`. Most prompts should not name the brand. Paired languages share intent IDs, and a translation stays `review: {status: draft}` until a fluent speaker has checked it. `tests/test_visibility.py` validates every built-in pack.

## Adding an AI visibility engine

An engine is a subclass of `Engine` in `src/indexa/visibility/engines.py`: it sends one prompt using the provider's documented API and returns an `Answer` (text, cited sources, consulted sources, queries, token and search usage). Raise `EngineError` with `fatal=True` for errors that would repeat (bad key, unknown model, no credit) and `retryable=True` for ones that may pass (rate limits, server errors); never put the key in a message. Add its prices, with sources, to `pricing.json`. Test it against recorded-format responses with `httpx.MockTransport` (the Anthropic SDK uses `httpx2`).

## Data files

`src/indexa/data/ai_crawlers.py` lists AI crawler tokens and what their operators document them for, and `src/indexa/visibility/pricing.json` lists AI prices. When you update either, link the provider's documentation in your pull request description and update the `checked` date.

## Pull requests

- Keep each pull request to one change.
- Don't include credentials, API keys or real users' data in code, fixtures or issues.
- Contributions are accepted under the licence of the component they touch (see `LICENSES.md`).
