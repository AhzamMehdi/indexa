// Copies the static export (out/) into the Python package, where `indexa` serves it.
import { cpSync, existsSync, rmSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const source = resolve(here, "../out");
const target = resolve(here, "../../../src/indexa/ui/static");

if (!existsSync(resolve(source, "index.html"))) {
  console.error(`No static export found at ${source}. Run \`npm run build\`.`);
  process.exit(1);
}
rmSync(target, { recursive: true, force: true });
cpSync(source, target, { recursive: true });
console.log(`Copied the interface to ${target}`);
