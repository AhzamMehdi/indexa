# Indexa interface

The browser interface that `indexa` opens: a hub of SEO and AI-visibility tools built on the Indexa engine. It's a Next.js 16 app (App Router, Tailwind 4) built as a static export and served by Indexa's local server, next to its API. Every check runs in the Python engine, so this app contains no audit logic of its own. The styling is a deliberately plain placeholder.

## Build

```bash
npm install
npm run build      # static export to out/, then copied to ../../src/indexa/ui/static
```

Restart `indexa` to serve the new build.

## Develop with hot reload

```bash
# terminal 1, from the repository root
indexa --no-browser          # server on http://localhost:8484

# terminal 2
cd apps/web
npm run dev                  # interface on http://localhost:3000
```

In development, `next.config.ts` proxies `/api/*` to `INDEXA_API_URL` (default `http://localhost:8484`). Copy `.env.example` to `.env.local` to change it.

The OpenRouter sign-in returns to the Indexa server, not the dev server, so test it against a build.

## Where things live

| Path | What |
|---|---|
| `src/lib/tools.ts` | The tool catalogue: names, categories and privacy labels |
| `src/components/tools/` | One component per tool, registered in `index.tsx` |
| `src/components/Settings.tsx` | AI provider and service connections |
| `src/components/ui.tsx` | Shared building blocks and class names. Restyle here first. |
| `src/lib/api.ts` | Calls to the local server, with the `X-Indexa` header it requires |
| `src/lib/storage.ts` | Favourites and recent checks, kept in `localStorage` |
| `scripts/copy-to-package.mjs` | Copies the build into the Python package |

To add a tool, see [CONTRIBUTING.md](../../CONTRIBUTING.md#adding-a-tool-to-the-app).
