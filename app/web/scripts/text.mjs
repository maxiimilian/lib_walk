// src/text.yaml (every user-facing text of the UI) -> src/text.gen.ts, a typed constant: a wrong key fails tsc.
// Run by `npm run dev`, `npm run build`, and `npm run typecheck`; the dev server reruns it when the YAML changes.
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { parse } from "yaml";

const SRC = fileURLToPath(new URL("../src/text.yaml", import.meta.url));
const OUT = fileURLToPath(new URL("../src/text.gen.ts", import.meta.url));

export function generate() {
  const text = parse(readFileSync(SRC, "utf8"));
  const body = `// Generated from text.yaml by scripts/text.mjs; edit the YAML.\nexport const T = ${JSON.stringify(text, null, 2)} as const;\n`;
  writeFileSync(OUT, body);
}

export const textSource = SRC;

if (process.argv[1] === fileURLToPath(import.meta.url)) generate();
