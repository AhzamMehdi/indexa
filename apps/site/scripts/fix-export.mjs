// Next 16.5 on Windows exports its prefetch files as `__next.install/__PAGE__.txt`, but the
// browser asks for `__next.install.__PAGE__.txt`. Rename them. On other systems this finds nothing.
import { readdirSync, renameSync, rmdirSync } from "node:fs";
import { join } from "node:path";

// Inner folders first: a/b/c.txt becomes a/b.c.txt, then a.b.c.txt.
function flatten(dir, inside = false) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (!entry.isDirectory()) continue;
    const path = join(dir, entry.name);
    const here = inside || entry.name.startsWith("__next.");
    flatten(path, here);
    if (!here) continue;
    for (const child of readdirSync(path)) renameSync(join(path, child), `${path}.${child}`);
    rmdirSync(path);
  }
}

flatten("out");
