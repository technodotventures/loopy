import assert from "node:assert/strict";
import puppeteer from "puppeteer-core";

const base = process.argv[2];
const browser = await puppeteer.launch(process.env.CHROME_PATH
  ? { executablePath: process.env.CHROME_PATH }
  : { channel: "chrome" });

try {
  const page = await browser.newPage();
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(String(error)));
  page.on("response", response => {
    if (response.url().startsWith(base) && response.status() >= 400) errors.push(response.url());
  });
  await page.setRequestInterception(true);
  page.on("request", request => {
    const local = request.url().startsWith(base) || request.url().startsWith("data:");
    void (local ? request.continue() : request.abort());
  });

  async function motion(reduce: boolean) {
    await page.emulateMediaFeatures([{ name: "prefers-reduced-motion", value: reduce ? "reduce" : "no-preference" }]);
  }

  async function open(path: string, width: number) {
    await page.setViewport({ width, height: 800 });
    await page.goto(base + path);
    await page.evaluate(() => Promise.all([...document.images].map(image => {
      image.loading = "eager";
      return image.decode();
    })));
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), path + " overflows");
    assert(await page.evaluate(() => [...document.querySelectorAll("svg use")].every(use =>
      use instanceof SVGUseElement && use.getBBox().width > 0)), path + " missing icon");
  }

  await motion(true);
  await open("/", 390);
  const runs = () => page.$eval("#s-runs", el => Number(el.textContent));
  assert.equal(await runs(), 40);
  assert.equal(await page.$eval("#toggle-cycle", el => el.textContent), "Play");
  // The playback control can be visible while the plot itself is below the fold.
  await page.setViewport({ width: 390, height: 560 });
  await page.$eval("#toggle-cycle", el => el.scrollIntoView({ block: "end" }));
  assert(await page.$eval("#livesvg", el => el.getBoundingClientRect().top >= innerHeight));
  await page.focus("#toggle-cycle");
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => Number(document.querySelector("#s-runs")?.textContent) > 40);
  await page.click("#toggle-cycle");
  await motion(false);
  await page.waitForSelector(".live.paused");
  const paused = await runs();

  // Exercise both clipboard outcomes without touching the developer's clipboard.
  await page.evaluate(() => {
    navigator.clipboard.writeText = async text => { document.body.dataset.copied = text; };
  });
  const buttons = await page.$$("button[data-copy]");
  assert.equal(buttons.length, 10);
  for (const button of buttons) {
    await button.click();
    const expected = await button.evaluate(el => el.getAttribute("data-copy"));
    assert(expected);
    await page.waitForFunction(text => document.body.dataset.copied === text, {}, expected);
  }
  assert.equal(await runs(), paused);
  await page.evaluate(() => {
    navigator.clipboard.writeText = async () => { throw new Error("Denied"); };
  });
  await page.click(".pcopy");
  await page.waitForSelector("dialog[open]");
  assert(await page.$eval("textarea", el => el.selectionStart === 0 && el.selectionEnd === el.value.length &&
    el.value === document.querySelector(".pcopy")?.getAttribute("data-copy")));
  await page.keyboard.press("Escape");
  await page.waitForSelector("dialog[open]", { hidden: true });

  await open("/", 1280);
  await page.$eval("#livesvg", el => el.scrollIntoView());
  await page.waitForSelector(".live:not(.paused)");
  await page.$eval("footer", el => el.scrollIntoView());
  await page.waitForSelector(".live.paused");

  await open("/brand/", 1280);
  await page.click("#replay");
  await page.waitForFunction(() => document.querySelector("#bestline")?.getAnimations().length === 1);
  await motion(true);
  await page.waitForSelector("#replay", { hidden: true });
  await page.waitForFunction(() => document.getAnimations().length === 0);
  await open("/brand/", 390);
  assert.equal(await page.evaluate(() => document.getAnimations().length), 0);
  assert.deepEqual(errors, []);
  console.log("Chrome passed both pages, layouts, SVGs, clipboard, playback and reduced motion.");
} finally {
  await browser.close();
}
