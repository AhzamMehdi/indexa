# Indexa website

The public site where people copy Indexa's commands: install steps, every command with an option builder, AI coding app setup and prompts, and all the audit checks. It's separate from [`apps/web`](../web), which is the app that `indexa` opens on your own computer.

```bash
npm install
npm run dev        # http://localhost:3100
npm run lint
npm run build      # writes a static site to out/, for any static host
```

Set `NEXT_PUBLIC_SITE_URL` (for example `https://indexa.example`) when building for a real domain. Canonical links, the sitemap, `llms.txt` and share images use it.

## Keeping it in step with the CLI

Options, checks, MCP tools and the app's tool list come from Indexa's own code. After changing any of them, run `npm run sync` and commit `src/data/indexa.json`. It uses the repo's `.venv` and needs Node 22.18 or newer.

What a person writes by hand:

| File | What |
|---|---|
| `src/lib/commands.ts` | Each command's title, summary, starting values, examples and notes. A new command needs an entry here to appear. |
| `src/lib/install.ts` | Install steps for each operating system, and the install prompt |
| `src/lib/site.ts` | The repository address, navigation and site description |

Write `{site}` in a command wherever the visitor's own domain belongs.
