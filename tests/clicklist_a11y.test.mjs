// The clicklist page in a real browser, 360 pixels wide: an automatic accessibility check, and a
// run by keyboard alone. Needs Google Chrome and two packages:
//   npm install --no-save axe-core@4.14.1 playwright-core@1.66.1 && node --test tests/clicklist_a11y.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { after, before, test } from "node:test";
import { chromium } from "playwright-core";
import { build } from "./clicklist_sheet.mjs";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const PAGE = "https://sheets.example/";
const PHONE = { width: 360, height: 640 };
let browser;

// The skill's example with an answer, a source that differs, and a word too long for a phone.
const html = build((spec) => {
  spec.sections[0].crossrefs[0].agrees = false;
  spec.sections[1].title = "Donaudampfschifffahrtsgesellschaftskapit\u00e4nskaj\u00fcte".repeat(2);
  spec.answers = {
    "way-back": [{
      note_sha: "0".repeat(12), answered: "2026-12-28", question: "Can I print them?", answer: "Yes.",
      sources: [{ label: "Recovery methods", url: "https://docs.github.com/x", expect: ["x"] }],
    }],
  };
});

before(async () => { browser = await chromium.launch({ channel: "chrome" }); });
after(() => browser.close());

async function open(t, options) {
  const context = await browser.newContext({ viewport: PHONE, reducedMotion: "reduce", ...options });
  t.after(() => context.close());
  await context.route("**/*", (route) =>
    route.request().url() === PAGE ? route.fulfill({ contentType: "text/html", body: html }) : route.abort());
  await context.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", { value: { writeText: () => Promise.reject(new Error("blocked")) } });
    document.execCommand = () => false;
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

    // Every status, both kinds of source unfolded, a finished section, and the text to copy by hand.
    await page.check("#cb-enable");
    await page.selectOption("#step-scan select", "deferred");
    await page.check("#cb-download-codes");
    await page.selectOption("#step-store-codes select", "wontdo");
    for (const summary of await page.locator("summary").all()) await summary.click();
    await page.click("#copy");
    await page.waitForFunction(() => document.activeElement.id === "fallback-text");
    assert.deepEqual(await findProblems(page), []);
  });
}

test("nothing is wider than the screen", async (t) => {
  for (const width of [320, 360, 1280]) {
    const page = await open(t, { viewport: { width, height: 640 } });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
  }
});

test("a finger can press everything on a step", async (t) => {
  const page = await open(t, { hasTouch: true, isMobile: true });
  for (const selector of ["#step-enable .check", "#step-enable .open-product", "#step-enable .btn-text", "#step-enable .status", "#copy"]) {
    const box = await page.locator(selector).boundingBox();
    assert.ok(box.width >= 44 && box.height >= 44, `${selector}: ${JSON.stringify(box)}`);
  }
  await page.tap("#step-enable .check");
  assert.match(await page.textContent("#tally"), /^1 of 5 done/);
});

test("a keyboard alone ticks, skips, writes and gets the message out", async (t) => {
  const page = await open(t);

  // Press Tab until the focus is there. On the way it has to be seen at every stop.
  async function tabTo(selector, key = "Tab") {
    for (let presses = 0; presses < 100; presses++) {
      await page.keyboard.press(key);
      const stop = await page.evaluate((wanted) => {
        const el = document.activeElement;
        const box = el.getBoundingClientRect();
        const [top, bottom] = [".top", ".bar"].map((bar) => document.querySelector(bar));
        const style = getComputedStyle(el);
        return {
          there: el.matches(wanted),
          name: el.id || el.outerHTML.slice(0, 120),
          clear: bottom.contains(el) ||
            (box.bottom > top.getBoundingClientRect().bottom && box.top < bottom.getBoundingClientRect().top),
          marked: (style.outlineStyle !== "none" && parseFloat(style.outlineWidth) >= 2),
        };
      }, selector);
      assert.ok(stop.clear, `${stop.name} is hidden when it has the focus`);
      assert.ok(stop.marked, `${stop.name} doesn't show that it has the focus`);
      if (stop.there) return;
    }
    assert.fail(`${selector} can't be reached`);
  }

  await tabTo("#cb-enable");
  await page.keyboard.press("Space");
  await tabTo("#step-scan select");
  await page.keyboard.press("d");
  await page.keyboard.press("e");
  await tabTo("#notes-turn-on");
  await page.keyboard.type("Why now?");
  await tabTo("#copy");
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => document.activeElement.id === "fallback-text");
  const copied = await page.evaluate(() => {
    const box = document.getElementById("fallback-text");
    return box.value.slice(box.selectionStart, box.selectionEnd);
  });
  assert.match(copied, /^\/clicklist sync github-two-factor\n/);
  const state = JSON.parse(copied.split("```json\n")[1].split("\n```")[0]);
  assert.deepEqual(state.steps, { enable: "done", scan: "deferred" });
  assert.deepEqual(state.notes, { "turn-on": "Why now?" });

  // Going back up, the bar at the top must not cover anything either.
  await tabTo("#cb-enable", "Shift+Tab");
});
