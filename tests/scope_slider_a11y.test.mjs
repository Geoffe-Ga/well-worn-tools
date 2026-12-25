// The scope-slider page in a real browser, 360 pixels wide: an automatic accessibility
// check, and a run by keyboard alone. Needs Google Chrome and two packages:
//   npm install --no-save axe-core@4.14.1 playwright-core@1.66.1 && node --test tests/scope_slider_a11y.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { after, before, test } from "node:test";
import { chromium } from "playwright-core";
import { EXAMPLE, build } from "./scope_slider_sheet.mjs";

const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");
const PAGE = "https://sheets.example/";
const PHONE = { width: 360, height: 640 };
let browser;

// The skill's example, with picks, a forecast, and one name that is too long for a phone.
const html = build((sheet) => {
  sheet.stage = "planned";
  sheet.features.forEach((f) => { f.pick = f.asked; });
  sheet.forecast = {
    days: { low: 0.01, high: 0.03 },
    monthly: [{ id: "queue", name: "A queue", low: 0, high: 5, why: "It stays on." }],
    basis: ["Five finished epics."],
  };
  sheet.features[0].levels[1].uses = ["queue"];
  sheet.features[4].name = "Donaudampfschifffahrtsgesellschaftskapitänskajüte".repeat(2);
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
    // The page's second way to copy. Many app views refuse both.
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

const card = (id) => `[data-feature="${id}"]`;
const slider = (id) => `${card(id)} input[type=range]`;
const positions = (page) =>
  page.$$eval("input[type=range]", (inputs) => inputs.map((input) => Number(input.value)));

for (const colorScheme of ["light", "dark"]) {
  test(`an accessibility check finds nothing on a phone, ${colorScheme}`, async (t) => {
    const page = await open(t, { colorScheme });
    assert.deepEqual(await findProblems(page), []);

    // A warning, a risk, a changed card, a card at either end, and everything unfolded.
    await page.fill(slider("preferences"), "5");
    await page.fill(slider("daily-job"), "1");
    await page.click("details summary");
    await page.click("#copy-bottom");
    await page.waitForFunction(() => document.getElementById("toast").textContent);
    assert.equal(await page.locator(".break").count(), 2);
    assert.deepEqual(await findProblems(page), []);
  });
}

test("nothing but a table is wider than the screen", async (t) => {
  for (const width of [320, 360]) {
    const page = await open(t, { viewport: { width, height: 640 } });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
  }
});

test("a finger can press every button", async (t) => {
  const page = await open(t, { hasTouch: true });
  const [smaller, bigger] = await page.locator(`${card("daily-job")} .step`).all();
  for (const button of [smaller, bigger]) {
    const box = await button.boundingBox();
    assert.ok(box.width >= 44 && box.height >= 44, JSON.stringify(box));
  }
  await bigger.tap();
  await page.locator(`${card("preferences")} .stop`).nth(2).tap();
  assert.deepEqual(await positions(page), [1, 3, 2, 3, 1]);
});

test("a keyboard alone sets every stop of every slider and gets the brief out", async (t) => {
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

  await tabTo("#use-picks");
  await page.keyboard.press("Enter");
  assert.doesNotMatch(await page.textContent("#running"), /not chosen/);

  for (const [i, { id }] of EXAMPLE.features.entries()) {
    await tabTo(slider(id));
    await page.keyboard.press("Home");
    const seen = [(await positions(page))[i]];
    for (let stop = 2; stop <= 5; stop++) {
      await page.keyboard.press("ArrowRight");
      seen.push((await positions(page))[i]);
    }
    assert.deepEqual(seen, [1, 2, 3, 4, 5]);
    // The buttons come right after it, and stay where they are at either end.
    await tabTo(`${card(id)} .step`);
    for (let presses = 0; presses < 5; presses++) await page.keyboard.press("Space");
    assert.equal((await positions(page))[i], 1);
  }
  assert.match(
    await page.getAttribute(slider("daily-job"), "aria-valuetext"), /^Skeletal, about 15 lines$/);

  await tabTo("#copy-bottom");
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => document.activeElement.id === "export");
  assert.match(await page.textContent("#toast"), /^Copying was blocked\. The text below is selected/);
  const copied = await page.evaluate(() => {
    const box = document.getElementById("export");
    return box.value.slice(box.selectionStart, box.selectionEnd);
  });
  assert.ok(copied.startsWith(`<!-- scope-slider-choices sheet=${EXAMPLE.id} -->`));
  assert.doesNotMatch(copied, /Not touched by the reviewer/);

  // Going back up, the bar at the top must not cover anything either.
  await tabTo("#use-picks", "Shift+Tab");
});
