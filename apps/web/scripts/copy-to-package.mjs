// Copies the static export (out/) into the Python package, where `indexa` serves it.
import { cpSync, existsSync, readdirSync, renameSync, rmSync } from "node:fs";
import { dirname, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const source = resolve(here, "../out");
const target = resolve(here, "../../../src/indexa/ui/static");

/**
 * On Windows, Next 16's export writes the router's prefetch files as
 * `__next.tools\\__PAGE__.txt` instead of `__next.tools.__PAGE__.txt` (it only
 * replaces "/" in the name), so the browser gets a 404 for each. Rename them to
 * what it asks for. Elsewhere there are no such folders and this does nothing.
 */
function flattenPrefetchFiles(folder) {
  for (const entry of readdirSync(folder, { withFileTypes: true })) {
    if (!entry.isDirectory()) continue;
    const path = join(folder, entry.name);
    if (!entry.name.startsWith("__next.")) {
      flattenPrefetchFiles(path);
      continue;
    }
    for (const file of readdirSync(path, { recursive: true, withFileTypes: true })) {
      if (!file.isFile()) continue;
      const from = join(file.parentPath, file.name);
      renameSync(from, join(folder, relative(folder, from).split(sep).join(".")));
    }
    rmSync(path, { recursive: true });
  }
}

if (!existsSync(resolve(source, "index.html"))) {
  console.error(`No static export found at ${source}. Run \`npm run build\`.`);
  process.exit(1);
}
rmSync(target, { recursive: true, force: true });
cpSync(source, target, { recursive: true });
flattenPrefetchFiles(target);
console.log(`Copied the interface to ${target}`);
