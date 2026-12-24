// 仅对独立测试服务运行。会将项目样例保存到该服务的隔离曲谱库。
// node prototype/test-download.cjs http://127.0.0.1:<隔离端口>/ [截图目录]
// 浏览器自动化用独立配置的私有文件系统替代系统选址，实际写入、关闭、读回并比对内容。
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { chromium } = require("playwright-core");

async function test(browser, url, output) {
  const page = await browser.newPage({ viewport: { width: 1200, height: 680 } });
  const errors = [];
  const saves = [];
  page.on("pageerror", e => errors.push(e));
  page.on("request", r => {
    if (r.url().endsWith("/api/library/confirm")) saves.push(r.postDataJSON());
  });
  const click = id => page.click("#" + id);
  const home = () => page.click("nav [data-page=home]");
  const mine = () => page.click("nav [data-page=mine]");
  const work = () => page.click("[data-page=work]");
  const wait = id => page.waitForSelector("#" + id, { timeout: 90000 });
  const title = () => page.innerText("#download-heading");
  const ready = "练习谱已就绪";
  const done = "✓ 下载完成";
  async function shot(name) {
    if (!output) return;
    await page.waitForTimeout(240);
    await page.screenshot({ path: path.join(output, name + ".png") });
  }

  await page.goto(url);
  await page.evaluate(() => {
    window.pick = "save";
    window.showSaveFilePicker = async options => {
      if (window.pick === "cancel") throw new DOMException("取消", "AbortError");
      const root = await navigator.storage.getDirectory();
      const handle = await root.getFileHandle(options.suggestedName, { create: true });
      window.chosen = handle;
      if (window.pick === "save") return handle;
      return {
        async createWritable() {
          const writer = await handle.createWritable();
          return {
            write: blob => writer.write(blob),
            abort: () => writer.abort(),
            async close() {
              if (window.pick === "fail") throw new Error("测试关闭失败");
              await new Promise(resolve => { window.allowClose = resolve; });
              await writer.close();
            },
          };
        },
      };
    };
  });

  async function verify(key) {
    const address = saves.at(-1).downloads[key === "pdf" ? "pdfUrl" : "musicXmlUrl"];
    const expected = await page.request.get(new URL(address, url).href);
    assert(expected.ok());
    const actual = await page.evaluate(async () => Array.from(new Uint8Array(await (await window.chosen.getFile()).arrayBuffer())));
    assert(Buffer.from(actual).equals(await expected.body()));
    assert.equal(await title(), done);
    assert(await page.isVisible(".flow .complete"));
  }
  async function save(key) {
    await click("download-" + key);
    await wait("download-" + key + ":enabled");
    await verify(key);
  }
  async function clean() {
    assert.equal(await page.innerText("#start"), "开始标注");
    assert(!await page.isVisible("#new"));
    await work();
    assert(await page.isDisabled("#next"));
    assert.equal(await page.locator("#score-scroll img").count(), 0);
    assert.equal(await page.locator("#sheet-file").evaluate(input => input.files.length), 0);
    assert.equal(await title(), ready);
    assert.equal(await page.textContent("#downloaded"), "");
  }
  // 复用第一次真实识谱响应，后续每轮仍由后台独立生成、核验、保存。
  const file = path.resolve(__dirname, "../docs/acceptance/marked-input.png");
  let recognized;
  await page.route("**/api/recognize", async route => {
    if (!recognized) {
      const response = await route.fetch({ timeout: 200000 });
      assert(response.ok());
      recognized = await response.json();
    }
    await route.fulfill({ json: recognized });
  });
  async function preview() {
    await page.setInputFiles("#sheet-file", file);
    await click("next");
    await page.waitForSelector("#settings", { timeout: 200000 });
    assert.equal(await page.innerText("#range-status"), "第 1–4 小节");
    await click("next");
    await wait("score-image");
  }
  async function confirm() {
    await click("next");
    await wait("save-status.ready");
    assert.equal(await page.innerText("#next"), "回到首页");
    assert.equal(await page.innerText("#previous"), "返回预览");
    assert.equal(await title(), ready);
  }

  await work();
  await preview();
  await confirm();
  await shot("before");
  await page.evaluate(() => { window.pick = "cancel"; });
  await click("download-pdf");
  assert.match(await page.innerText("#download-message"), /已取消/);
  assert.equal(await title(), ready);
  await home();
  assert.equal(await page.innerText("#start"), "继续标注");
  await work();
  await page.evaluate(() => { window.pick = "fail"; });
  await click("download-pdf");
  await wait("browser-download");
  assert.equal(await title(), ready);
  assert.match(await page.innerText("#download-message"), /保存失败/);
  await page.evaluate(() => { window.pick = "hold"; });
  await click("download-pdf");
  await page.waitForFunction(() => !!window.allowClose);
  assert.equal(await title(), ready);
  assert(await page.isDisabled("#next"));
  await page.evaluate(() => { window.pick = "save"; window.allowClose(); });
  await wait("next:enabled");
  await verify("pdf");
  assert(!/MusicXML/.test(await page.innerText("#downloaded")));
  await shot("after-pdf");
  await home();
  await shot("home");
  await clean();

  await preview();
  await confirm();
  await save("musicxml");
  assert(!/PDF/.test(await page.innerText("#downloaded")));
  await shot("after-musicxml");
  await page.click(".brand");
  await clean();

  await preview();
  await confirm();
  await save("pdf");
  await save("musicxml");
  await save("pdf");
  assert.equal(saves.length, 3);
  await shot("both");
  await page.setViewportSize({ width: 360, height: 720 });
  await shot("narrow");
  assert(await page.evaluate(() => document.querySelector("footer").getBoundingClientRect().bottom === innerHeight &&
    document.querySelector("main").scrollWidth <= innerWidth));
  await page.setViewportSize({ width: 1200, height: 680 });
  await click("previous");
  await click("next");
  assert.equal(await title(), done);
  assert.equal(saves.length, 3);
  await mine();
  await wait("rows button");
  await home();
  await clean();

  await preview();
  await mine();
  await click("rows button");
  await wait("saved-scroll img");
  const [saved] = await Promise.all([page.waitForEvent("download"), click("saved-pdf")]);
  assert.equal(await saved.failure(), null);
  await home();
  assert.equal(await page.innerText("#start"), "继续标注");
  await work();
  await wait("score-image");
  await confirm();
  await click("next");
  await clean();

  await preview();
  await page.route("**/api/library/confirm", r => r.fulfill({ status: 503, json: { code: "library_unavailable" } }), { times: 1 });
  await click("next");
  await wait("retry-save");
  await save("pdf");
  assert(await page.isVisible("#retry-save"));
  await shot("library-failed");
  await click("retry-save");
  await wait("save-status.ready");
  assert.deepEqual(saves.at(-1), saves.at(-2));
  assert.equal(await title(), done);
  await click("previous");
  await click("previous");
  await page.click("label:has(input[value=L])");
  await click("next");
  await wait("score-image");
  await confirm();
  await page.evaluate(() => { window.showSaveFilePicker = undefined; });
  const fileEvent = page.waitForEvent("download");
  await click("download-musicxml");
  assert.match(await page.innerText("#download-message"), /已发起下载/);
  assert.equal(await title(), ready);
  await shot("browser");
  await click("next");
  await clean();
  const browserFile = await fileEvent;
  const response = await page.request.get(new URL(saves.at(-1).downloads.musicXmlUrl, url).href);
  assert((await fs.readFile(await browserFile.path())).equals(await response.body()));
  assert.deepEqual(errors, []);
}

(async () => {
  const url = new URL(process.argv[2]);
  assert.equal(url.hostname, "127.0.0.1");
  assert.equal(url.protocol, "http:");
  assert(Number(url.port) > 8775, "请使用隔离测试端口及独立曲谱库");
  const browser = await chromium.launch({ channel: "msedge" });
  try {
    await test(browser, url.origin, process.argv[3]);
    console.log("第四步下载、取消与失败、返回首页、历史库和兼容下载通过");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
