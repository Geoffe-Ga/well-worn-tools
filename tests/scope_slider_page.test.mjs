// The scope-slider page's own behavior, run in a DOM. The builder is covered by
// test_scope_slider_build.py. Needs jsdom:
//   npm install --no-save jsdom@26.1.0 && node --test tests/scope_slider_page.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";
import { JSDOM, VirtualConsole } from "jsdom";
import { EXAMPLE, build } from "./scope_slider_sheet.mjs";

const MINUS = "\u2212";

function open(html, { saved, clipboard, execCommand } = {}) {
  const errors = [];
  // The page's timers wait here until a test lets them go.
  const timers = new Map();
  const virtualConsole = new VirtualConsole().on("jsdomError", (e) => errors.push(e));
  const { window } = new JSDOM(html, {
    url: "https://sheets.example/",
    runScripts: "dangerously",
    virtualConsole,
    beforeParse(w) {
      if (saved) w.localStorage.setItem("scope-slider:" + EXAMPLE.id, saved);
      if (clipboard) Object.defineProperty(w.navigator, "clipboard", { value: clipboard });
      w.document.execCommand = execCommand ?? (() => false);
      let last = 0;
      w.setTimeout = (run) => { timers.set(++last, run); return last; };
      w.clearTimeout = (id) => { timers.delete(id); };
    },
  });
  assert.deepEqual(errors, []);
  const $ = (selector) => window.document.querySelector(selector);
  const card = (id) => $(`[data-feature="${id}"]`);
  return {
    $,
    card,
    text: (selector) => $(selector).textContent,
    brief: () => $("#export").value,
    saved: () => window.localStorage.getItem("scope-slider:" + EXAMPLE.id),
    // Return each thing a screen reader hears after the changes so far.
    async hear() {
      const heard = [];
      const watcher = new window.MutationObserver(() => heard.push($("#said").textContent));
      watcher.observe($("#said"), { childList: true });
      for (const [id, run] of timers) { timers.delete(id); run(); }
      await Promise.resolve();
      watcher.disconnect();
      return heard;
    },
    slide(id, stop) {
      const input = card(id).querySelector("input[type=range]");
      input.value = String(stop);
      input.dispatchEvent(new window.Event("input"));
    },
    type(field, value) {
      field.value = value;
      field.dispatchEvent(new window.Event("input"));
    },
  };
}

test("starts at what exists, with nothing changed", () => {
  const page = open(build());
  assert.equal(page.text("#running"), "No changes yet · 5 not chosen yet");
  assert.equal(page.card("delivery-queue").querySelector(".delta").textContent, "No change");
  assert.equal(page.card("delivery-queue").querySelector("input[type=range]").value, "5");
  assert.match(page.brief(), /None\. The reviewer kept every feature at its current size\./);
});

