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

  async function motion(reduce: boolean, scheme = "light") {
    await page.emulateMediaFeatures([
      { name: "prefers-reduced-motion", value: reduce ? "reduce" : "no-preference" },
      { name: "prefers-color-scheme", value: scheme },
    ]);
  }

  async function open(path: string, width: number) {
    await page.setViewport({ width, height: 800 });
    await page.goto(base + path);
    await page.evaluate(() => Promise.all([...document.images].map(image => {
      image.loading = "eager";
      return image.decode();
    })));
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), path + " overflows");
    const clipped = await page.evaluate(() =>
      [...document.querySelectorAll(".code, .tw, .chartcard, .term, .scale span, .hex")]
        .filter(el => el.scrollWidth > el.clientWidth + 1)
        .map(el => el.className || el.textContent));
    assert.deepEqual(clipped, [], path + " has clipped content at " + width + "px");
    assert(await page.evaluate(() => [...document.querySelectorAll("svg use")].every(use =>
      use instanceof SVGUseElement && use.getBBox().width > 0)), path + " missing icon");
  }

  await motion(true, "dark");
  await open("/", 320);
  await page.focus("#menu");
  await page.keyboard.press("Enter");
  await page.waitForSelector("#sections", { visible: true });
  await page.keyboard.press("Tab");
  assert(await page.evaluate(() => document.activeElement?.matches("#sections a")));
  await page.keyboard.press("Escape");
  assert(await page.evaluate(() => document.activeElement?.id === "menu"));
  assert.equal(await page.$eval("#menu", el => el.ariaExpanded), "false");
  await page.click("#menu");
  await page.click('#sections a[href="#adapters"]');
  await page.waitForFunction(() => location.hash === "#adapters");
  await page.waitForSelector("#sections", { hidden: true });
  assert(await page.evaluate(() => document.querySelector("#adapters h2")!.getBoundingClientRect().top >=
    document.querySelector("nav")!.getBoundingClientRect().bottom));

  await open("/", 390);
  await page.waitForSelector("#livesvg circle");
  const runs = () => page.$eval("#s-runs", el => Number(el.textContent));
  assert.equal(await runs(), 40);
  assert.equal(await page.$eval("#toggle-cycle", el => el.textContent), "Play");
  const plotWidth = () => page.$eval("#livesvg line", el => Number(el.getAttribute("x2")));
  const narrow = await plotWidth();
  await page.setViewport({ width: 768, height: 800 });
  await page.waitForFunction(width => Number(document.querySelector("#livesvg line")?.getAttribute("x2")) > width, {}, narrow);
  assert.equal(await runs(), 40);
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
  assert(await page.evaluate(() => document.activeElement?.matches(".pcopy")));

  await open("/", 1280);
  await page.waitForSelector("#sections", { visible: true });
  await page.waitForSelector("#menu", { hidden: true });
  await page.$eval("#livesvg", el => el.scrollIntoView());
  await page.waitForSelector(".live:not(.paused)");
  await page.$eval("footer", el => el.scrollIntoView());
  await page.waitForSelector(".live.paused");

  await open("/brand/", 1280);
  await page.click("#replay");
  await page.waitForFunction(() => document.querySelector("#bestline")?.getAnimations().length === 1);
  await motion(true, "dark");
  await page.waitForSelector("#replay", { hidden: true });
  await page.waitForFunction(() => document.getAnimations().length === 0);
  await open("/brand/", 600);
  assert(await page.$$eval(".hex", items => items.every(item => item.clientHeight < 24)));
  await open("/brand/", 320);
  assert.equal(await page.evaluate(() => document.getAnimations().length), 0);

  await page.setJavaScriptEnabled(false);
  await open("/", 390);
  assert(await page.evaluate(() => document.querySelector("#sections")?.checkVisibility()));
  assert(await page.$$eval("button", buttons => buttons.every(button => !button.checkVisibility())));
  await open("/brand/", 390);
  assert(await page.$eval("#replay", button => !button.checkVisibility()));
  assert.deepEqual(errors, []);
  console.log("Chrome passed both pages, responsive navigation, plots, clipboard, themes, motion and no-script mode.");
} finally {
  await browser.close();
}
