// The clicklist page's own behavior, run in a DOM. The script that builds it is covered by
// test_clicklist_cli.py. Needs jsdom:
//   npm install --no-save jsdom@26.1.0 && node --test tests/clicklist_page.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";
import { JSDOM, VirtualConsole } from "jsdom";
import { EXAMPLE, build } from "./clicklist_sheet.mjs";

const KEY = "clicklist:" + EXAMPLE.slug;
const progress = (more) => ({ artifact: "clicklist", slug: EXAMPLE.slug, steps: {}, notes: {}, comments: "", ...more });

function open(html, { draft, clipboard, execCommand, noStorage } = {}) {
  const errors = [];
  const virtualConsole = new VirtualConsole().on("jsdomError", (e) => errors.push(e));
  const { window } = new JSDOM(html, {
    url: "https://sheets.example/",
    runScripts: "dangerously",
    virtualConsole,
    beforeParse(w) {
      if (draft) w.localStorage.setItem(KEY, typeof draft === "string" ? draft : JSON.stringify(draft));
      if (noStorage) Object.defineProperty(w, "localStorage", { get() { throw new Error("blocked"); } });
      if (clipboard) Object.defineProperty(w.navigator, "clipboard", { value: clipboard });
      w.document.execCommand = execCommand ?? (() => false);
      w.Element.prototype.scrollIntoView = () => {};
      w.setTimeout = () => 0;
    },
  });
  assert.deepEqual(errors, []);
  const $ = (selector) => window.document.querySelector(selector);
  const send = (field, type) => field.dispatchEvent(new window.Event(type, { bubbles: true }));
  return {
    $,
    window,
    text: (selector) => $(selector).textContent,
    kept: () => JSON.parse(window.localStorage.getItem(KEY)),
    tick: (id) => $(`#cb-${id}`).click(),
    pick(id, status) { $(`#step-${id} select`).value = status; send($(`#step-${id} select`), "change"); },
    type(selector, value) { $(selector).value = value; send($(selector), "input"); },
    leaves: () => !window.dispatchEvent(new window.Event("beforeunload", { cancelable: true })),
  };
}

// What the person pastes: a line for the skill, and the progress as JSON.
function read(message) {
  const [, slug, json] = message.match(/^\/clicklist sync (\S+)\n[^]*?\n```json\n([^]*)\n```\n$/);
  return { slug, state: JSON.parse(json) };
}

test("shows every step with a button that opens its screen in a new tab", () => {
  const page = open(build());
  const steps = EXAMPLE.sections.flatMap((s) => s.steps);
  const links = [...page.window.document.querySelectorAll(".step .open-product")];
  assert.deepEqual(links.map((a) => a.href), steps.map((s) => s.product.url));
  assert.ok(links.every((a) => a.target === "_blank" && a.rel === "noopener noreferrer"));
  assert.equal(links[0].textContent, "Open Password and authentication \u2197");
  assert.equal(links[1].textContent, "Open GitHub \u2197");
  assert.equal(page.window.document.title, EXAMPLE.title);
  assert.equal(page.text("#tally"), "0 of 5 done");
  assert.equal(page.text("#save-state"), "");
});

test("says how the guide was checked", () => {
  const page = open(build());
  assert.match(page.text("#verify"), /2 citations\), cross-checked against 2 independent how-tos/);
  assert.match(page.text("#verify"), /2 links checked .*: 1 open the expected page, 1 open the product's sign-in first/);
  assert.match(page.text("#sec-turn-on .sources"), /1 official, 1 cross-checked.*Agrees.*techbloat\.com, Nov 15, 2026/);
});

test("ticks, skips and notes are counted, and kept in this browser", () => {
  const page = open(build());
  page.tick("enable");
  page.pick("scan", "deferred");
  page.pick("store-codes", "wontdo");
  page.type("#notes-way-back", "Can I print them?");
  page.type("#comments", "Smooth.");
  assert.equal(page.text("#tally"), "1 of 5 done \u00b7 1 deferred \u00b7 1 won't do");
  assert.equal(page.text("#pct"), "40%");
  assert.equal(page.$("#notes-turn-on").placeholder, "Why is step 1.2 deferred?");
  assert.match(page.text("#save-state"), /^Kept in this browser\. Press Copy for Claude/);
  const { saved_at, ...kept } = page.kept();
  assert.deepEqual(kept, progress({
    steps: { enable: "done", scan: "deferred", "store-codes": "wontdo" },
    notes: { "way-back": "Can I print them?" },
    comments: "Smooth.",
  }));
  assert.ok(Math.abs(Date.now() - Date.parse(saved_at)) < 60_000);

  page.tick("enable");
  assert.equal(page.kept().steps.enable, undefined);
  assert.equal(page.leaves(), false);
});

