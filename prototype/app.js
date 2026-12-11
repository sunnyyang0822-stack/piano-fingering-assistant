const elements = Object.fromEntries(
  [...document.querySelectorAll("[id]")].map(element => [element.id, element])
);
const panels = [...document.querySelectorAll(".step")];
const progress = [...document.querySelectorAll(".progress li")];
const labels = {
  hand: { right: "仅右手", left: "仅左手", both: "双手" },
  version: { original: "原版", beginner: "初学者版" },
};
const minMeasures = 4;
const maxMeasures = 8;
const handsBySelection = { right: ["right"], left: ["left"], both: ["right", "left"] };
const routeLabels = { right: "右手", left: "左手" };
const state = {
  step: 0,
  file: null,
  score: null,
  settings: { start: 0, end: 0, hand: "right", version: "original", right: "", left: "" },
  result: null,
  confirmedId: null,
  editSettings: null,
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

function candidateRoutes(hand) {
  const { start, end } = state.settings;
  return state.score.parts.flatMap(part => part.routes.flatMap(route => {
    if (route.hand !== hand || end >= route.activity.length) return [];
    const activity = route.activity.slice(start, end + 1);
    if (!activity.some(value => value & 1) || activity.some(value => value & 6)) return [];
    const lane = { part: part.index, staff: route.staff, voice: route.voice };
    return [{
      lane,
      id: JSON.stringify(lane),
      label: `${part.name} · 谱表 ${route.staff} · 声部 ${route.voice}`,
      marked: route.marked.slice(start, end + 1).some(Boolean),
    }];
  }));
}

function routeOptions(hand) {
  const candidates = candidateRoutes(hand);
  const marked = candidates.filter(route => route.marked);
  return marked.length ? marked : candidates;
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
  for (const [hand, label] of Object.entries(routeLabels)) {
    const visible = combined || hand === state.settings.hand;
    const field = elements[`route-field-${hand}`];
    field.hidden = !visible;
    if (!visible) continue;
    const options = routeOptions(hand);
    const control = elements[`route-${hand}`];
    const current = state.settings[hand];
    const choice = options.some(route => route.id === current) ? current : options.length === 1 ? options[0].id : "";
    const disabled = options.length <= 1;
    control.hidden = disabled;
    control.disabled = disabled;
    const message = elements[`route-summary-${hand}`];
    message.hidden = !disabled;
    message.textContent = options.length === 1 ? options[0].label
      : `选段内没有可用于${label}的单声部。`;
    const signature = JSON.stringify(options);
    if (control.dataset.signature !== signature) {
      control.replaceChildren(new Option("请选择谱表和声部", ""),
        ...options.map(route => new Option(route.label, route.id)));
      control.dataset.signature = signature;
    }
    control.value = choice;
  }
  const routes = activeRoutes();
  elements["route-status"].textContent = routes ? "" :
    combined ? "请为两手各选一个不同的谱表或声部。" : "请选择要生成指法的谱表和声部。";
}

function canGenerate() {
  return validRange() && Boolean(activeRoutes());
}

function renderSettings() {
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

  panels.forEach((panel, index) => { panel.hidden = index !== step; });
  progress.forEach((item, index) => {
    if (index === step) item.setAttribute("aria-current", "step");
    else item.removeAttribute("aria-current");
    item.toggleAttribute("data-complete", index < step);
  });
  elements["step-count"].textContent = `第 ${step + 1} 步 / 共 ${panels.length} 步`;
  elements["file-label"].textContent = file ? "更换文件" : "选择文件";

  elements["recognition-settings"].hidden = !showRecognitionSettings;
  elements.regeneration.hidden = !showEditor;
  elements.settings.hidden = !(showRecognitionSettings || showEditor);
  if (!elements.settings.hidden && elements.settings.parentElement !== settingsHost) {
    settingsHost.append(elements.settings);
  }
  if (!elements.settings.hidden) renderSettings();

  const recognitionMessage = recognizing ? "正在识谱…" : score ? "识谱完成" : recognitionError;
  const generationMessage = generating
    ? (request.regeneration ? "正在重新生成…" : "正在生成预览…")
    : generationError;
  renderOperation("recognition-status", "recognition", recognitionMessage, recognitionError);
  renderOperation("generation-status", "generation", generationMessage, generationError);
  elements["retry-recognition"].hidden = !recognitionError;
  elements["retry-generation"].hidden = !generationError || editing;
  elements["score-preview"].hidden = !ready || editing;
  elements.verification.hidden = result?.verified !== true;
  elements["cancel-edit"].hidden = !editing || (!ready && !generationError);

  elements.previous.hidden = step === 0;
  elements["edit-result"].hidden = step !== 2 || (!ready && !generationError) || editing;
  elements["edit-result"].textContent = ready ? "重新生成" : "调整设置";
  elements.next.hidden = step === 3 || (step === 2 && Boolean(generationError) && !editing);
  if (step === 0) {
    elements.next.textContent = "下一步：识谱";
    elements.next.disabled = !file;
  } else if (step === 1) {
    elements.next.textContent = ready ? "下一步：看预览" : "下一步：生成预览";
    elements.next.disabled = !canGenerate() || recognizing;
  } else if (step === 2) {
    elements.next.textContent = editing ? "生成新预览" : "确认并继续";
    elements.next.disabled = editing ? !canGenerate() || (ready && sameSettings(editSettings)) : !ready;
    if (generating) elements.next.textContent = generationMessage;
  }

  for (const [id, key] of [["download-pdf", "pdf"], ["download-musicxml", "musicXml"]]) {
    if (canDownload) elements[id].href = result.downloads[key];
    else elements[id].removeAttribute("href");
  }
  elements["download-summary"].textContent = canDownload ? result.summary : "";
  elements["download-scope"].textContent = canDownload ? result.scope : "";
}

function showStep(step, animate = false) {
  panels[state.step].classList.remove("entering");
  state.step = step;
  panels[step].classList.toggle("entering", animate);
  render();
  panels[step].querySelector("h1").focus();
}

function invalidateResult() {
  if (state.result) URL.revokeObjectURL(state.result.previewUrl);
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

function beginRequest(kind, regeneration = false) {
  const request = { kind, regeneration, controller: new AbortController(), showSpinner: false };
  state.request = request;
  request.spinnerTimer = setTimeout(() => {
    if (state.request !== request) return;
    request.showSpinner = true;
    render();
  }, 200);
  render();
  announce(kind === "recognition" ? "正在识谱"
    : regeneration ? "正在重新生成" : "正在生成预览");
  return request;
}

// POST /api/recognize accepts the PNG or JPEG bytes and returns recognized MusicXML and route choices.
// POST /api/generate returns resultId, writebackVerified, systems and downloads.
// Systems are in engraving order, with measureIds, annotatedMeasureIds, staffCount and svgUrl.
// Both download URLs must be ready and resolve to whole-page files for the returned resultId.
async function post(path, body, signal) {
  if (location.protocol === "file:") {
    throw new WorkflowError("请通过已接入服务的本地网址打开页面。");
  }
  const json = !(body instanceof File);
  const response = await fetch(path, {
    method: "POST",
    body: json ? JSON.stringify(body) : body,
    headers: json ? { "Content-Type": "application/json" } : { "X-Piano-Workflow": "4" },
    signal,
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
  const { musicxml, measures, staffCount, parts } = data ?? {};
  const validMeasures = Array.isArray(measures) && measures.length > 0
    && measures.every(measure => typeof measure?.id === "string" && measure.id
      && typeof measure.label === "string" && measure.label);
  if (typeof musicxml !== "string" || !musicxml || !validMeasures || !Array.isArray(parts)
    || !Number.isInteger(staffCount) || staffCount < 1) {
    throw new WorkflowError("识谱服务没有返回可用的小节，请重试或更换文件。");
  }
  const measureLabels = new Map(measures.map(({ id, label }) => [id, label]));
  if (measureLabels.size !== measures.length) throw new Error("Duplicate measure ID");
  return { musicxml, parts, measures, measureLabels, staffCount };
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

async function generate(regeneration = false) {
  if (state.request || !canGenerate()) return;
  const routes = activeRoutes();
  const { score, settings } = state;
  const { start, end, hand, version } = settings;
  const selectedIds = score.measures.slice(start, end + 1).map(({ id }) => id);
  invalidateResult();
  state.editSettings = null;
  state.generationError = "";
  const request = beginRequest("generation", regeneration);
  try {
    const data = await post("/api/generate", {
      workflowVersion: 4,
      musicxml: score.musicxml,
      start: start + 1,
      end: end + 1,
      hand,
      mode: version,
      routes: Object.fromEntries(Object.entries(routes).map(([key, route]) => [key, route.lane])),
    }, request.controller.signal);
    if (data?.writebackVerified !== true) {
      throw new WorkflowError("指法写回尚未通过核对，请重试生成。");
    }
    if (typeof data.resultId !== "string" || !data.resultId) throw new Error("Missing result ID");
    const system = selectSystem(data.systems, score, selectedIds);
    const downloads = {
      pdf: assetURL(data.downloads?.pdfUrl),
      musicXml: assetURL(data.downloads?.musicXmlUrl),
    };
    const { image, previewUrl } = await loadPreview(system.svgUrl, request.controller.signal);
    if (!finishRequest(request)) {
      URL.revokeObjectURL(previewUrl);
      return;
    }
    const summary = `${labels.hand[hand]} · ${labels.version[version]}`;
    const scope = `下载保留整页，仅对${rangeFor(selectedIds)}添加本次指法。`;
    const caption = `预览${rangeFor(system.measureIds)} · ${summary} · 本行${annotationRanges(system)}已加指法`;
    state.result = { id: data.resultId, downloads, previewUrl, summary, scope, verified: true };
    elements["score-caption"].textContent = caption;
    elements["preview-scope"].textContent = scope;
    image.id = "score-image";
    image.alt = `${rangeFor(system.measureIds)}的带指法谱面，${system.staffCount === 2
      ? "包含上下两条谱表" : "包含一条谱表"}。`;
    elements["score-scroll"].replaceChildren(image);
    elements["score-scroll"].scrollLeft = 0;
    elements["score-preview"].classList.add("entering");
    announce("预览已就绪，指法写回核对成功。");
  } catch (error) {
    if (!finishRequest(request)) return;
    state.generationError = error instanceof WorkflowError ? error.message : "生成失败，请重试。";
    announce(state.generationError);
  }
  render();
}

elements["sheet-file"].addEventListener("change", ({ currentTarget: input }) => {
  const file = input.files[0];
  if (!file) return;
  input.value = "";
  const valid = ["image/png", "image/jpeg"].includes(file.type) || (!file.type && /\.(png|jpe?g)$/i.test(file.name));
  elements["file-status"].dataset.error = String(!valid);
  if (valid) {
    cancelRequest();
    invalidateResult();
    state.file = file;
    state.score = null;
    state.settings.right = "";
    state.settings.left = "";
    state.recognitionError = "";
    state.generationError = "";
  }
  const status = valid ? "文件已选择" : state.file
    ? "请选择 PNG 或 JPG。上次选择仍有效。" : "请选择 PNG 或 JPG 格式的图片。";
  elements["file-status"].textContent = status;
  announce(status);
  render();
});

elements.settings.addEventListener("submit", event => event.preventDefault());
elements.settings.addEventListener("change", ({ target }) => {
  const settings = {
    start: Number(elements["start-measure"].value),
    end: Number(elements["end-measure"].value),
    hand: elements.settings.elements.hand.value,
    version: elements.settings.elements.version.value,
    right: state.settings.right,
    left: state.settings.left,
  };
  if (target.id === "route-right") settings.right = target.value;
  if (target.id === "route-left") settings.left = target.value;
  if (sameSettings(settings)) return;
  const previousResult = state.result;
  state.settings = settings;
  cancelRequest();
  invalidateResult();
  state.generationError = "";
  render();
  const rangeMessage = elements["range-status"].textContent;
  announce(previousResult ? `${rangeMessage}，原预览已失效。` : rangeMessage);
});

elements.previous.addEventListener("click", event => {
  if (state.step === 0 || event.detail > 1) return;
  const interrupted = state.request?.kind;
  cancelRequest();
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
    void generate(true);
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
  void generate(true);
});
elements["edit-result"].addEventListener("click", () => {
  if (state.request || (!state.result && !state.generationError)) return;
  state.editSettings = { ...state.settings };
  render();
  elements["start-measure"].focus();
});
elements["cancel-edit"].addEventListener("click", () => {
  state.editSettings = null;
  render();
  elements["edit-result"].focus();
});

render();
