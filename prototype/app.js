const elements = Object.fromEntries(
  [...document.querySelectorAll("[id]")].map(element => [element.id, element])
);
// 插画只绘制一次，使用固定星图，页面切换时保持位置。
function drawNight() {
  let seed = 311;
  function random() {
    seed = (seed * 16807) % 2147483647;
    return seed / 2147483647;
  }
  function shape(group, tag, attrs) {
    const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
    elements[group].append(el);
  }
  for (let i = 0; i < 170; i++) {
    shape("stars", "circle", { cx: random()*560, cy: random()*458, r: .35 + random()*1.2, opacity: .25 + random()*.75 });
  }
  for (let i = 0; i < 195; i++) {
    const y = random()*145;
    const light = i % 2;
    shape("ripples", "rect", { x: light ? 320 + (random()-.5)*(38+y*1.6) : random()*560,
      y: y+543, width: random()*38+2, height: random()*2+.45, rx: 1,
      fill: light ? "#ffdfaa" : "#c5dbff", opacity: random()*(light ? .87 : .5) });
  }
  // 曲线上的每个琴键共用相邻键的边界，按每组二、三个黑键排列。
  function point(x, depth) {
    const y = 650 + 54*Math.cos((x-230)/124);
    return [(x + (x-280)*depth*.36).toFixed(2), (y + depth*(174 - x*.08)).toFixed(2)].join(",");
  }
  function key(x, width, top, bottom, fill, stroke) {
    const points = [point(x, top), point(x+width, top), point(x+width, bottom), point(x, bottom)];
    shape("keys", "polygon", { points: points.join(" "), fill, stroke, "stroke-linejoin": "round" });
  }
  for (let i = -1; i < 20; i++) {
    key(i*29,29,-.035,0,"#142451","#142451");
    key(i*29,29,1,1.09,"#6273a7","#16234a");
    key(i*29,29,0,1,"url(#ivory)","#283c71");
  }
  for (let i = 0; i < 21; i++) {
    if ([0,3].includes(i%7)) continue;
    key(i*29-8,18,0,.65,"#0c1534","#0c1534");
    key(i*29-9,16,0,.60,"url(#ebony)","#101e44");
  }
}
drawNight();

const panels = [...document.querySelectorAll(".step")];
const progress = [...document.querySelectorAll(".progress li")];
const labels = {
  hand: { right: "仅右手", left: "仅左手", both: "双手" },
};
const minMeasures = 4;
const maxMeasures = 8;
const handsBySelection = { right: ["right"], left: ["left"], both: ["right", "left"] };
const routeLabels = { right: "右手", left: "左手" };
const state = {
  step: 0,
  file: null,
  score: null,
  settings: { start: 0, end: 0, hand: "right", version: "original", handSize: "M", right: "", left: "" },
  result: null,
  confirmedId: null,
  editSettings: null,
  request: null,
  recognitionError: "",
  generationError: "",
};

class WorkflowError extends Error {}

document.addEventListener("keydown", () => document.body.classList.add("keyboard"));
document.addEventListener("pointerdown", () => document.body.classList.remove("keyboard"));

function announce(message) {
  elements.announcement.textContent = message;
}

function rangeFor(ids) {
  const first = state.score.measureLabels.get(ids[0]);
  const last = state.score.measureLabels.get(ids.at(-1));
  return ids.length === 1 ? `第 ${first} 小节` : `第 ${first}–${last} 小节`;
}

function annotationRanges(system) {
  const groups = [];
  let group = [];
  for (const id of system.measureIds) {
    if (system.annotatedMeasureIds.includes(id)) {
      if (!group.length) groups.push(group);
      group.push(id);
    } else {
      group = [];
    }
  }
  return groups.map(rangeFor).join("、");
}

