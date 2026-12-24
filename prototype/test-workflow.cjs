// 先用 launch.ps1 -NoBrowser 启动，安装 playwright-core 后执行
// node prototype/test-workflow.cjs http://127.0.0.1:<端口>/
// 仅使用项目样例。真实识谱、生成、核验和下载，在浏览器端拦截保存以免写入个人曲谱库。
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { chromium } = require("playwright-core");

async function test(browser) {
  const url = new URL(process.argv[2]);
  assert.equal(url.hostname, "127.0.0.1");
  assert.equal(url.protocol, "http:");
  const page = await browser.newPage({ viewport: { width: 1200, height: 680 } });
  // 兼容路径只能报告浏览器发起下载，原生写入和取消另见 test-download.cjs。
  await page.addInitScript(() => { window.showSaveFilePicker = undefined; });
  const calls = [];
  const saves = [];
  const errors = [];
  page.on("pageerror", error => errors.push(error));
  page.on("request", request => {
    if (request.url() === url.origin + "/api/generate") calls.push(request.postDataJSON());
  });
  await page.route("**/api/library/confirm", route => {
    saves.push(route.request().postDataJSON());
    return route.fulfill({ status: 503, json: { code: "library_unavailable" } });
  });
  const click = id => page.click("#" + id);
  const next = page.locator("#next");
  const ready = async () => {
    await page.waitForSelector("#score-image", { timeout: 90000 });
    assert.equal(await page.locator("#score-preview img").count(), 1);
  };

  await page.goto(url.origin);
  assert(await page.isVisible("#home"));
  assert.equal(await page.locator("[name=version]").count(), 0);
  await page.click("[data-page=work]");
  await page.setInputFiles("#sheet-file", path.resolve(__dirname, "../docs/acceptance/marked-input.png"));
  await next.click();
  await page.waitForSelector("#settings", { timeout: 200000 });
  assert.equal(await page.innerText("#range-status"), "第 1–4 小节");
  await page.press("#start-measure", "ArrowUp");
  assert.equal(await page.innerText("#range-status"), "第 2–5 小节");
  await page.click("label:has(input[value=both])");
  assert(!await page.isVisible("#hand-routes"));
  await next.click();
  await ready();
  assert.equal(calls[0].strategy, "recommended");
  assert.equal(calls[0].handSize, "M");
  assert.equal(calls[0].routes.right.staff, "2");
  assert.equal(calls[0].routes.left.staff, "1");
  await click("swap");
  await page.waitForSelector("#next:enabled", { timeout: 120000 });
  assert.equal(calls.length, 3);
  assert(calls.every(c => c.mode === "beginner" && c.musicxml === calls[0].musicxml));
  assert.equal(saves.length, 0);
  assert(!await page.isVisible("#retry-generation"));
  if (await page.isVisible("#plans")) {
    await click("prev-plan");
    await click("next-plan");
  } else {
    assert.match(await page.innerText("#plan-hint"), /没有找到/);
  }

  await page.setViewportSize({ width: 320, height: 420 });
  await page.evaluate(() => {
    const main = document.querySelector("main");
    main.scrollTop = main.scrollHeight;
    const footer = document.querySelector("footer").getBoundingClientRect();
    if (footer.bottom !== innerHeight || main.scrollWidth > main.clientWidth ||
        main.getBoundingClientRect().bottom > footer.top) throw Error("底栏或窄屏布局异常");
  });
  await next.click();
  await page.waitForSelector("#retry-save");
  for (const [type, key] of [["pdf", "pdfUrl"], ["musicxml", "musicXmlUrl"]]) {
    const [download] = await Promise.all([page.waitForEvent("download"), click("download-" + type)]);
    const expected = await page.request.get(new URL(saves[0].downloads[key], url).href);
    assert(expected.ok());
    assert((await fs.readFile(await download.path())).equals(await expected.body()));
  }
  assert.match(await page.innerText("#download-message"), /已发起下载/);
  assert.equal(await page.innerText("#download-heading"), "练习谱已就绪");
  await click("retry-save");
  await page.waitForSelector("#retry-save");
  assert.equal(saves.length, 2);
  assert.deepEqual(saves[1], saves[0]);
  await click("previous");
  await click("previous");
  await page.click("label:has(input[value=S])");
  assert.equal(await page.getAttribute("#download-pdf", "href"), null);
  await next.click();
  await ready();
  assert.equal(calls.at(-1).strategy, "recommended");
  assert.equal(calls.at(-1).handSize, "S");
  assert.equal(calls.at(-1).mode, "beginner");
  assert.deepEqual(errors, []);
}

(async () => {
  const browser = await chromium.launch({ channel: "msedge" });
  try {
    await test(browser);
    console.log("四步页面与保存失败下载回归通过");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
