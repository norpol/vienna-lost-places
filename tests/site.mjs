import { chromium } from "playwright-core";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import assert from "node:assert/strict";
import { extname } from "node:path";
const types = {
  ".html": "text/html",
  ".js": "text/javascript",
  ".css": "text/css",
  ".json": "application/json",
  ".webp": "image/webp",
  ".jpg": "image/jpeg",
};
const server = createServer(async (req, res) => {
  const file =
    new URL(req.url, "http://localhost").pathname.replace(
      /^\/vienna-lost-places\//,
      "",
    ) || "index.html";
  if (file.startsWith("/") || file.includes(".."))
    return res.writeHead(400).end();
  try {
    const data = await readFile("docs/" + file);
    res.writeHead(200, {
      "Content-Type": types[extname(file)] || "application/octet-stream",
    });
    res.end(data);
  } catch {
    res.writeHead(404).end();
  }
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM || "/usr/bin/chromium",
  args: ["--no-sandbox"],
});
try {
  for (const width of [1340, 390]) {
    const page = await browser.newPage({ viewport: { width, height: 840 } });
    const errors = [];
    page.on("pageerror", (err) => errors.push(err.message));
    page.setDefaultTimeout(12000);
    if (!process.env.LIVE)
      await page.route("https://**", (route) => route.abort());
    const base =
      process.env.SITE ||
      "http://127.0.0.1:" + server.address().port + "/vienna-lost-places/";
    await page.goto(base, { waitUntil: "domcontentloaded" });
    await page.locator(".row").first().waitFor();
    const n = await page.locator(".row").count();
    assert.ok(n >= 10);
    await page
      .locator(".leaflet-image-layer")
      .first()
      .evaluate((e) => e.decode());
    if (process.env.LIVE)
      await page.waitForFunction(
        () => document.querySelectorAll(".leaflet-tile-loaded").length > 4,
        {},
        { timeout: 20000 },
      );
    if (process.env.CAPTURE)
      await page.screenshot({ path: "work/site" + width + ".jpg" });
    await page.locator("#swipe").focus();
    await page.keyboard.press("ArrowRight");
    assert.equal(await page.locator("#swipe").inputValue(), "51");
    const knob = await page.locator("#divider div").boundingBox();
    await page.mouse.move(knob.x + 24, knob.y + 24);
    await page.mouse.down();
    await page.mouse.move(knob.x + 85, knob.y + 24, { steps: 5 });
    await page.mouse.up();
    assert.ok(Number(await page.locator("#swipe").inputValue()) > 54);
    await page.selectOption("#left", "1976");
    await page.click("#layers");
    await page.locator("#layerpanel input").last().check();
    assert.ok((await page.locator(".leaflet-overlay-pane path").count()) >= 90);
    await page.click("#layers");
    await page.click("#filter");
    await page.locator("#filters select").first().selectOption("unmatched");
    assert.ok((await page.locator(".row").count()) < n);
    await page.locator(".row").first().click();
    await page.waitForSelector(".gallery");
    assert.equal(await page.locator(".gallery .photo").count(), 11);
    await page.locator(".uses summary").click();
    assert.ok((await page.locator(".uses a").count()) >= 5);
    await page.locator(".plans button").first().click();
    assert.match(
      await page.locator("dialog img").getAttribute("src"),
      /plans\//,
    );
    await page.locator("dialog img").evaluate((e) => e.decode());
    await page.keyboard.press("Escape");
    await page.locator(".gallery button").first().click();
    await page.click("#next");
    await page.keyboard.press("Escape");
    assert.match(page.url(), /place=/);
    await page.click("#lang");
    await page.waitForSelector(".gallery");
    assert.equal(await page.locator("html").getAttribute("lang"), "de");
    await page.click("#back");
    await page.click("#info");
    assert.equal(await page.locator("dialog a[download]").count(), 7);
    assert.match(await page.locator("dialog").innerText(), /Döbling/);
    await page.goto(base + "?place=jedlesee&a=1961&b=2025&lang=en");
    await page.waitForSelector(".gallery");
    assert.match(
      await page.locator(".detail small").first().innerText(),
      /open ground/i,
    );
    assert.equal(await page.locator("#left").inputValue(), "1961");
    assert.equal(await page.locator(".gallery button").count(), 11);
    await page.goto(base + "?place=venediger-au&a=1938&b=1961&lang=de");
    await page.waitForSelector(".gallery");
    assert.match(
      await page.locator(".detail .meta").first().innerText(),
      /Nur eine Aufnahme/,
    );
    assert.equal(await page.locator(".plans button").count(), 3);
    assert.equal(
      await page.evaluate(() => document.documentElement.scrollWidth),
      width,
    );
    await page.goto(base + "?place=bellevue&a=1976&b=1986&lang=en");
    await page.waitForSelector(".detail .series");
    assert.equal(await page.locator(".series span").count(), 10);
    await page.click("#private");
    const pwd = page.locator(".unlock input[type=password]");
    await pwd.fill("0".repeat(64));
    await page.click(".unlock .solid");
    await page.waitForFunction(() =>
      document.querySelector(".v-error")?.textContent?.includes("Could not"),
    );
    assert.equal(await pwd.inputValue(), "");
    if (process.env.PRIVATE_TEST && !process.env.SITE && !process.env.LIVE) {
      const was = page.url();
      const requests = [];
      await page.route("**/*", (route) => {
        if (!route.request().url().startsWith(base)) {
          requests.push("external");
          return route.abort();
        }
        return route.continue();
      });
      await page
        .locator(".unlock input[type=file]")
        .setInputFiles("work/vienna-viewer-key.txt");
      await page.waitForSelector(".vpair canvas");
      assert.equal(await page.locator(".vthumbs button").count(), 11);
      assert.match(await page.locator(".vstat").innerText(), /^65 \/ 4311/);
      assert.ok(
        await page
          .locator(".vdetail")
          .evaluate((e) => e.scrollWidth <= e.clientWidth),
      );
      if (process.env.CAPTURE)
        await page.screenshot({ path: "work/private" + width + ".jpg" });
      await page.locator(".vthumbs button").last().click();
      assert.equal(
        await page.locator(".vselect select").first().inputValue(),
        "10",
      );
      assert.equal(
        await page
          .locator(".vselect select")
          .first()
          .locator("option")
          .last()
          .innerText(),
        "Ground",
      );
      await page.locator(".vselect input").focus();
      await page.keyboard.press("ArrowRight");
      assert.equal(await page.locator(".vselect input").inputValue(), "51");
      const select = page.locator(".vfilters select").first();
      await page.click(".vpair");
      assert.equal(
        await page.locator(".vpair").getAttribute("aria-pressed"),
        "true",
      );
      await select.selectOption("shortlist");
      assert.ok((await page.locator(".vstat").innerText()).startsWith("128 /"));
      await select.selectOption("model");
      assert.match(await page.locator(".vstat").innerText(), /^4262 \/ 4311/);
      await page.waitForSelector(".vdetail .series");
      await select.selectOption("empty");
      assert.match(await page.locator(".vstat").innerText(), /^1950 \/ 4311/);
      await page.locator(".vindex input").fill("xyzzy-no-results");
      await page.waitForFunction(() =>
        document.querySelector(".vstat")?.textContent?.startsWith("0 /"),
      );
      await page.locator(".vindex input").fill("");
      await page.waitForSelector(".vpair canvas");
      assert.deepEqual(requests, []);
      assert.equal(page.url(), was);
      await page.click(".vtop .solid");
      await page.locator(".vault").waitFor({ state: "detached" });
      await page.click("#private");
      assert.equal(await pwd.inputValue(), "");
      assert.equal(await page.locator(".vdetail").count(), 0);
    }
    await page.keyboard.press("Escape");
    await page.locator(".vault").waitFor({ state: "detached" });
    assert.deepEqual(errors, []);
    console.log(width, "passed");
    await page.close();
  }
} finally {
  await browser.close();
  server.close();
}
