const elements = Object.fromEntries(
  [...document.querySelectorAll("[id]")].map(element => [element.id, element])
);
const panels = [...document.querySelectorAll(".step")];
const progress = [...document.querySelectorAll(".flow li")];
const labels = {
  hand: { right: "仅右手", left: "仅左手", both: "双手" },
};
const minMeasures = 4;
const maxMeasures = 8;
const handsBySelection = { right: ["right"], left: ["left"], both: ["right", "left"] };
const routeLabels = { right: "右手", left: "左手" };
const state = {
  page: "home",
  step: 0,
  file: null,
  score: null,
  settings: freshSettings(),
  result: null,
  confirmedId: null,
  searching: false,
  searched: false,
  request: null,
  recognitionError: "",
  generationError: "",
};

class WorkflowError extends Error {}

function announce(message) {
  elements.announcement.textContent = message;
}

function rangeFor(ids) {
  const first = state.score.measureLabels.get(ids[0]);
  const last = state.score.measureLabels.get(ids.at(-1));
  return ids.length === 1 ? `第 ${first} 小节` : `第 ${first}–${last} 小节`;
}

function rangeCount() {
  return state.settings.end - state.settings.start + 1;
}

function validRange() {
  return Boolean(state.score && rangeCount() >= minMeasures && rangeCount() <= maxMeasures);
}

function routeOptions(hand) {
  const { start, end } = state.settings;
  const { routeChoices, staffCount, parts } = state.score;
  const choices = routeChoices[`${start + 1}-${end + 1}`];
  const options = choices[hand].map(([part, staff, voice]) => {
    const lane = { part, staff, voice };
    const position = parts.length === 1 ? Number(staff) : part + 1;
    let label = staffCount === 2 ? (position === 1 ? "上方谱表" : "下方谱表") : "";
    if (staffCount > 2) label = `第 ${part + 1} 组 · 谱表 ${staff}`;
    const lines = choices[hand].filter(([p, s]) => p === part && s === staff);
    if (lines.length > 1) {
      const number = lines.findIndex(([, , v]) => v === voice) + 1;
      label = [label, `第 ${number} 条旋律`].filter(Boolean).join(" · ");
    }
    return { lane, id: JSON.stringify([part, staff, voice]), label };
  });
  if (state.settings.hand !== "both") return options;
  const other = hand === "right" ? "left" : "right";
  const assigned = choices[other].length === 1
    ? JSON.stringify(choices[other][0]) : state.settings[other];
  return options.filter(route => route.id !== assigned);
}

function activeRoutes() {
  const routes = {};
  for (const hand of handsBySelection[state.settings.hand]) {
    const options = routeOptions(hand);
    const selected = options.find(route => route.id === state.settings[hand])
      ?? (options.length === 1 ? options[0] : null);
    if (!selected) return null;
    routes[hand] = selected;
  }
  return routes.right?.id && routes.right.id === routes.left?.id ? null : routes;
}

function renderRoutes() {
  const enabled = validRange();
  elements["hand-routes"].hidden = !enabled;
  if (!enabled) return;
  const combined = state.settings.hand === "both";
  let missing = false;
  let needsChoice = false;
  for (const [hand, label] of Object.entries(routeLabels)) {
    const visible = combined || hand === state.settings.hand;
    const field = elements[`route-field-${hand}`];
    const options = visible ? routeOptions(hand) : [];
    const control = elements[`route-${hand}`];
    field.hidden = options.length <= 1;
    control.disabled = field.hidden;
    if (!visible) continue;
    if (!options.length) missing = true;
    if (field.hidden) continue;
    needsChoice = true;
    const signature = JSON.stringify(options);
    if (control.dataset.signature !== signature) {
      control.replaceChildren(new Option(`请选择${label}旋律`, ""),
        ...options.map(route => new Option(route.label, route.id)));
      control.dataset.signature = signature;
    }
    control.value = state.settings[hand];
  }
  elements["hand-routes"].hidden = !missing && !needsChoice;
  const status = elements["route-status"];
  status.dataset.error = String(missing);
  status.textContent = missing
    ? (combined ? "双手需要两条可用的旋律，请改选单手或调整小节。" : "选段内没有适合这只手的旋律，请调整选段或手别。")
    : needsChoice ? "选段有多条可用的旋律，请选择要添加指法的那一条。" : "";
}

function canGenerate() {
  return validRange() && Boolean(activeRoutes());
}

const sizes = { S: "偏小", M: "标准", L: "偏大" };
const candidates = [];
const alternatives = ["fewer_shifts", "fewer_crossings"];
const inputs = { start: elements["start-measure"], end: elements["end-measure"] };
const footer = document.querySelector("footer");
const nav = document.querySelectorAll("nav button");
const pages = ["home", "work", "mine", "detail"];

function describe(measures, hand, handSize) {
  return `第 ${measures[0].label}–${measures.at(-1).label} 小节 · ${labels.hand[hand]} · ${sizes[handSize]}手型`;
}

function selection() {
  return state.score.measures.slice(state.settings.start, state.settings.end + 1);
}

