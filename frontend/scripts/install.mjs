// Copies the finished pages to data/frontend, where Python looks for them
import { cp, mkdir, readdir, rm } from "node:fs/promises";
import { join } from "node:path";

const from = join(import.meta.dirname, "..", "out");
const to = process.env.BOOKBAG_FRONTEND ?? join(import.meta.dirname, "..", "..", "data", "frontend");

await rm(to, { recursive: true, force: true });
await mkdir(to, { recursive: true });
// Next.js also writes .txt files, for links that load only part of a page. Bookbag loads whole pages instead
for (const name of await readdir(from)) {
  if (name === "_next" || (name.endsWith(".html") && !name.startsWith("_"))) {
    await cp(join(from, name), join(to, name), { recursive: true });
  }
}
console.log(`Installed in ${to}: ${(await readdir(to)).join(", ")}`);
