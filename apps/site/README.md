# Indexa website

The public site where people copy Indexa's commands: install steps, every command with an option builder, AI coding app setup and prompts, and all the audit checks. It's separate from [`apps/web`](../web), which is the app that `indexa` opens on your own computer.

```bash
npm install
npm run dev        # http://localhost:3100
npm run lint
npm run build      # writes a static site to out/, for any static host
```

It's published at https://indexa-ochre.vercel.app from the Vercel project `indexa`. To publish a new version, run `npx vercel deploy --prod` in this folder. The project's `NEXT_PUBLIC_SITE_URL` setting holds the address, so change it there if the domain changes, then publish again.

To publish it elsewhere, set `NEXT_PUBLIC_SITE_URL` (for example `https://indexa.example`) when building for a real domain. Canonical links, the sitemap, `llms.txt` and share images use it.

## Keeping it in step with the CLI

Options, checks, MCP tools and the app's tool list come from Indexa's own code. After changing any of them, run `npm run sync` and commit `src/data/indexa.json`. It uses the repo's `.venv` and needs Node 22.18 or newer.

What a person writes by hand:

| File | What |
|---|---|
| `src/lib/commands.ts` | Each command's title, summary, starting values, examples and notes. A new command needs an entry here to appear. |
| `src/lib/install.ts` | Install steps for each operating system, and the install prompt |
| `src/lib/site.ts` | The repository address, navigation and site description |

## Look and borrowed components

Black, white and greys, set in Geist; red only marks errors. Visitors can switch to light. The colours are variables at the top of `src/app/globals.css`.

`src/components/vendor/` holds components copied from three MIT-licensed libraries, each with its licence:

| From | Used for |
|---|---|
| [Bencho](https://bencho.dev/) | The dotted icon on the home page (changed to draw Indexa's icon) |
| [Arc](https://uiarc.dev/) | Copy icon and feedback, and the segmented switches |
| [affectUI](https://www.affectui.com/) | The AI tool call cards |

Their notices are served at `/third-party-licenses.txt`. Update `public/third-party-licenses.txt` when adding or removing one.

## Commands

Write `{site}` in a command wherever the visitor's own domain belongs.
