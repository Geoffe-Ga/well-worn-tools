// The decide page's own behavior, run in a DOM. The builder is covered by
// test_decide_build.py. Needs jsdom:
//   npm install --no-save jsdom@26.1.0 && node --test tests/decide_page.test.mjs
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { JSDOM, VirtualConsole } from "jsdom";

const SKILL = fileURLToPath(new URL("../.claude/skills/decide/", import.meta.url));
const SCHEMA = readFileSync(join(SKILL, "references/schema.md"), "utf8");
const SHEET = JSON.parse(SCHEMA.split("## Minimal example")[1].match(/```json\n([\s\S]*?)\n```/)[1]);

function build() {
  const dir = mkdtempSync(join(tmpdir(), "decide-"));
  try {
    writeFileSync(join(dir, "sheet.json"), JSON.stringify(SHEET));
    execFileSync("python3", ["-I", join(SKILL, "scripts/build.py"), join(dir, "sheet.json")]);
    return readFileSync(join(dir, "sheet.html"), "utf8");
  } finally {
    rmSync(dir, { recursive: true });
  }
}

function open(html) {
  const errors = [];
  const virtualConsole = new VirtualConsole().on("jsdomError", (e) => errors.push(e));
  const { window } = new JSDOM(html, { url: "https://sheets.example/", runScripts: "dangerously", virtualConsole });
  assert.deepEqual(errors, []);
  const $ = (selector) => window.document.querySelector(selector);
  return {
    $,
    block: () => $("#export").value,
    type(selector, value) {
      $(selector).value = value;
      $(selector).dispatchEvent(new window.Event("input"));
    },
  };
}

test("a copied block brings every answer back, even a note that holds a code fence", () => {
  const html = build();
  const first = open(html);
  const note = 'Keep this:\n```json\n{"ttl": 60}\n```\nand "quotes" too';
  first.$("#opt-session-store-postgres").click();
  first.type("#notes-session-store", note);

  const second = open(html);
  second.type("#restore-input", first.block());
  assert.equal(second.$("#opt-session-store-postgres").checked, true);
  assert.equal(second.$("#notes-session-store").value, note);
  assert.equal(second.block(), first.block());
});

test("saved answers with no list around them come back too", () => {
  const html = build();
  const page = open(html);
  const answers = [{ id: "session-store", status: "decided", choice: ["redis"], other: "", notes: "n" }];
  page.type("#restore-input", JSON.stringify({ sheet: SHEET.id, answers }));
  assert.equal(page.$("#opt-session-store-redis").checked, true);
});