// 选择以文档顺序为准，显示和输入用谱面编号（可能从 0 或其他编号开始）。
function limits(key) {
  const last = state.score.measures.length - 1;
  const { start } = state.settings;
  return key === "start" ? [0, last - minMeasures + 1]
    : [start + minMeasures - 1, Math.min(start + maxMeasures - 1, last)];
}

function renderSettings() {
  const { measures } = state.score;
  const short = measures.length < minMeasures;
  elements["range-status"].textContent = short ? "" : rangeFor(selection().map(m => m.id));
  elements["range-hint"].textContent = short ? "这页不足 4 小节，请返回更换乐谱。" : "";
  elements.settings.querySelector(".settings").hidden = short;
  if (!short) {
    for (const [key, input] of Object.entries(inputs)) {
      const [lo, hi] = limits(key);
      const index = state.settings[key];
      input.removeAttribute("aria-invalid");
      input.value = measures[index].label;
      input.title = `可选第 ${measures[lo].label}–${measures[hi].label} 小节`;
      input.previousElementSibling.disabled = index === lo;
      input.nextElementSibling.disabled = index === hi;
    }
    for (const key of ["hand", "handSize"]) elements.settings.elements[key].value = state.settings[key];
  }
  renderRoutes();
}

function changeSettings(patch) {
  if (Object.keys(patch).every(key => state.settings[key] === patch[key])) return;
  if (["start", "end", "hand"].some(key => key in patch)) {
    state.settings.left = state.settings.right = "";
  }
  Object.assign(state.settings, patch);
  resetCandidates();
  render();
}

function setMeasure(key, index) {
  const [lo, hi] = limits(key);
  if (index < lo || index > hi) return;
  const patch = { [key]: index };
  if (key === "start") patch.end = Math.min(index + rangeCount(), state.score.measures.length) - 1;
  if (index !== state.settings[key]) {
    changeSettings(patch);
    pulse(inputs[key]);
    pulse(elements["range-status"]);
  }
}

function commitMeasure(key) {
  const input = inputs[key];
  const { measures } = state.score;
  const [lo, hi] = limits(key);
  const label = input.value.trim();
  const i = measures.findIndex((m, pos) => pos >= lo && pos <= hi && m.label === label);
  if (i < 0) {
    input.setAttribute("aria-invalid", "true");
    elements.next.disabled = true;
    elements["range-hint"].textContent = input.title + "，请连续选择 4–8 小节。";
    announce(elements["range-hint"].textContent);
    return;
  }
  input.removeAttribute("aria-invalid");
  input.value = measures[i].label;
  elements["range-hint"].textContent = "";
  setMeasure(key, i);
  renderFooter();
}

for (const [key, input] of Object.entries(inputs)) {
  input.addEventListener("change", () => commitMeasure(key));
  input.addEventListener("keydown", event => {
    if (event.isComposing) return;
    if (event.key === "Enter") { event.preventDefault(); commitMeasure(key); input.select(); }
    if (event.key === "Escape") render();
    if (["ArrowUp", "ArrowDown", "Home", "End"].includes(event.key)) {
      event.preventDefault();
      const [lo, hi] = limits(key);
      const i = state.settings[key];
      setMeasure(key, { ArrowUp: i + 1, ArrowDown: i - 1, Home: lo, End: hi }[event.key]);
    }
  });
  for (const button of input.parentNode.querySelectorAll("button")) {
    button.onclick = () => setMeasure(key, state.settings[key] + Number(button.dataset.shift));
  }
}

elements.settings.onsubmit = event => event.preventDefault();
elements.settings.onchange = ({ target }) => {
  if (target.type === "radio") changeSettings({ [target.name]: target.value });
  if (target.tagName === "SELECT") changeSettings({ [target.id.slice(6)]: target.value });
};

function pulse(node) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  node.getAnimations().forEach(animation => animation.cancel());
  node.animate([{ opacity: .55, transform: "translateY(4px)" }, { opacity: 1, transform: "none" }],
    { duration: 165, easing: "ease-out" });
}