function sameSettings(settings) {
  return settings && Object.keys(state.settings).every(key => state.settings[key] === settings[key]);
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

function renderSettings() {
  elements["version-hint"].textContent = state.settings.version === "beginner"
    ? "生成后可比较不同指法，也可查看原版。" : "使用 PianoPlayer 原版指法。";
  const count = rangeCount();
  const valid = validRange();
  const message = valid ? `已选 ${count} 小节`
    : state.score.measures.length < minMeasures ? "这页不足 4 小节，请更换文件。"
    : count <= 0 ? "结束小节不能早于起始小节。"
    : "请选择 4–8 小节。";
  for (const id of ["start-measure", "end-measure"]) {
    elements[id].setAttribute("aria-invalid", String(!valid));
  }
  elements["range-status"].textContent = message;
  elements["range-status"].dataset.error = String(!valid);
  renderRoutes();
  return message;
}

function renderOperation(id, requestKind, message, error) {
  const status = elements[id];
  const busy = state.request?.kind === requestKind;
  status.hidden = !message;
  status.textContent = message;
  status.dataset.error = String(Boolean(error));
  status.toggleAttribute("data-spinner", busy && state.request.showSpinner);
  status.classList.toggle("complete", Boolean(message && !busy && !error));
}

function render() {
  const { step, file, score, request, result, editSettings, recognitionError, generationError } = state;
  const recognizing = request?.kind === "recognition";
  const generating = request?.kind === "generation";
  const editing = Boolean(editSettings);
  const ready = Boolean(result);
  const canDownload = step === 3 && ready && state.confirmedId === result.id;
  const showRecognitionSettings = step === 1 && Boolean(score);
  const showEditor = step === 2 && editing;
  const settingsHost = showEditor ? elements["regeneration-settings"] : elements["recognition-settings"];

  document.body.dataset.step = step + 1;
  document.body.classList.toggle("has-file", Boolean(file));
  panels.forEach((panel, index) => { panel.hidden = index !== step; });
  progress.forEach((item, index) => {
    if (index === step) item.setAttribute("aria-current", "step");
    else item.removeAttribute("aria-current");
    item.toggleAttribute("data-complete", index < step);
  });
  elements["step-count"].textContent = `第 ${step + 1} 步 / 共 ${panels.length} 步`;
  elements["file-label"].textContent = file ? "乐谱已选择" : "点击选择图片";

  elements["recognition-settings"].hidden = !showRecognitionSettings;
  elements.regeneration.hidden = !showEditor;
  elements.settings.hidden = !(showRecognitionSettings || showEditor);
  if (!elements.settings.hidden && elements.settings.parentElement !== settingsHost) {
    settingsHost.append(elements.settings);
  }
  if (!elements.settings.hidden) renderSettings();

  renderComparison();
  const recognitionMessage = recognizing ? "正在识谱…" : score ? "识谱完成" : recognitionError;
  const generationMessage = generating
    ? "正在生成" + planName(currentPlan()) + "…"
    : generationError;
  renderOperation("recognition-status", "recognition", recognitionMessage, recognitionError);
  renderOperation("generation-status", "generation", generationMessage, generationError);
  if (!generating) elements["generation-status"].style.minHeight = "";
  elements["generation-status"].hidden ||= editing;
  elements["retry-recognition"].hidden = !recognitionError;
  elements["retry-generation"].hidden = !generationError || editing;
  elements["score-preview"].hidden = !ready || editing;
  elements.verification.hidden = result?.verified !== true;
  elements["cancel-edit"].hidden = !editing;

  elements.previous.hidden = step === 0 || editing;
  elements["edit-result"].hidden = step !== 2 || (!ready && !generationError) || editing;

  elements.next.hidden = step === 3 || (step === 2 && Boolean(generationError) && !editing);
  if (step === 0) {
    elements.next.textContent = "开始识谱";
    elements.next.disabled = !file;
  } else if (step === 1) {
    elements.next.textContent = ready ? "查看预览" : "生成指法";
    elements.next.disabled = !canGenerate() || recognizing;
  } else if (step === 2) {
    elements.next.textContent = editing ? "重新生成" : currentPlan() === "original" ? "确认原版，去下载" : "确认此方案，去下载";
    elements.next.disabled = editing ? !canGenerate() || (ready && sameSettings(editSettings)) : !ready;
  }

  for (const [id, key] of [["download-pdf", "pdf"], ["download-musicxml", "musicXml"]]) {
    if (canDownload) {
      elements[id].href = result.downloads[key];
      elements[id].download = "钢琴练习谱_" + result.summary.replaceAll(" · ", "_") + (key === "pdf" ? ".pdf" : ".musicxml");
    } else elements[id].removeAttribute("href");
  }
  elements["download-summary"].textContent = canDownload ? result.summary : "";
  elements["download-scope"].textContent = canDownload ? result.scope : "";
}

function showStep(step, animate = false) {
  panels[state.step].classList.remove("entering");
  panels[step].classList.toggle("reverse", step < state.step);
  state.step = step;
  panels[step].classList.toggle("entering", animate);
  render();
  panels[step].querySelector("h1").focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

function invalidateResult() {
  state.result = null;
  state.confirmedId = null;
  elements["score-scroll"].replaceChildren();
  elements["score-preview"].classList.remove("entering");
}

function finishRequest(request) {
  if (state.request !== request) return false;
  clearTimeout(request.spinnerTimer);
  state.request = null;
  return true;
}

function cancelRequest() {
  const request = state.request;
  if (request && finishRequest(request)) request.controller.abort();
}

function beginRequest(kind) {
  const request = { kind, controller: new AbortController(), showSpinner: false };
  state.request = request;
  request.spinnerTimer = setTimeout(() => {
    if (state.request !== request) return;
    request.showSpinner = true;
    render();
  }, 200);
  render();
  announce(kind === "recognition" ? "正在识谱"
    : "正在生成" + planName(currentPlan()));
  return request;
}

// POST /api/recognize accepts the PNG or JPEG bytes and returns recognized MusicXML and route choices.
// POST /api/generate returns resultId, writebackVerified, systems and downloads.
// Systems are in engraving order, with measureIds, annotatedMeasureIds, staffCount and svgUrl.
// Both download URLs must be ready and resolve to whole-page files for the returned resultId.
// 服务端一次只处理一份乐谱。旧任务已开始时等它释放资源，跳过排队中已取消的选择。
let pendingJob = Promise.resolve();
function post(path, body, signal) {
  const queued = pendingJob.then(async () => {
    signal.throwIfAborted();
    const data = await sendRequest(path, body);
    signal.throwIfAborted();
    return data;
  });
  pendingJob = queued.catch(() => {});
  return queued;
}

async function sendRequest(path, body) {
  if (location.protocol === "file:") {
    throw new WorkflowError("请通过已接入服务的本地网址打开页面。");
  }
  const json = !(body instanceof File);
  const response = await fetch(path, {
    method: "POST",
    body: json ? JSON.stringify(body) : body,
    headers: json ? { "Content-Type": "application/json" } : { "X-Piano-Workflow": "4" },
  });
  if ([404, 405, 501].includes(response.status)) {
    const service = path === "/api/recognize" ? "识谱" : "生成";
    throw new WorkflowError(`${service}服务暂未接入。`);
  }
  if (!response.ok) {
    const failure = await response.json().catch(() => null);
    if (typeof failure?.error === "string" && failure.error) throw new WorkflowError(failure.error);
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
    const score = prepareScore(await post("/api/recognize", state.file, request.controller.signal));
    if (!finishRequest(request)) return;
    state.score = score;
    state.settings.start = 0;
    state.settings.end = Math.min(minMeasures, score.measures.length) - 1;
    for (const [id, key] of [["start-measure", "start"], ["end-measure", "end"]]) {
      elements[id].replaceChildren(...score.measures.map(({ label }, index) => new Option(label, index)));
      elements[id].value = state.settings[key];
    }
    elements["available-range"].textContent = `可选范围：${rangeFor(score.measures.map(({ id }) => id))}`;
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

const plans = {
  recommended: ["推荐方案", "综合考虑手指移动与弹奏衔接。"],
  fewer_shifts: ["少换位", "尽量减少手掌位置的移动。"],
  fewer_crossings: ["少穿指", "尽量减少拇指穿过和其他手指跨过拇指的动作。"],
};
const sizes = { S: "偏小", M: "标准", L: "偏大" };
const candidates = new Map();
let strategy = "recommended";
let comparing = false;

function currentPlan() {
  return comparing || state.settings.version === "original" ? "original" : strategy;
}

function planName(key) {
  return key === "original" ? "原版" : plans[key][0];
}

function summary() {
  const { start, end, hand, handSize } = state.settings;
  const ids = state.score.measures.slice(start, end + 1).map(m => m.id);
  const version = currentPlan() === "original" ? "原版" : "初学者版";
  return [rangeFor(ids), labels.hand[hand], sizes[handSize] + "手型", version].join(" · ");
}

function renderComparison() {
  const visible = state.step === 2 && !state.editSettings;
  elements.comparison.hidden = !visible;
  if (!visible) return;
  elements["preview-summary"].textContent = summary();
  elements.compare.hidden = state.settings.version !== "beginner";
  elements.compare.textContent = comparing ? "返回初学者版" : "查看原版";
  elements.plans.hidden = currentPlan() === "original";
  for (const input of elements.plans.elements) {
    input.checked = input.value === strategy;
    const duplicate = candidates.get(input.value)?.key;
    input.disabled = Boolean(duplicate && duplicate !== input.value);
    input.parentElement.title = input.disabled ? "与" + planName(duplicate) + "相同" : "";
    input.setAttribute("aria-label", planName(input.value) + input.parentElement.title);
  }
  elements["plan-hint"].textContent = state.result?.notice || plans[strategy][1];
}

function resetCandidates() {
  invalidateResult();
  for (const item of new Set(candidates.values())) {
    for (const url of [item.previewUrl, ...Object.values(item.downloads)]) URL.revokeObjectURL(url);
  }
  candidates.clear();
  strategy = "recommended";
  comparing = false;
}

function present(item, animate = true) {
  state.result = item;
  if (item.key !== "original") strategy = item.key;
  elements["score-caption"].textContent = item.caption;
  elements["preview-scope"].textContent = item.scope;
  elements["score-scroll"].replaceChildren(item.image);
  elements["score-scroll"].scrollLeft = 0;
  elements["score-preview"].classList.toggle("entering", animate);
  render();
  announce(item.notice || planName(item.key) + "已就绪，指法写回核对成功。");
}

function remember(item) {
  if (item.key === "original") {
    candidates.set(item.key, item);
    return item;
  }
  // 已核验的整段指法相同才合并。即使乱序完成，也优先保留推荐方案。
  const same = [...new Set(candidates.values())].find(other =>
    other.key !== "original" && other.signature === item.signature);
  if (same) {
    const keep = item.key === "recommended" ? item : same;
    const drop = keep === item ? same : item;
    for (const [key, value] of candidates) if (value === drop) candidates.set(key, keep);
    candidates.set(item.key, keep);
    for (const url of [drop.previewUrl, ...Object.values(drop.downloads)]) URL.revokeObjectURL(url);
    keep.notice = Object.keys(plans).every(key => candidates.get(key) === keep)
      ? "三种方案的指法相同，已保留推荐方案。"
      : planName(drop.key) + "与" + planName(keep.key) + "相同，已合并。";
    return keep;
  }
  candidates.set(item.key, item);
  const base = candidates.get("recommended");
  if (base && item !== base && item.row.every(id => item.marks[id] === base.marks[id])) {
    item.notice = "本行与推荐方案相同，其他小节的指法有所不同。";
  }
  return item;
}

async function generate() {
  if (!canGenerate()) return;
  cancelRequest();
  const routes = activeRoutes();
  if (state.editSettings) window.scrollTo(0, 0);
  const { score, settings } = state;
  const { start, end, hand, handSize } = settings;
  const key = currentPlan();
  const mode = key === "original" ? "original" : "beginner";
  const selectedIds = score.measures.slice(start, end + 1).map(({ id }) => id);
  const previous = state.result;
  if (previous && !elements["score-preview"].hidden) {
    elements["generation-status"].style.minHeight = elements["score-preview"].offsetHeight + "px";
  }
  invalidateResult();
  state.editSettings = null;
  state.generationError = "";
  if (candidates.has(key)) return present(candidates.get(key), false);
  const request = beginRequest("generation");
  const signal = request.controller.signal;
  try {
    const data = await post("/api/generate", {
      workflowVersion: 4, musicxml: score.musicxml, start: start + 1, end: end + 1,
      hand, mode, handSize, ...(mode === "beginner" ? { strategy: key } : {}),
      routes: Object.fromEntries(Object.entries(routes).map(([side, route]) => [side, route.lane])),
    }, signal);
    if (data?.writebackVerified !== true) throw new WorkflowError("指法写回尚未通过核对，请重试生成。");
    const marks = data.measureSignatures;
    if (!data.resultId || !selectedIds.every(id => typeof marks?.[id] === "string" && marks[id])) {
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
    if (!finishRequest(request)) {
      URL.revokeObjectURL(previewUrl);
      return;
    }
    image.id = "score-image";
    image.alt = rangeFor(system.measureIds) + "的带指法谱面，" + (system.staffCount === 2 ? "包含上下两条谱表" : "包含一条谱表");
    const item = remember({
      id: data.resultId, key, image, previewUrl, verified: true, marks, row: system.measureIds,
      signature: JSON.stringify(selectedIds.map(id => marks[id])),
      downloads: { pdf: URL.createObjectURL(pdf), musicXml: URL.createObjectURL(xml) },
      summary: summary() + (mode === "beginner" ? " · " + planName(key) : ""),
      caption: "预览" + rangeFor(system.measureIds) + " · 本行" + annotationRanges(system) + "已加指法",
      scope: "下载保留整页，仅对" + rangeFor(selectedIds) + "添加本次指法。",
    });
    present(item, item !== previous && item.key === key);
  } catch (error) {
    if (!finishRequest(request)) return;
    state.generationError = error instanceof WorkflowError ? error.message : planName(key) + "生成失败，请重试。";
    announce(state.generationError);
    render();
  }
}

elements.plans.addEventListener("change", event => {
  strategy = event.target.value;
  void generate();
});
elements.compare.addEventListener("click", () => {
  comparing = !comparing;
  void generate();
});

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
    cancelRequest();
    resetCandidates();
    state.file = file;
    state.score = null;
    state.settings.right = "";
    state.settings.left = "";
    state.recognitionError = "";
    state.generationError = "";
  }
  const status = !file ? "请一次只拖入一张图片。" : valid ? "点击或拖入新图片即可更换" : state.file
    ? "请选择 PNG 或 JPG。上次选择仍有效。" : "请选择 PNG 或 JPG 格式的图片。";
  elements["file-status"].textContent = status;
  announce(valid ? "乐谱已选择，可以开始识谱。" : status);
  render();
}

elements.settings.addEventListener("submit", event => event.preventDefault());
elements.settings.addEventListener("change", ({ target }) => {
  const settings = {
    start: Number(elements["start-measure"].value),
    end: Number(elements["end-measure"].value),
    hand: elements.settings.elements.hand.value,
    handSize: elements.settings.elements.handSize.value,
    version: elements.settings.elements.version.value,
    right: state.settings.right,
    left: state.settings.left,
  };
  if (target.id === "route-right") settings.right = target.value;
  if (target.id === "route-left") settings.left = target.value;
  if (["hand", "start", "end"].some(key => settings[key] !== state.settings[key])) {
    settings.left = "";
    settings.right = "";
  }
  if (sameSettings(settings)) return;
  const previousResult = !state.editSettings && state.result;
  state.settings = settings;
  cancelRequest();
  if (!state.editSettings) {
    resetCandidates();
    state.generationError = "";
  }
  render();
  const rangeMessage = elements["range-status"].textContent;
  announce(previousResult ? `${rangeMessage}，原预览已失效。` : rangeMessage);
});

elements.previous.addEventListener("click", event => {
  if (state.step === 0 || event.detail > 1) return;
  const interrupted = state.request?.kind;
  cancelRequest();
  if (state.editSettings && !sameSettings(state.editSettings)) {
    resetCandidates();
    state.generationError = "";
  }
  state.editSettings = null;
  showStep(state.step - 1, event.detail > 0);
  if (interrupted) announce(interrupted === "recognition" ? "已返回，识谱已取消。" : "已返回，生成已取消。");
});

elements.next.addEventListener("click", event => {
  if (state.request || elements.next.disabled || event.detail > 1) return;
  const animate = event.detail > 0;
  if (state.step === 0 && state.file) {
    showStep(1, animate);
    void recognize();
  } else if (state.step === 1 && canGenerate()) {
    showStep(2, animate);
    if (!state.result) void generate();
  } else if (state.step === 2 && state.editSettings && canGenerate()) {
    if (state.result && sameSettings(state.editSettings)) return;
    panels[2].querySelector("h1").focus();
    resetCandidates();
    void generate();
  } else if (state.step === 2 && state.result) {
    state.confirmedId = state.result.id;
    showStep(3, animate);
  }
});

elements["retry-recognition"].addEventListener("click", () => {
  elements["recognition-heading"].focus();
  void recognize();
});
elements["retry-generation"].addEventListener("click", () => {
  elements["preview-heading"].focus();
  void generate();
});
elements["edit-result"].addEventListener("click", () => {
  if (state.request || (!state.result && !state.generationError)) return;
  state.editSettings = { ...state.settings };
  render();
  elements["start-measure"].focus();
});
elements["cancel-edit"].addEventListener("click", () => {
  state.settings = state.editSettings;
  state.editSettings = null;
  for (const name of ["hand", "handSize", "version"]) elements.settings.elements[name].value = state.settings[name];
  elements["start-measure"].value = state.settings.start;
  elements["end-measure"].value = state.settings.end;
  render();
  elements["edit-result"].focus();
});

render();
