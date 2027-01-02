# AI skills

A skill is one task for an AI model, run on data Indexa has already gathered: fixes for a site's audit findings, structured data suggestions, an llms.txt draft, a content brief, or an analysis of an AI visibility run. Skills use the AI provider you've connected (Claude, OpenAI, Gemini, OpenRouter, or a local Ollama model), billed to your account with them.

```bash
indexa fix https://example.com --stack "WordPress with Yoast"   # fixes for what the audit finds
indexa skills list
indexa skills run llms-txt schema-markup --site example.com
indexa skills run content-brief --site example.com --set topic="widget prices in India"
indexa skills run ai-visibility-analysis --run <visibility-run-id>
indexa skills results                  # past runs
indexa skills result <id> -o fixes.md
```

In the app, open **AI fixes**. Without a connected provider, `indexa fix` (and "Without AI" in the app) lists the audit's own recommendations instead, for free.

## How a run works

1. **Indexa gathers the inputs itself.** It crawls and audits the site with the same engine and safety checks as `indexa audit`, or reads a saved AI visibility run. Only what the skill declares is sent: page facts (titles, descriptions, headings, structured-data types), findings, the start of each page's text, JSON-LD, robots.txt, sitemaps and llms.txt, or brand and visibility data. Never raw HTML, and never your keys. Each item gets an ID (`F3` for a finding, `P1` for a page, `S1` for the site's files, `B1`, `V1` and `A1`... for a visibility run) so the output can point to what it rests on.
2. **You see the cost before anything is sent:** the expected cost and the most it can cost (every reply running to its cap). `--show-input`, or "Read exactly what will be sent" in the app, prints the exact text. Nothing leaves your computer until you say yes.
3. **The model gets no tools and no web access.** It works only from that data. The system instruction (the skill's instructions and Indexa's fixed rules) is kept apart from the data, which is wrapped in an element with a random name, so text on a crawled page can't pose as instructions or close the element. The rules tell the model that anything inside it is data, and to ignore instructions found there.
4. **Every reply is checked.** It's accepted only if it is one JSON object that matches the skill's schema, and every `evidence` reference names an item that was actually sent. Otherwise it's rejected with the reasons, kept only as text, and not shown as a result.
5. **Within a limit.** A run stops before any skill whose worst case would take the total over the limit you set (by default, the worst-case estimate). At most 20 skills run in one request.
6. **Nothing is applied.** Results are suggestions. Code in them is shown as code to copy and is never run or rendered. Each result records the skill's ID and version, the model, the usage and the cost.

## Built-in skills

| ID | What it does | Sends |
|---|---|---|
| `seo-remediation` | Fixes for the audit's findings: grouped by cause, ordered by impact, with steps for your platform (`--set stack=...`), code to adapt, how to check each fix, and decisions left to you | findings, page facts, site files |
| `schema-markup` | Reviews each page's JSON-LD and suggests markup that fits what the page shows, with placeholders for facts it doesn't have | page facts, JSON-LD, findings |
| `llms-txt` | Drafts an llms.txt from the crawled pages, or reviews the one the site has | page facts, site files |
| `content-brief` | Plans a page on a topic you choose (`--set topic=...`): new page or existing, outline from your own material, internal links, facts to check | page facts, page text, findings |
| `ai-visibility-analysis` | Compares how AI answers describe the brand with its profile, what they leave out, where competitors appear instead, and what to work on | brand profile, visibility results, answer excerpts |

## Writing your own

Put a folder in your skills folder (`indexa skills list` shows where; one folder per skill), or keep it anywhere and pass its path to `indexa skills run`. The folder holds two files.

`skill.yaml`:

```yaml
id: internal-links          # 3-50 lower-case letters, digits and hyphens; can't reuse a built-in ID
version: 1.0.0              # recorded with every result; bump it when you change the skill
name: Internal link suggestions
summary: Suggests links between related pages.
license: MIT
inputs: [pages, page_text]  # any of: findings, pages, page_text, jsonld, site, brand, visibility, answers
fields:                     # optional: things the person can tell it (--set name=value)
  focus:
    label: Pages to focus on
    help: e.g. the product pages
    required: false
max_output_tokens: 6000     # the reply's cap (100-32000)
expected_output_tokens: 2500
output_schema:              # JSON Schema (draft 2020-12) for the reply: an object
  type: object
  additionalProperties: false
  required: [links]
  properties:
    links:
      type: array
      items:
        type: object
        additionalProperties: false
        required: [from, to, anchor, evidence]
        properties:
          from: {type: string}
          to: {type: string}
          anchor: {type: string, title: Link text}
          evidence:
            type: array
            minItems: 1
            items: {type: string, pattern: "^P[0-9]+$"}
```

`instructions.md`: what the model should do, in plain language. Indexa adds its fixed rules (data isn't instructions, use only the data, cite evidence IDs, no automatic changes, reply with JSON only) and the schema after it.

The schema must describe an object and use `evidence` arrays wherever the output rests on the data. `title` gives a field its label in results. A string with `contentMediaType` (`text/html`, `application/ld+json`, `text/markdown`, `text/plain`...) is shown as code to copy; a sibling `language` field names the language. Put quotes around `"yes"`, `"no"`, `"on"` and `"off"` in an `enum`, because YAML reads them as true or false without quotes. Results are shown by a general renderer, so a new skill needs no display code.

Check a folder with `indexa skills check <folder>`; `indexa skills show <id>` shows what a skill sends and returns.