test("a move shows its impact, its risk, and the new totals per unit", () => {
  const page = open(build());
  page.slide("delivery-queue", 1);
  const card = page.card("delivery-queue");
  assert.equal(card.querySelector(".delta").textContent, `${MINUS}720 lines (${MINUS}100%)`);
  assert.match(card.querySelector(".head").textContent, /Matches the ask/);
  assert.match(card.querySelector(".risk").textContent, /that day's reminders are lost/);
  assert.equal(page.text("#running"), `1 feature changed: ${MINUS}720 lines (${MINUS}70%) · 0 issues filed · 4 not chosen yet`);

  page.slide("delivery-queue", 2);
  assert.equal(card.querySelector(".risk").hidden, true);
  assert.match(card.querySelector(".head").textContent, /Over the ask/);
});

test("work that exists isn't said to be Claude's, because anyone can have made it", () => {
  const origin = (stage) => {
    const page = open(build((s) => { s.stage = stage; }));
    page.slide("delivery-queue", 1);
    return [page.card("delivery-queue").querySelector(".chip").textContent, page.brief().match(/- Origin: (Not .*)/)[1]];
  };
  assert.deepEqual(origin("built"), ["Not in the ask", "Not in the ask."]);
  assert.deepEqual(origin("planned"), ["Added by Claude", "Not in the ask. Claude added it."]);
});

test("clicking a stop moves the slider, and the ask and reset buttons move them all", () => {
  const page = open(build());
  const positions = () => EXAMPLE.features.map((f) => Number(page.card(f.id).querySelector("input[type=range]").value));
  page.card("reminder-email").querySelectorAll(".stop")[3].click();
  assert.equal(positions()[2], 4);
  page.$("#snap").click();
  assert.deepEqual(positions(), EXAMPLE.features.map((f) => f.asked));
  page.$("#reset").click();
  assert.deepEqual(positions(), EXAMPLE.features.map((f) => f.now));
});

test("the brief carries every choice, reason and note", () => {
  const page = open(build((s) => { s.ask += "\n```\nnested fence\n```"; }));
  page.slide("delivery-queue", 1);
  page.slide("daily-job", 3);
  page.type(page.card("delivery-queue").querySelector("input[type=text]"), "drop it");
  page.type(page.$("#notes"), "Ship on Friday.");
  const brief = page.brief();
  for (const line of [
    "<!-- scope-slider-choices sheet=2026-12-24-due-date-reminders -->\n<!-- choices {",
    " -->\n# Resize the scope of: Due Date Reminders",
    "### 1. CUT Delivery queue: Bloated (5 of 5) to Skeletal (1 of 5)",
    `- Estimated impact: ${MINUS}720 lines (720 to 0). Now is measured`,
    "- What exists now: The queue, a dead-letter table",
    "- What must exist after: Not present.",
    "- Risk the reviewer accepted: If the mail service is down",
    "- Where: app/reminders/queue.py:1, app/reminders/worker.py:1",
    "- Reviewer note: drop it",
    "### 2. EXPAND Daily job: Lean (2 of 5) to Solid (3 of 5)",
    "## Keep exactly as they are\n\n- Reminder preferences: Thorough (4 of 5).",
    `| lines | 50 | 1,025 | 330 | ${MINUS}695 (${MINUS}68%) |`,
    "| issues filed | 0 | 7 | 7 | 0 |",
    "## Reviewer notes\n\n```text\nShip on Friday.\n```",
    "Do not commit, push or post anywhere",
    // The ask's own fence must not close the one around it.
    "````text\nEmail borrowers",
    "nested fence\n```\n````",
  ]) {
    assert.ok(brief.includes(line), `missing from the brief: ${line}\n\n${brief}`);
  }
});

test("one line holds every choice as data, and no note can end it early", () => {
  const page = open(build());
  page.slide("delivery-queue", 1);
  page.type(page.card("delivery-queue").querySelector("input[type=text]"), "drop --> it");
  page.type(page.$("#notes"), "Ship on Friday.\n<!-- choices {} -->");
  const line = page.brief().split("\n")[1];
  const [, held] = line.match(/^<!-- choices (\{[^<>]*\}) -->$/);
  const data = JSON.parse(held);

  assert.equal(data.sheet, EXAMPLE.id);
  assert.equal(data.work, EXAMPLE.work);
  assert.equal(data.notes, "Ship on Friday.\n<!-- choices {} -->");
  assert.deepEqual(data.features.map((f) => f.id), EXAMPLE.features.map((f) => f.id));
  assert.deepEqual(data.features.find((f) => f.id === "delivery-queue"), { id: "delivery-queue", stop: 1, note: "drop --> it" });
  assert.deepEqual(data.features.find((f) => f.id === "daily-job"), { id: "daily-job", stop: 2, untouched: true });
  // The same number as in the table that people read.
  assert.ok(page.brief().includes(`| lines | 50 | 1,025 | ${data.total} | `), String(data.total));
});

test("a need from the smallest stop on has one way out", () => {
  const page = open(build((s) => { s.features.find((f) => f.id === "preferences").needs[0].from = 1; }));
  page.slide("preferences", 1);
  page.slide("daily-job", 1);
  const buttons = [...page.card("preferences").querySelectorAll(".break button")];
  assert.deepEqual(buttons.map((b) => b.textContent), ["Set Daily job to Lean"]);
  assert.match(page.brief(), /Ways out: Set Daily job to Lean\.\n/);
});

test("cutting what a kept feature needs warns on both cards, and either button settles it", () => {
  const page = open(build());
  const warnings = (id) => [...page.card(id).querySelectorAll(".break")];
  const buttons = (id) => [...page.card(id).querySelectorAll(".break button")];
  assert.equal(warnings("preferences").length, 0);
  assert.doesNotMatch(page.brief(), /break something kept/);

  page.slide("daily-job", 1);
  for (const id of ["daily-job", "preferences"]) {
    const [warning, ...others] = warnings(id);
    assert.equal(others.length, 0);
    assert.match(warning.textContent, /^Reminder preferences at Thorough \(4 of 5\) needs Daily job at Lean \(2 of 5\) or higher, and that is at Skeletal \(1 of 5\)\. A choice of days ahead/);
    assert.deepEqual(buttons(id).map((b) => b.textContent), ["Set Daily job to Lean", "Set Reminder preferences to Solid"]);
  }
  assert.equal(warnings("delivery-queue").length, 0);
  assert.match(page.text("#running"), / · 1 warning$/);
  assert.ok(page.brief().includes(
    "## Cuts that break something kept\n\nAsk the reviewer which way out to take for each of these before you change anything.\n\n" +
    "- Reminder preferences at Thorough (4 of 5) needs Daily job at Lean (2 of 5) or higher, and that is at Skeletal (1 of 5). " +
    "A choice of days ahead means nothing if the job doesn't run every day. " +
    "Ways out: Set Daily job to Lean, or Set Reminder preferences to Solid.\n\n"), page.brief());

  buttons("daily-job")[1].click();
  assert.equal(page.card("preferences").querySelector("input[type=range]").value, "3");
  assert.equal(page.$(".break"), null);
  assert.equal(page.$("*:focus"), page.card("daily-job").querySelector("input[type=range]"));

  page.slide("preferences", 5);
  buttons("preferences")[0].click();
  assert.equal(page.card("daily-job").querySelector("input[type=range]").value, "2");
  assert.equal(page.$(".break"), null);
  assert.doesNotMatch(page.brief(), /break something kept/);
});

test("minus and plus move one size at a time, and stop at both ends without losing the focus", () => {
  const page = open(build());
  const [smaller, bigger] = page.card("daily-job").querySelectorAll(".step");
  const at = () => page.card("daily-job").querySelector("input[type=range]").value;
  assert.deepEqual([smaller.textContent, bigger.textContent], [`${MINUS} Smaller`, "+ Bigger"]);
  assert.equal(smaller.getAttribute("aria-label"), "Smaller: Daily job");

  smaller.focus();
  smaller.click();
  assert.equal(at(), "1");
  assert.equal(smaller.getAttribute("aria-disabled"), "true");
  smaller.click();
  assert.equal(at(), "1");
  assert.equal(page.$("*:focus"), smaller);

  for (const stop of ["2", "3", "4", "5", "5"]) {
    bigger.click();
    assert.equal(at(), stop);
  }
  assert.equal(bigger.getAttribute("aria-disabled"), "true");
  assert.equal(smaller.getAttribute("aria-disabled"), "false");
});

test("a size that nobody touched is marked, on the card and in the brief", () => {
  const page = open(build());
  const card = page.card("delivery-queue");
  const mark = () => !card.querySelector('.head [data-tone="open"]').hidden;
  const keep = [...card.querySelectorAll(".actions button")].at(-1);
  page.slide("reminder-email", 2);
  assert.equal(mark(), true);
  assert.equal(keep.textContent, "Keep Bloated");
  assert.ok(page.brief().includes(
    "## Not touched by the reviewer\n\nThese stand at the size they started with. That is no choice yet, " +
    "so ask about them before you build on it.\n\n" +
    "- Delivery queue: Bloated (5 of 5)\n- Reminder preferences: Thorough (4 of 5)\n" +
    "- Daily job: Lean (2 of 5)\n- Follow-up issues: Thorough (4 of 5)\n\n"), page.brief());

  // Keeping the size it started with is a choice, and it survives a reload.
  keep.click();
  assert.equal(mark(), false);
  assert.equal(keep.hidden, true);
  assert.equal(page.$("*:focus"), card.querySelector("input[type=range]"));
  assert.doesNotMatch(page.brief().split("## Not touched by the reviewer")[1], /Delivery queue/);
  assert.match(open(build(), { saved: page.saved() }).text("#running"), / · 3 not chosen yet$/);

  page.$("#snap").click();
  assert.doesNotMatch(page.brief(), /Not touched/);
  assert.doesNotMatch(page.text("#running"), /not chosen/);
  page.$("#reset").click();
  assert.equal(page.text("#running"), "No changes yet · 5 not chosen yet");
});

test("a plan starts at the picks, and one button takes them all", () => {
  const picks = [1, 2, 2, 2, undefined];
  const html = build((s) => {
    s.stage = "planned";
    s.features.forEach((f, i) => { if (picks[i]) f.pick = picks[i]; });
    s.features[0].levels[0].risk = "A lost email.";
  });
  const page = open(html);
  const positions = () => EXAMPLE.features.map((f) => Number(page.card(f.id).querySelector("input[type=range]").value));
  const started = [1, 2, 2, 2, 4];
  assert.deepEqual(positions(), started);
  assert.match(page.text("#how"), /It starts at Claude's pick\./);
  assert.match(page.text("#running"), /^3 features changed: .* 5 not chosen yet$/);
  assert.match(page.card("preferences").querySelectorAll(".stop")[1].textContent, /Pick/);
  // Nobody accepted this risk yet.
  assert.match(page.brief(), /- Risk at this size: A lost email\./);
  assert.doesNotMatch(page.brief(), /- Risk the reviewer accepted/);

  page.$("#use-picks").click();
  assert.deepEqual(positions(), started);
  assert.match(page.brief(), /- Risk the reviewer accepted: A lost email\./);
  assert.doesNotMatch(page.brief(), /Not touched/);

  page.slide("preferences", 5);
  page.$("#reset").click();
  assert.deepEqual(positions(), started);
  assert.match(page.text("#running"), /5 not chosen yet$/);
});

test("work that exists starts as it is, and the picks are one press away", () => {
  const page = open(build((s) => { s.features.slice(0, 4).forEach((f) => { f.pick = f.asked; }); }));
  const positions = () => EXAMPLE.features.map((f) => Number(page.card(f.id).querySelector("input[type=range]").value));
  assert.deepEqual(positions(), EXAMPLE.features.map((f) => f.now));
  assert.match(page.text("#how"), /It starts at what exists now\./);
  assert.match(page.brief(), /None\. The reviewer kept every feature at its current size\./);

  page.$("#use-picks").click();
  assert.deepEqual(positions(), [1, 1, 2, 2, 4]);
  assert.doesNotMatch(page.brief(), /Not touched/);
});

test("the features that matter most can come first, under their own heading", () => {
  const order = (first) => {
    const page = open(build((s) => { s.first = first; }));
    return [...page.$("#features").children].map((el) => el.dataset.feature ?? el.textContent);
  };
  const ids = EXAMPLE.features.map((f) => f.id);
  assert.deepEqual(order(2), ["Start with these 2", ...ids.slice(0, 2), "Everything else, 3 more", ...ids.slice(2)]);
  assert.equal(order(1)[0], "Start with this one");
  // When that is all of them, or the sheet doesn't say, a heading would only be in the way.
  assert.deepEqual(order(5), ids);
  assert.deepEqual(order(undefined), ids);
});

test("without a pick there is no button for them", () => {
  const page = open(build());
  assert.equal(page.$("#picks").hidden, true);
  assert.match(page.text("#how"), /It starts at what exists now\./);
});

test("a planned sheet asks for a plan, not code", () => {
  const page = open(build((s) => { s.stage = "planned"; }));
  page.slide("delivery-queue", 1);
  const brief = page.brief();
  assert.match(brief, /What the plan must have: Not present\./);
  assert.match(brief, /Do not write any code/);
  assert.match(brief, /"Not in this version"/);
  assert.doesNotMatch(brief, /What exists now|delete the code/);
  assert.match(page.card("delivery-queue").textContent, /Planned/);
});

test("choices survive a reload, and a rebuilt sheet can move the starting point", () => {
  const first = open(build());
  first.slide("delivery-queue", 2);
  first.type(first.$("#notes"), "Keep it small.");
  const saved = first.saved();

  const rebuilt = open(build((s) => { s.features[1].now = 2; }), { saved });
  assert.equal(rebuilt.card("delivery-queue").querySelector("input[type=range]").value, "2");
  assert.equal(rebuilt.card("preferences").querySelector(".delta").textContent, "No change");
  assert.equal(rebuilt.$("#notes").value, "Keep it small.");
});

test("broken or stale saved data never breaks the page", () => {
  for (const saved of ["not json", "null", '{"stops":{"delivery-queue":9,"gone":2},"notes":4}']) {
    assert.equal(open(build(), { saved }).text("#running"), "No changes yet · 5 not chosen yet");
  }
});

test("a feature id that names an object property is an ordinary feature", () => {
  const page = open(build((s) => { s.features[0].id = "constructor"; }));
  assert.equal(page.text("#running"), "No changes yet · 5 not chosen yet");
  assert.equal(page.card("constructor").querySelector("input[type=range]").value, "5");
});

test("sheet text is shown as text", () => {
  const page = open(build((s) => { s.features[0].name = "<img src=x onerror=alert(1)>"; }));
  assert.equal(page.$("#features img"), null);
  assert.equal(page.card("delivery-queue").querySelector("h2").textContent, "<img src=x onerror=alert(1)>");
});

test("copy uses the clipboard, then falls back to a selected box", async () => {
  const copied = [];
  const good = open(build(), { clipboard: { writeText: async (text) => { copied.push(text); } } });
  good.$("#copy-top").click();
  await new Promise(setImmediate);
  assert.deepEqual(copied, [good.brief()]);
  assert.match(good.text("#toast"), /^Copied/);

  const blocked = open(build(), { clipboard: { writeText: async () => { throw new Error("denied"); } } });
  blocked.$("#copy-bottom").click();
  await new Promise(setImmediate);
  assert.match(blocked.text("#toast"), /^Copying was blocked\. The text below is selected/);
  assert.equal(blocked.$("#export").selectionEnd, blocked.brief().length);

  const legacy = open(build(), { execCommand: () => true });
  legacy.$("#copy-top").click();
  assert.match(legacy.text("#toast"), /^Copied/);
});

// Half a day to a day for each issue, a host for every version, and a database for some.
const FORECAST = {
  days: { low: 0.5, high: 1 },
  monthly: [
    { id: "host", name: "Hosting", low: 5, high: 10, always: true, why: "The plan is $5." },
    { id: "db", name: "A database", low: 0, high: 5, why: "It stays on." },
  ],
  basis: ["Five finished epics."],
};

function forecast(edit) {
  return build((s) => {
    s.stage = "planned";
    s.unit = "issues";
    s.forecast = structuredClone(FORECAST);
    s.features = s.features.slice(0, 2);
    s.features[1].needs = [];
    s.features.forEach((f, i) => {
      f.now = 5;
      f.pick = 1;
      f.levels.forEach((level, stop) => { level.size = stop * (i + 1); });
    });
    s.features[0].levels[1].uses = ["db"];
    s.features[1].levels[2].uses = ["db"];
    edit?.(s);
  });
}
const likelyOn = (page, id) => page.card(id).querySelector(".detail .small").textContent;

test("the time and the cost move with the sliders", () => {
  const page = open(forecast());
  assert.equal(page.text("#likely"), "Likely: nothing to build, $5 to $10 a month to keep online");
  assert.equal(likelyOn(page, "delivery-queue"), "");

  page.slide("delivery-queue", 3);
  assert.equal(page.text("#likely"), "Likely: 1 to 2 days to build, $5 to $15 a month to keep online");
  assert.equal(likelyOn(page, "delivery-queue"), "Likely 1 to 2 days to build. Adds $0 to $5 a month: A database.");

  // The second one shares the database, so only the time grows.
  page.slide("preferences", 5);
  assert.equal(page.text("#likely"), "Likely: 5 to 10 days to build, $5 to $15 a month to keep online");

  page.slide("delivery-queue", 1);
  page.slide("preferences", 2);
  assert.equal(page.text("#likely"), "Likely: 1 to 2 days to build, $5 to $10 a month to keep online");
});

test("a time is a range, rounded outward", () => {
  const cases = [
    [0.05, 0.1, "2 to 5 hours"], [0.01, 0.02, "a few minutes to 1 hour"], [0.25, 0.25, "12 to 13 hours"],
    [0.5, 0.5, "1 to 2 days"], [0.25, 0.7, "12 hours to 2 days"], [1 / 48, 1 / 24, "1 to 2 hours"],
  ];
  for (const [low, high, said] of cases) {
    const page = open(forecast((s) => { s.forecast.days = { low, high }; }));
    page.slide("delivery-queue", 3);
    assert.equal(page.text("#likely"), `Likely: ${said} to build, $5 to $15 a month to keep online`);
  }
});

test("the page says what the forecast rests on", () => {
  const page = open(forecast());
  assert.equal(page.$("#forecast").hidden, false);
  assert.deepEqual([...page.$("#forecast-list").children].map((li) => li.textContent), [
    "Five finished epics.", "Hosting: $5 to $10 a month. The plan is $5.", "A database: $0 to $5 a month. It stays on.",
  ]);
});

test("a forecast can have only a time, only a cost, or only the reason why there's neither", () => {
  const cases = [
    [(f) => { delete f.monthly; }, "Likely: 1 to 2 days to build"],
    [(f) => { delete f.days; }, "Likely: $5 to $15 a month to keep online"],
    [(f) => { f.monthly[0].low = 10; f.monthly[1].low = 5; delete f.days; }, "Likely: $15 a month to keep online"],
  ];
  for (const [edit, said] of cases) {
    const page = open(forecast((s) => {
      edit(s.forecast);
      if (!s.forecast.monthly) s.features.forEach((f) => f.levels.forEach((level) => { delete level.uses; }));
    }));
    page.slide("delivery-queue", 3);
    assert.equal(page.text("#likely"), said);
  }

  const page = open(build((s) => { s.forecast = { basis: ["Too little to go on for a time."] }; }));
  assert.equal(page.$("#likely").hidden, true);
  assert.equal(page.text("#forecast-list"), "Too little to go on for a time.");
});

test("without a forecast the page says nothing about one", () => {
  const page = open(build());
  assert.equal(page.$("#forecast").hidden, true);
  assert.equal(page.$("#likely").hidden, true);
  assert.equal(page.card("daily-job").querySelector(".detail .small").hidden, true);
});

test("work that exists takes no time, and neither does work in another unit", () => {
  const page = open(forecast((s) => {
    s.stage = "built";
    s.features.forEach((f) => { f.now = 3; });
    s.features[1].unit = "issues filed";
  }));
  page.slide("preferences", 5);
  assert.match(page.text("#likely"), /^Likely: nothing to build, /);
  page.slide("delivery-queue", 1);
  assert.match(page.text("#likely"), /^Likely: nothing to build, /);
  page.slide("delivery-queue", 5);
  assert.match(page.text("#likely"), /^Likely: 1 to 2 days to build, /);
});

test("a screen reader hears one short update after a change", async () => {
  const page = open(forecast());
  assert.equal(page.$("#said").getAttribute("role"), "status");
  assert.equal(page.$("#running").hasAttribute("role"), false);
  assert.deepEqual(await page.hear(), []);

  // A drag passes every stop on its way.
  for (const stop of [2, 3, 4, 5]) page.slide("delivery-queue", stop);
  assert.deepEqual(await page.hear(), [
    "In all, about 4 issues. 2 to 4 days to build, $5 to $15 a month to keep online.",
  ]);

  // A note changes nothing in it.
  page.type(page.$("#notes"), "Ship on Friday.");
  assert.deepEqual(await page.hear(), []);
});

test("the update names every unit, and counts the warnings", async () => {
  const page = open(build());
  page.slide("daily-job", 1);
  assert.deepEqual(await page.hear(), ["In all, about 1,015 lines and 7 issues filed. 1 warning."]);
});

test("the brief stays free of the forecast, because nobody chose it", () => {
  const withOne = open(forecast());
  const without = open(forecast((s) => {
    delete s.forecast;
    s.features.forEach((f) => f.levels.forEach((level) => { delete level.uses; }));
  }));
  assert.equal(withOne.brief(), without.brief());
});
