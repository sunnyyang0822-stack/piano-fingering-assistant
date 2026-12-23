// node prototype/test-queue.cjs http://127.0.0.1:<端口>/
// 仅获取静态页面。下面的测试拦截所有计算请求，不占用桌面服务或写入曲谱库。
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright-core");

const busy = { status: 409, json: { error: "本机正在处理另一项谱面任务，请稍后重试。" } };
const file = path.resolve(__dirname, "../docs/acceptance/marked-input.png");
const recognized = {
  musicxml: "test-only",
  measures: [1, 2, 3, 4].map(n => ({ id: "m" + n, label: String(n) })),
  parts: [{}], staffCount: 1,
  routeChoices: { "1-4": { right: [[0, "1", "1"]], left: [[0, "1", "1"]] } },
};

async function run(browser, url) {
  const context = await browser.newContext();
  const first = await context.newPage();
  const second = await context.newPage();
  const errors = [];
  const uploads = [];
  const generations = [];
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  await context.route("**/api/**", async route => {
    const request = route.request();
    if (request.url().endsWith("/api/recognize")) {
      uploads.push(request.postDataBuffer());
      if (uploads.length === 1) await gate;
      if (uploads.length === 2) return route.fulfill(busy);
      return route.fulfill({ json: recognized });
    }
    if (request.url().endsWith("/api/generate")) {
      generations.push(request.postDataJSON());
      if (generations.length <= 3) return route.fulfill(busy);
      if (generations.length === 4) return route.fulfill({ json: { writebackVerified: false } });
      return route.fulfill({ status: 409, json: { error: "其他冲突" } });
    }
    errors.push(request.url());
    return route.abort();
  });
  for (const page of [first, second]) {
    page.setDefaultTimeout(8000);
    page.on("pageerror", error => errors.push(error));
    await page.goto(url);
    await page.click("[data-page=work]");
    await page.setInputFiles("#sheet-file", file);
  }
  const queued = (page, kind) => page.locator("#" + kind + "-status").filter({ hasText: "正在排队" }).waitFor();
  await Promise.all([first.waitForRequest("**/api/recognize"), first.click("#next")]);
  await second.click("#next");
  await queued(second, "recognition");
  assert.equal(uploads.length, 1);
  await second.click("#previous");
  await second.setInputFiles("#sheet-file", path.resolve(__dirname, "../omr/fixtures/score.png"));
  await second.click("#next");
  await queued(second, "recognition");
  release();
  await second.waitForSelector("#settings");
  assert.equal(uploads.length, 3);
  assert(!uploads[0].equals(uploads[1]));
  assert(uploads[1].equals(uploads[2]));

  await second.click("#next");
  await queued(second, "generation");
  assert(await second.isDisabled("#next"));
  assert(!await second.isVisible("#retry-generation"));
  await second.click("#previous");
  await second.click("label:has(input[value=L])");
  await second.click("#next");
  await queued(second, "generation");
  await second.waitForSelector("#retry-generation");
  assert.deepEqual(generations.map(body => body.handSize), ["M", "L", "L", "L"]);
  assert.deepEqual(generations[1], generations[2]);
  assert.deepEqual(generations[2], generations[3]);
  assert.match(await second.innerText("#generation-status"), /未通过核对/);
  assert(await second.isDisabled("#next"));
  assert.equal(await second.getAttribute("#download-pdf", "href"), null);
  assert.equal(await second.getAttribute("#download-musicxml", "href"), null);
  await second.click("#retry-generation");
  await second.locator("#generation-status").filter({ hasText: "其他冲突" }).waitFor();
  assert.equal(generations.length, 5);
  assert.deepEqual(errors, []);
}

(async () => {
  const url = new URL(process.argv[2]);
  assert.equal(url.hostname, "127.0.0.1");
  assert.equal(url.protocol, "http:");
  const browser = await chromium.launch({ channel: "msedge" });
  try {
    await run(browser, url.origin);
    console.log("跨窗口排队、换谱、取消、自动重试和核验阻断通过");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
