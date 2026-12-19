# indexa web

The free web interface: a hub of SEO and AI-visibility tools built on the indexa engine. It's a Next.js 16 app (App Router, Cache Components, Tailwind 4). Every check runs in the Python API (`indexa serve`), so the web app contains no audit logic of its own. The styling is a deliberately plain placeholder.

## Run locally

```bash
# terminal 1, from the repository root
pip install -e ".[web]"
indexa serve                 # API on http://127.0.0.1:8000

# terminal 2
cd apps/web
npm install
npm run dev                    # site on http://localhost:3000
```

In development, `next.config.ts` rewrites `/api/*` to the API, so the browser only ever talks to one origin.

## Configuration

Copy `.env.example` to `.env.local`. Both values are read at build time:

| Variable | Default | Used for |
|---|---|---|
| `SITE_URL` | `http://localhost:3000` | Canonical URLs, sitemap, robots.txt, llms.txt and social cards |
| `INDEXA_API_URL` | `http://127.0.0.1:8000` | Where `/api/*` is rewritten to |

## Where things live

| Path | What |
|---|---|
| `src/lib/tools.ts` | The tool catalogue: names, categories and privacy labels |
| `src/components/tools/` | One component per tool, registered in `index.tsx` |
| `src/components/ui.tsx` | Shared building blocks and class names. Restyle here first. |
| `src/app/` | Home, `/tools`, `/tools/[slug]`, `/about`, plus `robots.ts`, `sitemap.ts`, `llms.txt` and the social image |
| `src/proxy.ts` | Returns a real 404 for unknown `/tools/<slug>` URLs |
| `src/lib/storage.ts` | Favourites and recent checks, kept in `localStorage` |

To add a tool, see [CONTRIBUTING.md](../../CONTRIBUTING.md#adding-a-web-tool).
