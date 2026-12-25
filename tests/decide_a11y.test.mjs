// The decide page in a real browser, 360 pixels wide: an automatic accessibility
// check, and a run by keyboard alone. Needs Google Chrome and two packages:
//   npm install --no-save axe-core@4.14.1 playwright-core@1.66.1 && node --test tests/decide_a11y.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { after, before, test } from "node:test";
import { chromium } from "playwright-core";
import { SHEET, build } from "./decide_sheet.mjs";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const PAGE = "https://sheets.example/";
const IDS = ["session-store", "several", "long-words"];
const PHONE = { width: 360, height: 640 };
let browser;

// Three cards: one choice, several choices, and words too long for a phone.
const html = build((decisions) => {
  const [first] = decisions;
  first.options[0].pros = ["One thing to back up"];
  first.options[1].cons = ["One more thing to run"];
  decisions.push(
    { ...structuredClone(first), id: "several", title: "Several at once", multi: true, recommended: ["postgres", "redis"] },
    { ...structuredClone(first), id: "long-words", title: "Donaudampfschifffahrtsgesellschaftskapitänskajüte".repeat(2) },
  );
  first.examples[0].url = "https://example.com/";
});

before(async () => { browser = await chromium.launch({ channel: "chrome" }); });
after(() => browser.close());

async function open(t, options) {
  const context = await browser.newContext({ viewport: PHONE, reducedMotion: "reduce", ...options });
  t.after(() => context.close());
  // Nothing leaves the machine, the web fonts included.
  await context.route("**/*", (route) =>
    route.request().url() === PAGE ? route.fulfill({ contentType: "text/html", body: html }) : route.abort());
  await context.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", { value: { writeText: () => Promise.reject(new Error("blocked")) } });
  });
  const page = await context.newPage();
  await page.goto(PAGE);
  return page;
}

async function findProblems(page) {
  await page.evaluate(AXE);
  const { violations } = await page.evaluate(() => axe.run(document, { rules: { "target-size": { enabled: true } } }));
  return violations.map((v) => `${v.id}: ${v.help}: ${v.nodes.map((n) => n.html.slice(0, 160)).join(" | ")}`);
}

for (const colorScheme of ["light", "dark"]) {
  test(`an accessibility check finds nothing on a phone, ${colorScheme}`, async (t) => {
    const page = await open(t, { colorScheme });
    assert.deepEqual(await findProblems(page), []);

    await page.click("#pick-session-store");
    await page.click("#later-several");
    await page.fill("#other-long-words", "Something of my own");
    await page.click("details.restore summary");
    await page.click("#clear-row button");
    await page.click("#copy-bottom");
    await page.waitForFunction(() => document.getElementById("toast").textContent);
    assert.deepEqual(await findProblems(page), []);
  });
}

test("nothing but a table is wider than the screen", async (t) => {
  for (const width of [320, 360]) {
    const page = await open(t, { viewport: { width, height: 640 } });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
  }
});

test("a keyboard alone answers every card and gets the answers out", async (t) => {
  const page = await open(t);

  // Press Tab until the focus is there. On the way it has to be seen at every stop.
  async function tabTo(selector, key = "Tab") {
    for (let presses = 0; presses < 100; presses++) {
      await page.keyboard.press(key);
      const stop = await page.evaluate((wanted) => {
        const el = document.activeElement;
        const box = el.getBoundingClientRect();
        const bar = document.getElementById("bar");
        const style = getComputedStyle(el);
        return {
          there: el.matches(wanted),
          name: el.id || el.outerHTML.slice(0, 120),
          clear: bar.contains(el) || (box.bottom > bar.getBoundingClientRect().bottom && box.top < innerHeight),
          marked: style.outlineStyle !== "none" && parseFloat(style.outlineWidth) >= 2,
        };
      }, selector);
      assert.ok(stop.clear, `${stop.name} is hidden when it has the focus`);
      assert.ok(stop.marked, `${stop.name} doesn't show that it has the focus`);
      if (stop.there) return;
    }
    assert.fail(`${selector} can't be reached`);
  }

  await tabTo("#pick-session-store");
  await page.keyboard.press("Enter");
  await tabTo("#later-several");
  await page.keyboard.press("Space");
  await tabTo("#opt-long-words-postgres");
  await page.keyboard.press("ArrowDown");
  await tabTo("#notes-long-words");
  await page.keyboard.type("Ask me in spring");
  assert.equal(await page.textContent("#progress-text"), "3 of 3 answered");

  await tabTo("#copy-bottom");
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => document.activeElement.id === "export");
  assert.match(await page.textContent("#toast"), /^Copying was blocked\. The text below is selected/);
  const copied = await page.evaluate(() => {
    const box = document.getElementById("export");
    return box.value.slice(box.selectionStart, box.selectionEnd);
  });
  assert.ok(copied.startsWith(`<!-- decide-answers sheet=${SHEET.id} -->`));
  const { answers } = JSON.parse(copied.match(/^```json\n([\s\S]*?)\n```$/m)[1]);
  assert.deepEqual(answers.map((a) => [a.id, a.choice, a.notes]), [
    [IDS[0], ["postgres"], ""],
    [IDS[1], ["__defer"], ""],
    [IDS[2], ["redis"], "Ask me in spring"],
  ]);

  // Going back up, the bar at the top must not cover anything either.
  await tabTo("#pick-session-store", "Shift+Tab");
});
