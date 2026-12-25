// The decide page's own behavior, run in a DOM. The builder is covered by
// test_decide_build.py. Needs jsdom:
//   npm install --no-save jsdom@26.1.0 && node --test tests/decide_page.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";
import { JSDOM, VirtualConsole } from "jsdom";
import { SHEET, build } from "./decide_sheet.mjs";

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

test("a message stays until the next change", () => {
  const page = open(build());
  page.type("#restore-input", "half a block");
  assert.match(page.$("#toast").textContent, /isn't a whole block/);
  page.$("#pick-session-store").click();
  assert.equal(page.$("#toast").textContent, "");
});

test("clearing the answers asks first and never loses the focus", () => {
  const page = open(build());
  const button = (words) => [...page.$("#clear-row").querySelectorAll("button")].find((b) => b.textContent === words);
  const focused = () => page.$("#clear-row").ownerDocument.activeElement.textContent;
  page.$("#pick-session-store").click();
  button("Clear answers").click();
  assert.equal(focused(), "Cancel");
  button("Cancel").click();
  assert.equal(focused(), "Clear answers");
  assert.equal(page.answers()[0].status, "decided");
  button("Clear answers").click();
  button("Clear").click();
  assert.equal(focused(), "Clear answers");
  assert.equal(page.answers()[0].status, "open");
});
