// The clicklist skill's own example, and the page that its script makes of it.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const SKILL = fileURLToPath(new URL("../.claude/skills/clicklist/", import.meta.url));
export const EXAMPLE = JSON.parse(readFileSync(join(SKILL, "references/example-spec.json"), "utf8"));

// The real build wants a link check first, which has no place in a test of the page.
const RENDER = `
import json, sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
from clicklist_kit import render, spec
folder = Path(sys.argv[2])
given = json.loads((folder / "given.json").read_text(encoding="utf-8"))
spec.validate(given["spec"])
report = {"checked_at": "2026-12-28T10:00:00+00:00", "results": [{"verdict": "ok"}, {"verdict": "signin"}]}
page = render.render(given["spec"], report, given["state"])
(folder / "page.html").write_text(page, encoding="utf-8")
`;

export function build(edit, state = null) {
  const spec = structuredClone(EXAMPLE);
  if (edit) edit(spec);
  const dir = mkdtempSync(join(tmpdir(), "clicklist-"));
  try {
    writeFileSync(join(dir, "given.json"), JSON.stringify({ spec, state }));
    execFileSync("python3", ["-I", "-c", RENDER, join(SKILL, "scripts"), dir]);
    return readFileSync(join(dir, "page.html"), "utf8");
  } finally {
    rmSync(dir, { recursive: true });
  }
}
