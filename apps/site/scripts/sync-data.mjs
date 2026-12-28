// Refreshes src/data/indexa.json from Indexa's own code, so the site's options,
// checks and tool list always match the CLI. Run `npm run sync` after changing
// a command, a rule, an MCP tool or the app's tool list, and commit the result.
//
// Uses the repo's .venv, or the Python named in INDEXA_PYTHON. Needs Node 22.18+.
import { execFileSync } from "node:child_process";
import { existsSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const repo = resolve(here, "../../..");
const python =
  process.env.INDEXA_PYTHON ??
  [".venv/Scripts/python.exe", ".venv/bin/python"].map((p) => resolve(repo, p)).find(existsSync);
if (!python) {
  console.error("No Python found. Create the repo's .venv, or set INDEXA_PYTHON.");
  process.exit(1);
}

const data = JSON.parse(
  execFileSync(python, [resolve(here, "dump.py")], {
    encoding: "utf8",
    env: { ...process.env, PYTHONUTF8: "1" },
  }),
);

const toolsFile = process.env.INDEXA_TOOLS_TS ?? resolve(repo, "apps/web/src/lib/tools.ts");
const { TOOLS, CATEGORIES } = await import(pathToFileURL(toolsFile).href);
data.appTools = TOOLS.map(({ name, summary, category }) => ({ name, summary, category }));
data.appCategories = CATEGORIES.map(({ id, name }) => ({ id, name }));

writeFileSync(resolve(here, "../src/data/indexa.json"), JSON.stringify(data, null, 1) + "\n");
console.log(
  `Synced Indexa ${data.version}: ${Object.keys(data.commands).length} commands, ` +
    `${data.rules.length} checks, ${data.mcpTools.length} MCP tools, ${data.appTools.length} app tools.`,
);
