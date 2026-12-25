// The skill's own example sheet, and the page that build.py makes of it.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const SKILL = fileURLToPath(new URL("../.claude/skills/scope-slider/", import.meta.url));
export const EXAMPLE = JSON.parse(readFileSync(join(SKILL, "references/example-sheet.json"), "utf8"));

export function build(edit) {
  const sheet = structuredClone(EXAMPLE);
  if (edit) edit(sheet);
  const dir = mkdtempSync(join(tmpdir(), "scope-slider-"));
  try {
    writeFileSync(join(dir, "sheet.json"), JSON.stringify(sheet));
    execFileSync("python3", ["-I", join(SKILL, "scripts/build.py"), join(dir, "sheet.json")]);
    return readFileSync(join(dir, "sheet.html"), "utf8");
  } finally {
    rmSync(dir, { recursive: true });
  }
}