test("a section is complete once every step is done or won't be done", () => {
  const page = open(build());
  page.tick("download-codes");
  page.pick("store-codes", "deferred");
  assert.equal(page.$("#sec-way-back").classList.contains("complete"), false);
  page.pick("store-codes", "wontdo");
  assert.equal(page.$("#sec-way-back").classList.contains("complete"), true);
});

test("Copy for Claude makes the message that the skill reads", async () => {
  const written = [];
  const page = open(build(), { clipboard: { writeText: async (text) => { written.push(text); } } });
  page.tick("enable");
  page.type("#notes-turn-on", "It said:\n```json\n{}\n```\nIs that right?");
  page.$("#copy").click();
  await Promise.resolve();
  const { slug, state } = read(written[0]);
  assert.equal(slug, EXAMPLE.slug);
  assert.deepEqual(state, page.kept());
  assert.match(page.text("#toast"), /^Copied\. Paste it into your chat with Claude\./);
  assert.equal(page.$("#fallback").hidden, true);
});

test("a blocked clipboard leaves the text selected on the page", async () => {
  const page = open(build(), { clipboard: { writeText: () => Promise.reject(new Error("blocked")) } });
  page.tick("enable");
  page.$("#copy").click();
  await new Promise((resolve) => setImmediate(resolve));
  const box = page.$("#fallback-text");
  assert.equal(page.$("#fallback").hidden, false);
  assert.equal(page.window.document.activeElement, box);
  assert.deepEqual([box.selectionStart, box.selectionEnd], [0, box.value.length]);
  assert.deepEqual(read(box.value).state.steps, { enable: "done" });
  assert.match(page.text("#toast"), /^Copying was blocked\./);
});

test("without storage it says so, and warns before the ticks are lost", () => {
  const page = open(build(), { noStorage: true, execCommand: () => true });
  assert.equal(page.leaves(), false);
  page.tick("enable");
  assert.match(page.text("#save-state"), /^Not kept here\. Press Copy for Claude before you close/);
  assert.equal(page.leaves(), true);
  page.$("#copy").click();
  assert.equal(page.leaves(), false);
});

test("the later of the page's progress and this browser's draft wins", () => {
  // As the script writes it, and as the page writes it.
  const built = progress({ steps: { enable: "done" }, saved_at: "2026-12-28T21:14:03.120+00:00" });
  const draft = (saved_at) => progress({ steps: { enable: "done", scan: "done" }, saved_at });
  const done = (options) => open(build(null, built), options).text("#tally");
  assert.equal(done(), "1 of 5 done");
  assert.equal(done({ draft: draft("2026-12-28T21:14:03.121Z") }), "2 of 5 done");
  assert.equal(done({ draft: draft("2026-12-28T21:14:03.120Z") }), "1 of 5 done");
  assert.equal(done({ draft: draft("2026-12-28T20:00:00.000Z") }), "1 of 5 done");
});

test("a draft that is broken, or of another list, is left alone", () => {
  for (const draft of ["{", "null", progress({ slug: "other", steps: { enable: "done" } }), { steps: {} }]) {
    assert.equal(open(build(), { draft }).text("#tally"), "0 of 5 done");
  }
  // A step that has gone, or a status that never was, is dropped.
  const draft = progress({ steps: { gone: "done", enable: "finished", scan: "done" }, saved_at: "2026-12-28T21:00:00Z" });
  assert.equal(open(build(), { draft }).text("#tally"), "1 of 5 done");
});

test("answers show under their section, and one without words doesn't", () => {
  const page = open(build((spec) => {
    spec.answers = {
      "way-back": [
        {
          note_sha: "0".repeat(12), answered: "2026-12-28", question: "Can I print them?", answer: "Yes.\nKeep it at home.",
          sources: [{ label: "Recovery methods", url: "https://docs.github.com/x", expect: ["x"] }],
        },
        { note_sha: "1".repeat(12), answered: "2026-12-28", answer: null },
      ],
    };
  }));
  const cards = page.window.document.querySelectorAll(".answer");
  assert.equal(cards.length, 1);
  assert.match(cards[0].textContent, /^Claude answered \u00b7 Dec 28, 2026\u201cCan I print them\?\u201dYes\.\nKeep it at home\./);
  assert.equal(cards[0].querySelector("a").href, "https://docs.github.com/x");
  assert.ok(page.$("#sec-way-back").contains(cards[0]));
});

test("text from the spec, a note or the progress is never markup", () => {
  const evil = '<img src=x onerror="window.pwned=1">';
  const page = open(build((spec) => {
    for (const node of [spec, spec.sections[0], spec.sections[0].steps[0], spec.products[0]]) {
      for (const key of ["title", "summary", "why", "text", "name"]) if (key in node) node[key] = evil;
    }
  }, progress({ notes: { "turn-on": evil }, comments: evil, saved_at: "2026-12-28T21:00:00Z" })));
  assert.equal(page.$("img"), null);
  assert.equal(page.window.pwned, undefined);
  assert.equal(page.text("h1"), evil);
  assert.equal(page.$("#notes-turn-on").value, evil);
});