function setLibraryDownloads(files, name = "钢琴练习谱") {
  for (const [ext, key] of [["pdf", "pdf"], ["musicxml", "musicXml"]]) {
    const link = elements["saved-" + ext];
    if (files) {
      link.href = files[key];
      link.download = name.replace(/[\\/:*?"<>|]/g, "_") + "." + ext;
    } else link.removeAttribute("href");
  }
}

// 第四步只从当前已确认的候选取文件。历史库下载走独立链接。
const formats = { pdf: "PDF", musicxml: "MusicXML" };
let writing = false;

function renderDownload(item) {
  const done = item?.completed.size > 0;
  const heading = elements["download-heading"];
  heading.textContent = done ? "✓ 下载完成" : "练习谱已就绪";
  heading.classList.toggle("complete", done);
  elements.downloaded.textContent = done ? [...item.completed].map(key => formats[key]).join(" 和 ") + " 已保存到本机" : "";
  const message = elements["download-message"];
  message.textContent = item?.message || "";
  message.dataset.error = String(Boolean(item?.failed));
  elements["browser-download"].hidden = !item?.failed || writing;
  if (item?.failed) elements["browser-download"].textContent = "改用浏览器下载 " + formats[item.failed];
  for (const key of Object.keys(formats)) {
    const button = elements["download-" + key];
    button.disabled = !item || writing;
    button.lastChild.textContent = (item?.completed.has(key) ? "再次下载 " : "下载 ") + formats[key];
  }
  elements["retry-save"].disabled = writing;
  elements.previous.disabled = writing;
  for (const button of document.querySelectorAll("[data-page]")) button.disabled = writing;
  const last = progress.at(-1);
  last.classList.toggle("complete", done);
  if (done) {
    last.removeAttribute("aria-current");
    last.querySelector("b").textContent = "✓";
    last.setAttribute("aria-label", "第四步，下载完成");
  } else last.removeAttribute("aria-label");
}

// 浏览器接手下载后可能仍需读取 Blob。单独给它一个短期地址，清空任务时不会失效。
// 定时器仅释放资源，普通下载链接没有写入完成通知。
function browserDownload(blob, name) {
  const link = document.createElement("a");
  link.download = name;
  link.href = URL.createObjectURL(blob);
  try {
    link.click();
  } finally {
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
  }
}

async function downloadFile(key, fallback = false) {
  const item = state.result;
  if (writing || state.page !== "work" || state.step !== 3 || !item?.verified ||
      item.id !== state.confirmedId || !item.files[key]) return;
  const blob = item.files[key];
  const name = "钢琴练习谱_" + item.summary.replace(/[\\/:*?"<>|]/g, "_") + "." + key;
  const format = formats[key];
  let stream;
  let picking = false;
  writing = true;
  item.failed = null;
  item.message = "正在保存 " + format + "…";
  render();
  try {
    if (fallback || typeof window.showSaveFilePicker !== "function") {
      browserDownload(blob, name);
      item.issued.add(key);
      item.message = [...item.issued].map(ext => formats[ext]).join("、") +
        " 已发起下载，请在浏览器下载列表中查看。";
      return;
    }
    // 必须直接在用户点击时打开，不预先申请目录或长期写入权限。
    picking = true;
    const handle = await window.showSaveFilePicker({
      suggestedName: name,
      types: [{ description: format, accept: { [blob.type.split(";")[0]]: ["." + key] } }],
    });
    picking = false;
    stream = await handle.createWritable();
    await stream.write(blob);
    await stream.close();
    item.completed.add(key);
    item.issued.delete(key);
    item.message = "";
    pulse(elements["download-heading"]);
  } catch (error) {
    if (stream) await stream.abort().catch(() => {});
    if (picking && error.name === "AbortError") {
      item.message = "已取消本次 " + format + " 下载，可重新选择保存位置。";
    } else {
      item.failed = key;
      item.message = format + " 保存失败，请重新下载或改用浏览器下载。";
    }
  } finally {
    writing = false;
    render();
  }
}

for (const key of Object.keys(formats)) {
  elements["download-" + key].onclick = () => downloadFile(key);
}
elements["browser-download"].onclick = () => downloadFile(state.result?.failed, true);

function clearSession() {
  resetCandidates();
  state.score = state.file = null;
  state.settings = freshSettings();
  state.recognitionError = "";
  elements.settings.reset();
  elements["sheet-file"].value = "";
  elements["file-status"].textContent = "支持 PNG、JPG 格式的单页乐谱";
  elements["file-status"].dataset.error = "false";
  for (const input of Object.values(inputs)) {
    input.removeAttribute("aria-invalid");
    input.removeAttribute("title");
  }
  for (const key of ["right", "left"]) {
    const select = elements["route-" + key];
    select.replaceChildren();
    delete select.dataset.signature;
  }
  for (const id of ["announcement", "download-summary", "save-status", "range-status", "range-hint",
    "route-status", "preview-summary", "score-caption", "plan-hint", "plan-count"]) {
    elements[id].textContent = "";
  }
  elements["retry-save"].hidden = true;
}

function renderFooter() {
  const { page, step, result, request, file } = state;
  const resume = file ? "继续标注" : "开始标注";
  footer.hidden = page === "home";
  elements.start.textContent = resume;
  elements.new.hidden = !file;
  let back = page === "detail" ? "返回我的曲谱" : "返回首页";
  let next = resume;
  let disabled = false;
  if (page === "work") {
    back = ["返回首页", "上一步", "调整设置", "返回预览"][step];
    next = ["开始识谱", result ? "查看预览" : "生成指法", "确认指法", "回到首页"][step];
    disabled = Boolean(request || state.searching || !file ||
      (step === 1 && (!canGenerate() || elements.settings.querySelector("[aria-invalid=true]"))) || (step === 2 && !result?.verified));
  }
  elements.previous.querySelector("span").textContent = back;
  elements.next.querySelector("span").textContent = next;
  elements.next.disabled = writing || disabled;
}

function render() {
  const { page, step, score, result, request, generationError, recognitionError } = state;
  document.body.classList.toggle("home", page === "home");
  for (const key of pages) elements[key].hidden = page !== key;
  for (const button of nav) {
    if (button.dataset.page === (page === "detail" ? "mine" : page)) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  panels.forEach((panel, index) => { panel.hidden = index !== step; });
  progress.forEach((item, index) => {
    if (index === step) item.setAttribute("aria-current", "step");
    else item.removeAttribute("aria-current");
    item.classList.toggle("past", index < step);
    item.querySelector("b").textContent = index < step ? "✓" : index + 1;
  });
  elements["file-label"].textContent = state.file ? "乐谱已选择" : "将乐谱图片拖到这里";
  elements.choose.textContent = state.file ? "更换图片" : "选择图片";
  elements.settings.hidden = !score;
  elements.recognized.hidden = !score;
  if (score && step === 1) renderSettings();
  const recognizing = request?.kind === "recognition";
  const generating = request?.kind === "generation" || state.searching;
  const queueText = request?.waiting ? "正在排队，前一个任务完成后会自动继续。" : "";
  statusText("recognition-status", recognizing ? queueText || "正在识谱…" : recognitionError, recognizing);
  elements["retry-recognition"].hidden = !recognitionError;
  const activity = state.searching ? "正在寻找其他指法…" : "正在生成指法…";
  statusText("generation-status", generating ? queueText || activity : generationError, generating);
  elements["retry-generation"].hidden = !generationError;
  elements["score-preview"].hidden = !result;
  if (score && step === 2) {
    elements["preview-summary"].textContent = describe(selection(), state.settings.hand, state.settings.handSize);
    const pos = candidates.indexOf(result);
    elements.swap.hidden = !result || state.searched || Boolean(generationError);
    elements.swap.disabled = generating;
    elements.plans.hidden = candidates.length < 2 || generating;
    elements["plan-count"].textContent = `方案 ${pos + 1} / ${candidates.length}`;
    elements["prev-plan"].disabled = pos <= 0;
    elements["next-plan"].disabled = pos >= candidates.length - 1;
    elements["plan-hint"].textContent = state.searched && candidates.length === 1
      ? "没有找到其他不同的指法。" : result?.notice || "";
  }
  const confirmed = step === 3 && result?.verified && result.id === state.confirmedId;
  renderDownload(confirmed ? result : null);
  if (confirmed) renderSave(result);
  renderFooter();
}

function statusText(id, message, loading = false) {
  const node = elements[id];
  node.hidden = !message;
  node.textContent = message;
  node.classList.toggle("loading", loading);
  node.dataset.error = String(!loading);
}

function navigate(page, step = state.step, finish = false) {
  if (writing) return;
  // 切到「我的」可以暂离。只有当前结果有下载记录或明确结束时，回首页才清场。
  if (page === "home" && (finish || state.result?.completed.size || state.result?.issued.size)) {
    clearSession();
    step = 0;
  }
  if (state.page === "detail" && page !== "detail") clearDetail();
  state.page = page;
  state.step = step;
  render();
  const view = page === "work" ? panels[step] : elements[page];
  view.querySelector("h1").focus({ preventScroll: true });
  elements.main.scrollTop = 0;
  pulse(view);
  if (page === "mine") void listScores();
}

document.querySelectorAll("[data-page]").forEach(button => {
  button.onclick = () => navigate(button.dataset.page);
});

function finishRequest(request) {
  if (state.request !== request) return false;
  state.request = null;
  return true;
}

function cancelRequest() {
  const request = state.request;
  if (request && finishRequest(request)) request.controller.abort();
}

function beginRequest(kind) {
  const request = { kind, controller: new AbortController(), waiting: false };
  state.request = request;
  render();
  announce(kind === "recognition" ? "正在识谱"
    : "正在生成指法");
  return request;
}

// 同一服务的 Edge 窗口共用一把锁。旧浏览器保留页内串行队列。
const busyResponse = Symbol("busy");
let pendingJob = Promise.resolve();

function waitForSlot(ms, signal) {
  return new Promise((resolve, reject) => {
    signal.throwIfAborted();
    const timer = setTimeout(() => {
      signal.removeEventListener("abort", cancel);
      resolve();
    }, ms);
    function cancel() {
      clearTimeout(timer);
      reject(signal.reason);
    }
    signal.addEventListener("abort", cancel, { once: true });
  });
}

async function post(path, body, request) {
  const { signal } = request.controller;
  const file = body instanceof File;
  // 在入队时固定提交内容，重试期间不再读取页面上的文件、选段或手型。
  const options = {
    method: "POST",
    body: file ? body : JSON.stringify(body),
    headers: file ? { "X-Piano-Workflow": "4" } : { "Content-Type": "application/json" },
  };
  function waiting(value) {
    if (state.request !== request || request.waiting === value) return;
    request.waiting = value;
    render();
  }

  const timer = setTimeout(() => waiting(true), 180);
  async function run() {
    clearTimeout(timer);
    signal.throwIfAborted();
    waiting(false);
    let delay = 500;
    for (;;) {
      signal.throwIfAborted();
      // 已提交的任务让后台正常结束后再交出锁，取消后丢弃响应。
      // 重试时稍迟切回计算提示，避免连续收到忙碌响应时文字闪动。
      const working = request.waiting ? setTimeout(() => waiting(false), 450) : undefined;
      let data;
      try {
        data = await sendRequest(path, options);
      } finally {
        clearTimeout(working);
      }
      signal.throwIfAborted();
      if (data !== busyResponse) {
        waiting(false);
        return data;
      }
      waiting(true);
      await waitForSlot(delay, signal);
      delay = Math.min(delay * 2, 3000);
    }
  }

  try {
    if (navigator.locks) {
      return await navigator.locks.request("piano-score-tools", { signal }, run);
    }
    const queued = pendingJob.then(run);
    pendingJob = queued.catch(() => {});
    return await queued;
  } finally {
    clearTimeout(timer);
    waiting(false);
  }
}

async function sendRequest(path, options) {
  if (location.protocol === "file:") {
    throw new WorkflowError("请通过已接入服务的本地网址打开页面。");
  }
  const response = await fetch(path, options);
  if ([404, 405, 501].includes(response.status)) {
    const service = path === "/api/recognize" ? "识谱" : "生成";
    throw new WorkflowError(`${service}服务暂未接入。`);
  }
  if (!response.ok) {
    const failure = await response.json().catch(() => null);
    // 只有后台明确表示尚未接收任务时才允许重发，其他冲突和核验失败照常报错。
    if (response.status === 409 && failure?.error === "本机正在处理另一项谱面任务，请稍后重试。") {
      return busyResponse;
    }
    if (typeof failure?.error === "string" && failure.error) {
      const technical = /PianoPlayer|Audiveris|MuseScore|MusicXML|版本|声部|方案|原版|初学者|策略/i;
      throw new WorkflowError(technical.test(failure.error)
        ? "暂时无法处理这段乐谱，请调整设置或更换图片。" : failure.error);
    }
    throw new Error("Request failed");
  }
  return response.json();
}

function prepareScore(data) {
  const { musicxml, measures, staffCount, parts, routeChoices } = data ?? {};
  const validMeasures = Array.isArray(measures) && measures.length > 0
    && measures.every(measure => typeof measure?.id === "string" && measure.id
      && typeof measure.label === "string" && measure.label);
  if (typeof musicxml !== "string" || !musicxml || !validMeasures || !Array.isArray(parts)
    || !Number.isInteger(staffCount) || staffCount < 1) {
    throw new WorkflowError("识谱服务没有返回可用的小节，请重试或更换文件。");
  }
  if (!routeChoices) throw new WorkflowError("请重启钢琴指法助手以使用新的手别设置。");
  const measureLabels = new Map(measures.map(({ id, label }) => [id, label]));
  if (measureLabels.size !== measures.length) throw new Error("Duplicate measure ID");
  return { musicxml, parts, measures, measureLabels, staffCount, routeChoices };
}

async function recognize() {
  if (state.request || state.score || !state.file) return;
  state.recognitionError = "";
  const request = beginRequest("recognition");
  try {
    const score = prepareScore(await post("/api/recognize", state.file, request));
    if (!finishRequest(request)) return;
    state.score = score;
    state.settings.start = 0;
    state.settings.end = Math.min(minMeasures, score.measures.length) - 1;
    announce("识谱完成");
  } catch (error) {
    if (!finishRequest(request)) return;
    state.recognitionError = error instanceof WorkflowError
      ? error.message : "识谱失败，请重试或更换文件。";
    announce(state.recognitionError);
  }
  render();
}

function assetURL(value) {
  if (typeof value !== "string" || !value) throw new Error("Missing asset URL");
  const url = new URL(value, location.href);
  if (url.origin !== location.origin || !["http:", "https:"].includes(url.protocol)) {
    throw new Error("Invalid asset URL");
  }
  return url.href;
}

function selectSystem(systems, score, selectedIds) {
  if (!Array.isArray(systems)) throw new Error("Missing score systems");
  for (const system of systems) {
    if (!Array.isArray(system?.measureIds) || !system.measureIds.length
      || !system.measureIds.every(id => score.measureLabels.has(id))
      || !Array.isArray(system.annotatedMeasureIds)
      || !system.annotatedMeasureIds.every(id => selectedIds.includes(id) && system.measureIds.includes(id))) {
      throw new Error("Invalid score system");
    }
  }
  const first = systems.find(system => system.annotatedMeasureIds.length);
  if (!first) throw new WorkflowError("此选段没有新增指法，请调整选段或手别后重试。");
  const staffCount = score.staffCount;
  if (first.staffCount !== staffCount) throw new WorkflowError("预览谱表不完整，请重试生成。");
  return first;
}

async function loadPreview(svgUrl, signal) {
  const response = await fetch(assetURL(svgUrl), { signal });
  if (!response.ok || !/^image\/svg\+xml\b/i.test(response.headers.get("Content-Type") ?? "")) {
    throw new WorkflowError("无法加载预览谱面，请重试生成。");
  }
  const previewUrl = URL.createObjectURL(await response.blob());
  try {
    const image = new Image();
    image.src = previewUrl;
    await image.decode();
    return { image, previewUrl };
  } catch {
    URL.revokeObjectURL(previewUrl);
    throw new WorkflowError("无法加载预览谱面，请重试生成。");
  }
}
function resetCandidates() {
  cancelRequest();
  state.searching = state.searched = false;
  state.generationError = "";
  state.result = state.confirmedId = null;
  elements["score-scroll"].replaceChildren();
  for (const item of candidates.splice(0)) {
    URL.revokeObjectURL(item.previewUrl);
  }
}

function present(item) {
  if (!item || state.request || state.searching) return;
  state.result = item;
  state.confirmedId = null;
  elements["score-caption"].textContent = item.caption;
  elements["score-scroll"].replaceChildren(item.image);
  elements["score-scroll"].scrollLeft = 0;
  pulse(item.image);
  render();
  announce(item.notice || "指法标注已核对");
}

// 每个候选独立生成、核验、取回对应资源。只在确认时向曲谱库提交原始相对地址。
async function compute(key, request) {
  const { signal } = request.controller;
  const routes = activeRoutes();
  const { score, settings } = state;
  const { start, end, hand, handSize } = settings;
  const measures = selection();
  const selectedIds = measures.map(m => m.id);
  const data = await post("/api/generate", {
    workflowVersion: 4, musicxml: score.musicxml, start: start + 1, end: end + 1,
    hand, mode: "beginner", handSize, strategy: key,
    routes: Object.fromEntries(Object.entries(routes).map(([side, route]) => [side, route.lane])),
  }, request);
  if (data?.writebackVerified !== true) throw new WorkflowError("指法写回尚未通过核对，请重试生成。");
  const marks = data.measureSignatures;
  if (!/^[a-f0-9]{32}$/.test(data.resultId) || !selectedIds.every(id => typeof marks?.[id] === "string" && marks[id])) {
    throw new WorkflowError("结果信息不完整，请检查本地服务版本。");
  }
  const system = selectSystem(data.systems, score, selectedIds);
  function asset(path) {
    const url = new URL(assetURL(path));
    if (!url.pathname.startsWith("/api/results/" + data.resultId + "/")) throw new Error("结果不匹配");
    return url;
  }
  async function file(path, type) {
    const response = await fetch(asset(path), { signal });
    if (!response.ok || !response.headers.get("Content-Type")?.startsWith(type)) {
      throw new WorkflowError("下载文件未准备好，请重新生成。");
    }
    return response.blob();
  }
  // 整套资源保留在当前页面内，避免服务端淘汰旧条目后预览与下载脱节。
  const [pdf, xml] = await Promise.all([
    file(data.downloads.pdfUrl, "application/pdf"),
    file(data.downloads.musicXmlUrl, "application/vnd.recordare.musicxml+xml"),
  ]);
  const { image, previewUrl } = await loadPreview(asset(system.svgUrl).href, signal);
  if (signal.aborted) {
    URL.revokeObjectURL(previewUrl);
    signal.throwIfAborted();
  }
  image.id = "score-image";
  image.alt = rangeFor(system.measureIds) + "的带指法谱面";
  return {
    id: data.resultId, key, image, previewUrl, verified: true, marks, row: system.measureIds,
    signature: JSON.stringify(selectedIds.map(id => marks[id])),
    files: { pdf, musicxml: xml },
    completed: new Set(), issued: new Set(),
    confirmation: { resultId: data.resultId, downloads: data.downloads },
    summary: describe(measures, hand, handSize),
    caption: "仅预览一行 · " + rangeFor(system.measureIds),
  };
}

async function generate(search = false) {
  if (!canGenerate() || state.request || state.searching) return;
  state.generationError = "";
  state.searching = search;
  const request = beginRequest("generation");
  const initial = state.result;
  let failure = "";
  for (const key of search ? alternatives : ["recommended"]) {
    if (candidates.some(item => item.key === key)) continue;
    try {
      const item = await compute(key, request);
      if (state.request !== request || candidates.some(other => other.signature === item.signature)) {
        URL.revokeObjectURL(item.previewUrl);
        if (state.request !== request) return;
        continue;
      }
      if (initial && item.row.every(id => item.marks[id] === initial.marks[id])) {
        item.notice = "本行指法相同，其他小节有变化。";
      }
      candidates.push(item);
    } catch (error) {
      if (state.request !== request) return;
      failure = search ? "部分指法未能生成，可重试或确认当前指法。"
        : error instanceof WorkflowError ? error.message : "生成失败，请重试。";
    }
  }
  if (!finishRequest(request)) return;
  state.searching = false;
  state.searched = search && !failure;
  state.generationError = failure;
  const selected = search ? candidates.find(item => item !== initial) : candidates[0];
  if (selected) present(selected);
  else render();
}

elements.swap.onclick = () => generate(true);
elements["prev-plan"].onclick = () => present(candidates[candidates.indexOf(state.result) - 1]);
elements["next-plan"].onclick = () => present(candidates[candidates.indexOf(state.result) + 1]);
elements["retry-generation"].onclick = () => generate(Boolean(state.result));
elements["retry-recognition"].onclick = recognize;

const dropZone = document.querySelector(".file-button");
elements["sheet-file"].addEventListener("change", ({ currentTarget: input }) => {
  const file = input.files[0];
  input.value = "";
  if (file) selectFile(file);
});
dropZone.addEventListener("dragover", event => {
  event.preventDefault();
  dropZone.classList.add("dragging");
});
dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragging"));
dropZone.addEventListener("drop", event => {
  event.preventDefault();
  dropZone.classList.remove("dragging");
  const files = event.dataTransfer.files;
  selectFile(files.length === 1 ? files[0] : null);
});

function selectFile(file) {
  const valid = file && (["image/png", "image/jpeg"].includes(file.type) || (!file.type && /\.(png|jpe?g)$/i.test(file.name)));
  elements["file-status"].dataset.error = String(!valid);
  if (valid) {
    resetCandidates();
    state.file = file;
    state.score = null;
    state.settings = freshSettings();
    state.recognitionError = "";
    state.generationError = "";
  }
  const status = !file ? "请一次只拖入一张图片。" : valid ? "点击或拖入新图片即可更换" : state.file
    ? "请选择 PNG 或 JPG。上次选择仍有效。" : "请选择 PNG 或 JPG 格式的图片。";
  elements["file-status"].textContent = status;
  announce(valid ? "乐谱已选择，可以开始识谱。" : status);
  render();
}


function freshSettings() {
  return { start: 0, end: 0, hand: "right", handSize: "M", right: "", left: "" };
}

elements.previous.onclick = event => {
  if (event.detail > 1) return;
  if (state.page === "detail") return navigate("mine");
  if (state.page === "mine" || !state.step) return navigate("home");
  cancelRequest();
  state.searching = false;
  state.confirmedId = null;
  navigate("work", state.step - 1);
};

elements.next.onclick = event => {
  if (event.detail > 1 || elements.next.disabled) return;
  if (state.page !== "work") return navigate("work");
  switch (state.step) {
    case 0:
      navigate("work", 1);
      void recognize();
      break;
    case 1:
      if (!canGenerate()) return;
      navigate("work", 2);
      if (!state.result) void generate();
      break;
    case 2:
      if (!state.result?.verified || state.request) return;
      state.confirmedId = state.result.id;
      navigate("work", 3);
      if (!state.result.save) void save(state.result);
      break;
    case 3:
      navigate("home", 0, true);
      break;
  }
};

// 曲谱库请求与识谱任务独立。切走页面只丢弃过期的视图响应，已确认的保存继续完成。
let listRevision = 0;
let detail = null;

async function library(path = "", body) {
  const response = await fetch("/api/library" + path, {
    ...(body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
    signal: AbortSignal.timeout(15000),
  });
  const data = await response.json();
  if (!response.ok) throw new WorkflowError(data.code);
  return data;
}

function renderSave(item) {
  const expired = item.save === "expired";
  const saved = item.save === "saved";
  elements["download-summary"].textContent = item.summary;
  const status = elements["save-status"];
  status.className = saved ? "ready" : item.save === "pending" ? "loading" : "";
  status.textContent = saved ? "已保存到「我的曲谱」" : expired
    ? "这份练习谱仍可下载。若要再次保存，请重新生成并确认。"
    : item.save === "unsupported" ? "请更新本机服务后重试保存，当前仍可下载。"
    : item.save === "failed" ? "暂未确认保存，仍可下载这份练习谱。"
    : "正在保存到「我的曲谱」…";
  elements["retry-save"].hidden = !expired && !["failed", "unsupported"].includes(item.save);
  elements["retry-save"].textContent = expired ? "重新生成" : "重试保存";
}

async function save(item) {
  if (item !== state.result || state.confirmedId !== item.id || item.save === "pending") return;
  item.save = "pending";
  renderSave(item);
  try {
    const status = await fetch("/api/status", { signal: AbortSignal.timeout(5000) });
    if ((await status.json()).libraryVersion !== 1) {
      item.save = "unsupported";
      return;
    }
    const data = await library("/confirm", item.confirmation);
    if (data.id !== item.id) throw new Error();
    item.save = "saved";
    if (state.page === "mine" && candidates.includes(item)) void listScores();
  } catch (error) {
    item.save = error.message === "result_expired" ? "expired" : "failed";
  } finally {
    if (item === state.result && state.confirmedId === item.id) renderSave(item);
  }
}

elements["retry-save"].onclick = () => {
  if (state.result.save === "expired") openDialog("regenerate");
  else void save(state.result);
};

function libraryStatus(title, message = "", retry = false) {
  elements["library-heading"].textContent = title;
  elements["library-message"].textContent = message;
  elements.reload.hidden = !retry;
  elements["library-status"].hidden = !title;
  elements.list.hidden = Boolean(title);
}

async function listScores() {
  const revision = ++listRevision;
  libraryStatus("正在读取曲谱…");
  elements.rows.replaceChildren();
  try {
    const { items } = await library();
    if (state.page !== "mine" || revision !== listRevision) return;
    if (!Array.isArray(items)) throw new Error();
    if (!items.length) return libraryStatus("还没有保存的曲谱", "确认指法后，练习谱会自动保存在这台电脑上。");
    for (const item of items) {
      const row = document.createElement("button");
      row.className = "row";
      const name = document.createElement("span");
      name.className = "name";
      name.textContent = item.name;
      const info = document.createElement("span");
      info.className = "info";
      info.textContent = describe(item.measures, item.hand, item.handSize);
      const time = document.createElement("time");
      time.dateTime = item.savedAt;
      time.textContent = new Date(item.savedAt).toLocaleString("zh-CN", { dateStyle: "short", timeStyle: "short" });
      row.append(name, info, time);
      row.onclick = () => openScore(item);
      elements.rows.append(row);
    }
    libraryStatus("");
  } catch {
    if (state.page === "mine" && revision === listRevision) {
      libraryStatus("暂时无法读取曲谱", "请稍后重试，当前标注仍然保留。", true);
    }
  }
}
elements.reload.onclick = listScores;

function clearDetail() {
  if (detail?.previewUrl) URL.revokeObjectURL(detail.previewUrl);
  detail = null;
  elements.saved.hidden = elements.manage.hidden = true;
  elements["saved-scroll"].replaceChildren();
  setLibraryDownloads(null);
}

async function openScore(item) {
  clearDetail();
  const current = { id: item.id };
  detail = current;
  elements["score-name"].textContent = item.name;
  elements["detail-summary"].textContent = describe(item.measures, item.hand, item.handSize);
  statusText("detail-status", "正在打开曲谱…", true);
  elements["retry-detail"].hidden = true;
  navigate("detail");
  try {
    if (!/^[a-f0-9]{32}$/.test(item.id)) throw new Error();
    const data = await library("/" + item.id);
    if (current !== detail) return;
    if (data.id !== item.id) throw new Error();
    const path = "/api/library/" + data.id + "/";
    const system = data.systems.find(row => row.annotatedMeasureIds.length);
    if (!system.svgUrl.startsWith(path) || !new URL(assetURL(system.svgUrl)).pathname.startsWith(path) || data.downloads.pdfUrl !== path + "piano-fingering.pdf"
      || data.downloads.musicXmlUrl !== path + "piano-fingering.musicxml") throw new Error();
    current.files = { pdf: data.downloads.pdfUrl, musicXml: data.downloads.musicXmlUrl };
    current.name = data.name;
    elements["score-name"].textContent = data.name;
    elements.manage.hidden = false;
    elements.saved.hidden = false;
    setLibraryDownloads(current.files, data.name);
    const { image, previewUrl } = await loadPreview(system.svgUrl, AbortSignal.timeout(15000));
    if (current !== detail) return URL.revokeObjectURL(previewUrl);
    current.previewUrl = previewUrl;
    image.alt = "已保存的带指法谱行";
    elements["saved-scroll"].replaceChildren(image);
    statusText("detail-status", "");
  } catch (error) {
    if (current !== detail) return;
    const missing = error.message === "not_found";
    statusText("detail-status", missing ? "曲谱已不存在，请返回列表。" : "暂时无法打开谱面，请重试。");
    elements["retry-detail"].hidden = missing;
    elements["retry-detail"].onclick = () => openScore(item);
  }
}

const prompts = {
  new: ["新建标注？", "新建会清除当前进度和未保存的下载，已保存的曲谱会保留。", "新建标注"],
  regenerate: ["重新生成指法？", "当前下载将失效，请先下载需要保留的文件。", "重新生成"],
  rename: ["重命名曲谱", "请输入 1–80 个字符。", "保存"],
  delete: ["删除曲谱？", "这份练习谱和它的下载文件将从「我的」中移除，删除后无法恢复。", "确认删除"],
};

function openDialog(action) {
  const [title, message, confirm] = prompts[action];
  elements.dialog.dataset.action = action;
  elements["dialog-title"].textContent = title;
  elements["dialog-message"].textContent = message;
  elements["dialog-error"].textContent = "";
  elements.accept.textContent = confirm;
  elements.name.hidden = action !== "rename";
  elements.name.value = detail?.name || "";
  elements.dialog.showModal();
  if (action === "rename") elements.name.select();
  else elements.cancel.focus();
}

for (const action of ["rename", "delete", "new"]) elements[action].onclick = () => openDialog(action);
elements.cancel.onclick = () => elements.dialog.close();
elements.dialog.oncancel = event => { if (elements.accept.disabled) event.preventDefault(); };
elements["prompt-form"].onsubmit = async event => {
  event.preventDefault();
  if (elements.accept.disabled) return;
  const action = elements.dialog.dataset.action;
  if (action === "new" || action === "regenerate") {
    elements.dialog.close();
    if (action === "new") {
      clearSession();
      navigate("work", 0);
    } else {
      resetCandidates();
      navigate("work", 2);
      void generate();
    }
    return;
  }
  const name = elements.name.value.trim();
  if (action === "rename" && !name) {
    elements["dialog-error"].textContent = "请输入曲名。";
    return;
  }
  elements.accept.disabled = elements.cancel.disabled = true;
  try {
    const data = await library("/" + detail.id + "/" + action, action === "rename" ? { name } : {});
    elements.dialog.close();
    if (action === "rename") {
      elements["score-name"].textContent = detail.name = data.name;
      setLibraryDownloads(detail.files, data.name);
    } else {
      const item = candidates.find(candidate => candidate.id === detail.id);
      if (item) item.save = "expired";
      navigate("mine");
    }
  } catch (error) {
    elements["dialog-error"].textContent = error.message === "not_found"
      ? "曲谱已不存在，请返回列表。" : "操作未完成，请重试。";
  } finally {
    elements.accept.disabled = elements.cancel.disabled = false;
  }
};

render();
