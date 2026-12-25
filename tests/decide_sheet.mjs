// The schema's own example sheet, and the page that build.py makes of it.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const SKILL = fileURLToPath(new URL("../.claude/skills/decide/", import.meta.url));
const SCHEMA = readFileSync(join(SKILL, "references/schema.md"), "utf8");
export const SHEET = JSON.parse(SCHEMA.split("## Minimal example")[1].match(/```json\n([\s\S]*?)\n```/)[1]);

export function build(edit) {
  const sheet = structuredClone(SHEET);
  if (edit) edit(sheet.decisions);
  const dir = mkdtempSync(join(tmpdir(), "decide-"));
  try {
    writeFileSync(join(dir, "sheet.json"), JSON.stringify(sheet));
    execFileSync("python3", ["-I", join(SKILL, "scripts/build.py"), join(dir, "sheet.json")]);
    return readFileSync(join(dir, "sheet.html"), "utf8");
  } finally {
    rmSync(dir, { recursive: true });
  }
}
