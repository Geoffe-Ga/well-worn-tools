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

function build(edit) {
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

function open(html) {
  const errors = [];
  const virtualConsole = new VirtualConsole().on("jsdomError", (e) => errors.push(e));
  const { window } = new JSDOM(html, { url: "https://sheets.example/", runScripts: "dangerously", virtualConsole });
  assert.deepEqual(errors, []);
  const $ = (selector) => window.document.querySelector(selector);
  return {
    $,
    block: () => $("#export").value,
    answers: () => JSON.parse($("#export").value.match(/^```json\n([\s\S]*?)\n```$/m)[1]).answers,
    pressed: (id) => $(id).getAttribute("aria-pressed") === "true",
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

test("every card has the same two buttons above its options", () => {
  const page = open(build((decisions) => decisions.push({ ...decisions[0], id: "second", title: "Second", multi: true })));
  const layouts = [...page.$("#decisions").querySelectorAll("article")].map((card) =>
    [...card.querySelectorAll("button, input[type=radio], input[type=checkbox]")].map((el) => el.textContent || el.value));
  assert.deepEqual(layouts[0], ["Use your pick", "Ask me later", "postgres", "redis", "__other"]);
  assert.deepEqual(layouts[1], layouts[0]);
});

test("Use your pick chooses the pick, and pressing it again takes that back", () => {
  const page = open(build());
  page.$("#opt-session-store-redis").click();
  page.$("#pick-session-store").click();
  assert.equal(page.$("#opt-session-store-postgres").checked, true);
  assert.equal(page.$("#opt-session-store-redis").checked, false);
  assert.equal(page.pressed("#pick-session-store"), true);
  assert.deepEqual(page.answers(), [
    { id: "session-store", status: "decided", choice: ["postgres"], other: "", notes: "" },
  ]);

  page.$("#pick-session-store").click();
  assert.equal(page.pressed("#pick-session-store"), false);
  assert.equal(page.$("#opt-session-store-postgres").checked, false);
  assert.equal(page.answers()[0].status, "open");
});

test("Use your pick chooses every pick when a question has several", () => {
  const page = open(build(([d]) => Object.assign(d, { multi: true, recommended: ["redis", "postgres"] })));
  page.$("#pick-session-store").click();
  assert.deepEqual(page.answers()[0].choice, ["redis", "postgres"]);
  page.$("#opt-session-store-redis").click();
  assert.equal(page.pressed("#pick-session-store"), false);
  assert.deepEqual(page.answers()[0].choice, ["postgres"]);
});

test("Ask me later goes with the pick for now and isn't settled", () => {
  for (const multi of [false, true]) {
    const page = open(build(([d]) => Object.assign(d, { multi })));
    page.$("#opt-session-store-redis").click();
    page.$("#later-session-store").click();
    assert.equal(page.$("#opt-session-store-redis").checked, false);
    assert.equal(page.pressed("#later-session-store"), true);
    assert.equal(page.$("#chip-session-store").textContent, "Ask me later");
    assert.match(page.$("#hint-session-store").textContent, /asks you again before the first issue that signs someone in\.$/);
    assert.match(page.block(), /\(`session-store`\): Ask me later \(Postgres table for now\)$/m);
    assert.deepEqual(page.answers(), [
      { id: "session-store", status: "deferred", choice: ["__defer"], other: "", notes: "", for_now: ["postgres"] },
    ]);

    page.$("#opt-session-store-redis").click();
    assert.equal(page.pressed("#later-session-store"), false);
    assert.deepEqual(page.answers()[0].choice, ["redis"]);
  }
});

test("typing another approach chooses it", () => {
  const page = open(build());
  page.$("#later-session-store").click();
  page.type("#other-session-store", "A signed cookie");
  assert.equal(page.$("#opt-session-store-__other").checked, true);
  assert.equal(page.pressed("#later-session-store"), false);
  assert.equal(page.answers()[0].status, "decided");
});
