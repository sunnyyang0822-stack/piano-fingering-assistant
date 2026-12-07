const measures = [
  [{ pitch: 4, beats: 4 }],
  [{ pitch: 5, original: 2, beginner: 1 }, { pitch: 5, original: 2, beginner: 1 }, {}, { pitch: 6, original: 3, beginner: 2 }],
  [{ pitch: 7, original: 4, beginner: 3 }, { pitch: 9, original: 5, beginner: 5 }, { pitch: 8, beats: 2, original: 4, beginner: 4, tie: "start" }],
  [{ pitch: 8, tie: "stop" }, { pitch: 7, original: 3, beginner: 3 }, {}, { pitch: 6, original: 2, beginner: 2 }],
  [{ pitch: 5, original: 1, beginner: 1 }, { pitch: 6, original: 2, beginner: 2 }, { pitch: 7, original: 3, beginner: 3 }, { pitch: 9, original: 5, beginner: 1, crossing: true }],
  [{ pitch: 10, beats: 4 }],
];
const ink = "#312923";
const accent = "#8b332e";
const workRange = { min: 4, max: 8 };

function paintScore(canvas, { first = 1, last = 6, selected, version, labels = true } = {}) {
  const { width, height } = canvas;
  const context = canvas.getContext("2d");
  const startX = 58;
  const endX = width - 16;
  const barWidth = (endX - startX) / (last - first + 1);
  const staffTop = version ? 47 : 31;
  const staffBottom = staffTop + 24;
  const stroke = (x1, y1, x2, y2) => {
    context.beginPath();
    context.moveTo(x1, y1);
    context.lineTo(x2, y2);
    context.stroke();
  };
  context.clearRect(0, 0, width, height);
  context.textAlign = "center";
  context.textBaseline = "alphabetic";
  if (selected) {
    context.fillStyle = "#ecd9cd";
    context.fillRect(startX + (selected.start - first) * barWidth, 13, (selected.end - selected.start + 1) * barWidth, height - 23);
  }

  context.strokeStyle = "#8c7d70";
  context.lineWidth = 0.8;
  for (let line = 0; line < 5; line++) {
    stroke(15, staffTop + line * 6, endX, staffTop + line * 6);
  }
  context.fillStyle = ink;
  context.font = '42px "Segoe UI Symbol", serif';
  context.fillText("𝄞", 25, staffBottom + 7);
  context.font = "bold 14px Georgia, serif";
  context.fillText("4", 44, staffTop + 10);
  context.fillText("4", 44, staffBottom - 1);

  let tieStart;
  for (let measure = first; measure <= last; measure++) {
    const x0 = startX + (measure - first) * barWidth;
    context.strokeStyle = ink;
    context.lineWidth = 1;
    stroke(x0 + barWidth, staffTop, x0 + barWidth, staffBottom);
    if (labels) {
      context.font = '12px "Microsoft YaHei", sans-serif';
      context.fillStyle = "#695c53";
      context.fillText(measure, x0 + 9, 23);
    }
    let beat = 0;
    for (const note of measures[measure - 1]) {
      const x = x0 + barWidth * (0.17 + beat * 0.214);
      const beats = note.beats ?? 1;
      beat += beats;
      context.fillStyle = ink;
      context.strokeStyle = ink;
      context.lineWidth = 1.2;
      if (note.pitch === undefined) {
        context.beginPath();
        context.moveTo(x - 1, staffTop + 3);
        context.lineTo(x + 3, staffTop + 10);
        context.lineTo(x - 2, staffTop + 15);
        context.quadraticCurveTo(x - 5, staffTop + 20, x + 2, staffTop + 22);
        context.quadraticCurveTo(x, staffTop + 24, x + 2, staffTop + 27);
        context.lineWidth = 1.8;
        context.stroke();
        continue;
      }
      const y = staffBottom - note.pitch * 3;
      for (let level = 10; level <= note.pitch; level += 2) {
        stroke(x - 7, staffBottom - level * 3, x + 7, staffBottom - level * 3);
      }
      context.beginPath();
      context.ellipse(x, y, beats === 4 ? 5.5 : 4.6, 3.05, -0.3, 0, 2 * Math.PI);
      if (beats === 1) context.fill();
      else context.stroke();
      if (beats < 4) stroke(x - 4, y + 1, x - 4, y + 20);

      if (note.tie === "start") tieStart = { x, y };
      if (note.tie === "stop" && tieStart) {
        context.beginPath();
        context.moveTo(tieStart.x + 4, tieStart.y - 4);
        context.quadraticCurveTo((tieStart.x + x) / 2, y - 14, x - 4, y - 4);
        context.stroke();
      }

      if (version && note[version]) {
        const marker = version === "beginner" && note.crossing;
        const fingerY = Math.min(y - 7, 40);
        context.fillStyle = marker ? accent : "#48372e";
        context.font = 'bold 13px "Microsoft YaHei", sans-serif';
        context.fillText(note[version], x, fingerY);
        if (marker) {
          context.strokeStyle = accent;
          context.beginPath();
          context.arc(x, fingerY - 4.5, 8, 0, 2 * Math.PI);
          context.stroke();
        }
      }
    }
  }
  stroke(endX + 2, staffTop, endX + 2, staffBottom);
}


const $ = (selector) => document.querySelector(selector);
const sheetFile = $("#sheet-file");
const sourceSample = $("#source-sample");
const showSample = $("#show-sample");
const userPreview = document.createElement("img");
userPreview.id = "user-preview";
userPreview.alt = "上传的乐谱截图";
userPreview.hidden = true;
sourceSample.after(userPreview);

const startMeasure = $("#start-measure");
const endMeasure = $("#end-measure");
const routeSelect = $("#route");
const leftRouteSelect = $("#left-route");
const handSelect = $("#hand");
const handRoutes = { right: routeSelect, left: leftRouteSelect };
const handLabels = { right: "右手", left: "左手", both: "双手" };
const recognitionScore = $("#recognition-score");
const resultScore = $("#result-score");
const recognitionPages = $("#recognition-pages");
const resultPages = $("#result-pages");
const crossingHints = $("#crossing-hints");
const versions = $("#fingering-heading").closest(".step").querySelector(".result-options");
const resultButtons = [...document.querySelectorAll("[data-version]")];
const legendMark = $(".legend-mark");
const recognizeButton = $("#recognize");
const generateButton = $("#generate");
const pdfButton = $("#download-pdf");
const xmlButton = $("#download-xml");

let tools = {};
let connected = false;
let imageFile;
let imageUrl;
let recognition;
let result;
let mode = "original";
let busy = false;
let openingImage = false;
let imageSelection = 0;

function status(id, message, error = false) {
  const target = $(id);
  target.dataset.error = String(error);
  target.textContent = message;
}

function selectOptions(select, options, selected) {
  select.replaceChildren(...options.map(([value, label]) => new Option(label, value)));
  select.value = String(selected);
}

function selectedHands() {
  return handSelect.value === "both" ? ["right", "left"] : [handSelect.value];
}

function readyFor(hands, version) {
  return hands.every((hand) => tools.fingeringModes?.[hand]?.includes(version));
}

function selectedRoute(hand) {
  const value = handRoutes[hand].value;
  if (!recognition || !value) return undefined;
  const [part, route] = value.split(":").map(Number);
  return { part, ...recognition.parts[part].routes[route] };
}

function range() {
  const start = Number(startMeasure.value);
  const end = Number(endMeasure.value);
  const count = end - start + 1;
  let problem = start < 1 || count < workRange.min || count > workRange.max ? "请选择连续的 4–8 小节" : "";
  const hands = selectedHands();
  const routes = hands.map(selectedRoute);
  if (recognition) {
    const missing = hands.find((hand, index) => !routes[index]);
    if (missing) problem = "请选择" + handLabels[missing] + "谱表与声部";
    if (!problem) {
      const [first, second] = routes;
      if (second && first.part === second.part && first.staff === second.staff && first.voice === second.voice) {
        problem = "请为两手选择不同的谱表或声部";
      }
      const measures = (route) => recognition.parts[route.part].measures.slice(start - 1, end);
      if (!problem && second && measures(first).map((item) => item.number).join() !== measures(second).map((item) => item.number).join()) {
        problem = "请选择小节编号一致的左右手声部";
      }
      for (const route of routes) {
        const activity = route.activity.slice(start - 1, end);
        if (activity.length !== count || !activity.some((value) => value & 1) || activity.some((value) => value & 6)) {
          problem = handLabels[route.hand] + "选段须有起音，且为同一手的单声部";
          break;
        }
      }
    }
  }
  return { start, end, count, routes, problem, valid: !problem };
}

function syncControls() {
  const example = !imageFile;
  const waiting = busy || openingImage;
  sheetFile.disabled = busy;
  showSample.disabled = busy;
  recognizeButton.disabled = waiting || !imageFile || !tools.recognize;
  generateButton.disabled = waiting || !recognition || !readyFor(selectedHands(), mode) || !range().valid;
  pdfButton.disabled = waiting || !result || !tools.export;
  xmlButton.disabled = waiting || !result;
  handSelect.disabled = waiting || !recognition;
  for (const [hand, input] of Object.entries(handRoutes)) input.disabled = waiting || !selectedHands().includes(hand);
  for (const option of handSelect.options) {
    const hands = option.value === "both" ? ["right", "left"] : [option.value];
    option.disabled = !readyFor(hands, mode);
  }
  startMeasure.disabled = endMeasure.disabled = waiting || (!recognition && !example);
  for (const button of resultButtons) {
    button.disabled = waiting || (!example && (!recognition || !readyFor(selectedHands(), button.dataset.version)));
  }
}

async function useTool(statusId, progress, operation) {
  busy = true;
  syncControls();
  status(statusId, progress);
  try {
    await operation();
  } catch (error) {
    status(statusId, error.message, true);
  } finally {
    busy = false;
    syncControls();
  }
}

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch("/api/" + path, options);
  } catch {
    throw new Error("无法连接本机服务，请从桌面快捷方式重新启动。");
  }
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    throw new Error(problem.error || "本机服务处理失败，请重试。");
  }
  return response;
}

function post(path, body, type) {
  return request(path, { method: "POST", body, headers: { "Content-Type": type } });
}

function xmlBytes(value) {
  return Uint8Array.from(atob(value), (character) => character.charCodeAt(0));
}

async function preview(value, target) {
  target.replaceChildren();
  target.hidden = true;
  if (!tools.export) return false;
  try {
    const response = await post("preview", xmlBytes(value), "application/vnd.recordare.musicxml+xml");
    const { pages } = await response.json();
    const images = pages.map((png, index) => {
      const image = new Image();
      image.src = "data:image/png;base64," + png;
      image.alt = "第 " + (index + 1) + " 页谱面";
      return image;
    });
    target.replaceChildren(...images);
    target.hidden = false;
    return true;
  } catch {
    return false;
  }
}

function updateRange() {
  const { start, end, count, valid, problem } = range();
  for (const select of [startMeasure, endMeasure]) {
    select.setAttribute("aria-invalid", String((recognition || !imageFile) && !valid));
  }
  if (!imageFile) {
    status("#range-status", valid ? "已选 " + count + " 小节" : "请选择连续的 4–8 小节");
    paintScore(recognitionScore, { selected: valid ? { start, end } : undefined });
  } else if (recognition) {
    status("#range-status", valid ? "已选 " + count + " 小节" : problem, !valid);
  } else {
    status("#range-status", "识谱完成后可选段");
  }
  syncControls();
}

function resetResult() {
  result = undefined;
  $("#result-preview").hidden = Boolean(imageFile);
  crossingHints.hidden = resultPages.hidden = true;
  crossingHints.replaceChildren();
  resultPages.replaceChildren();
  status("#pdf-status", !tools.export && connected ? "MuseScore 未就绪" : "请先生成指法");
  status("#xml-status", "请先生成指法");
  status("#generate-status", !tools.generate && connected ? "PianoPlayer 未就绪" : recognition ? "选段后可生成" : "请先识谱并选段");
}

function loadRoutes() {
  for (const [hand, input] of Object.entries(handRoutes)) {
    const options = recognition.parts.flatMap((part) =>
      part.routes.flatMap((route, index) => {
        if (route.hand !== hand) return [];
        const clef = { G: "高音", F: "低音", C: "中音" }[part.clefs[route.staff]];
        const name = (clef || "") + "谱表 " + route.staff;
        return [[part.index + ":" + index, part.name + " · " + name + " · 声部 " + route.voice]];
      })
    );
    const current = options.some(([value]) => value === input.value) ? input.value : "";
    selectOptions(input, options.length === 1 ? options : [["", "请选择"], ...options],
                  options.length === 1 ? options[0][0] : current);
    input.closest("label").hidden = !selectedHands().includes(hand);
  }
  loadMeasures();
}

function loadMeasures() {
  const partIndex = selectedHands().map(selectedRoute).find(Boolean)?.part ?? 0;
  const part = recognition.parts[partIndex];
  const options = part.measures.map((measure, index) => [index + 1, measure.number || index + 1]);
  const previousStart = Number(startMeasure.value);
  const previousEnd = Number(endMeasure.value);
  selectOptions(startMeasure, options, previousStart > 0 && previousStart <= options.length ? previousStart : 1);
  selectOptions(endMeasure, options, previousEnd > 0 && previousEnd <= options.length ? previousEnd : Math.min(options.length, 4));
}

function updateSource() {
  recognition = undefined;
  recognitionScore.hidden = Boolean(imageFile);
  recognitionPages.hidden = true;
  recognitionPages.replaceChildren();
  $("#route-label").hidden = true;
  $("#left-route-label").hidden = true;
  $("#hand-label").hidden = true;
  handSelect.value = "right";
  for (const input of Object.values(handRoutes)) input.replaceChildren();
  $("#example-note").hidden = Boolean(imageFile);
  versions.setAttribute("aria-label", imageFile ? "选择指法算法" : "切换指法示例");
  if (imageFile) selectMode(mode);
  $("#range-legend").textContent = imageFile ? "选择练习段" : "示例选段";
  $("#recognition-caption").textContent = imageFile ? "识谱预览" : "示例 · 识谱预览";
  status("#ocr-status", connected ? (tools.recognize ? (imageFile ? "图片就绪" : "请先选择截图") : "Audiveris 未就绪") : "请从桌面快捷方式启动");
  if (imageFile) {
    selectOptions(startMeasure, [], "");
    selectOptions(endMeasure, [], "");
  } else {
    selectOptions(startMeasure, [[1, "1"], [2, "2"], [3, "3"]], 2);
    selectOptions(endMeasure, [[4, "4"], [5, "5"], [6, "6"]], 5);
  }
  resetResult();
  if (!imageFile) showResult("original");
  updateRange();
}

sheetFile.addEventListener("change", async () => {
  const file = sheetFile.files[0];
  if (!file) return;
  const selection = ++imageSelection;
  const candidate = URL.createObjectURL(file);
  openingImage = true;
  syncControls();
  status("#file-status", "正在打开图片…");
  const image = new Image();
  image.src = candidate;
  try {
    if (!["image/png", "image/jpeg"].includes(file.type) || file.size > 12 * 1024 * 1024) throw new Error();
    await image.decode();
    if (selection !== imageSelection) {
      URL.revokeObjectURL(candidate);
      return;
    }
    if (imageUrl) URL.revokeObjectURL(imageUrl);
    imageUrl = candidate;
    imageFile = file;
    userPreview.src = candidate;
    userPreview.hidden = false;
    sourceSample.hidden = true;
    showSample.hidden = false;
    $("#source-caption").textContent = "上传的截图";
    status("#file-status", file.name);
    updateSource();
  } catch {
    URL.revokeObjectURL(candidate);
    if (selection !== imageSelection) return;
    sheetFile.value = "";
    const recovery = imageFile ? "当前仍显示 " + imageFile.name + "。" : "";
    status("#file-status", "无法打开图片，请选择 12 MB 以内的 PNG 或 JPG。" + recovery, true);
  } finally {
    if (selection === imageSelection) {
      openingImage = false;
      syncControls();
    }
  }
});

showSample.addEventListener("click", () => {
  imageSelection++;
  openingImage = false;
  if (imageUrl) URL.revokeObjectURL(imageUrl);
  imageFile = imageUrl = undefined;
  userPreview.removeAttribute("src");
  userPreview.hidden = showSample.hidden = true;
  sourceSample.hidden = false;
  sheetFile.value = "";
  sheetFile.focus();
  $("#source-caption").textContent = "示例 · 原图";
  status("#file-status", "PNG 或 JPG，最大 12 MB");
  updateSource();
});

recognizeButton.addEventListener("click", () => {
  updateSource();
  useTool("#ocr-status", "正在识谱，请稍候…", async () => {
    recognition = await (await post("recognize", imageFile, imageFile.type)).json();
    if (!recognition.musicxml || !recognition.parts?.length) {
      updateSource();
      throw new Error("乐谱识别不完整，请上传清晰的完整单页谱图。");
    }
    $("#recognition-caption").textContent = "识谱预览 · 自动识别，未经逐音核对";
    $("#hand-label").hidden = false;
    loadRoutes();
    resetResult();
    updateRange();
    const rendered = await preview(recognition.musicxml, recognitionPages);
    status("#ocr-status", rendered ? "已识谱" : "已识谱，暂无法显示预览", !rendered);
  });
});

function generateSelectedMode() {
  resetResult();
  const selection = handSelect.value;
  const label = mode === "beginner" ? "初学者指法" : "原版指法";
  useTool("#generate-status", "正在生成" + handLabels[selection] + label + "…", async () => {
    const { start, end, routes } = range();
    const selected = Object.fromEntries(routes.map(({ hand, part, staff, voice }) => [hand, { part, staff, voice }]));
    const generated = await (await post("generate", JSON.stringify({
      musicxml: recognition.musicxml, hand: selection, routes: selected, start, end, mode,
    }), "application/json")).json();
    if (generated.verified !== true) throw new Error("指法核对未完成，请重试。");
    result = generated;
    const output = recognition.parts[routes[0].part];
    const first = output.measures[start - 1].number || start;
    const last = output.measures[end - 1].number || end;
    $("#result-preview").hidden = false;
    $("#result-caption").textContent = handLabels[selection] + " " + label + " · 第 " + first + "–" + last + " 小节";
    resultScore.hidden = true;
    legendMark.hidden = true;
    $("#result-note").textContent = "音符旁的 1–5 分别表示拇指到小指。下载保留完整乐谱。";
    crossingHints.replaceChildren(...result.crossingHints.map((hint) => {
      const entry = document.createElement("li");
      entry.textContent = hint;
      return entry;
    }));
    crossingHints.hidden = !result.crossingHints.length;
    const rendered = await preview(result.musicxml, resultPages);
    if (!rendered) $("#result-note").textContent = "暂无法显示带指法的乐谱预览。";
    status("#generate-status", "指法写回核对成功");
    status("#xml-status", "可下载");
    status("#pdf-status", tools.export ? "可下载" : "MuseScore 未就绪");
  });
}

generateButton.addEventListener("click", generateSelectedMode);

function download(data, filename, type) {
  const blob = new Blob([data], { type });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

xmlButton.addEventListener("click", () => {
  download(xmlBytes(result.musicxml), downloadName("musicxml"), "application/vnd.recordare.musicxml+xml");
  status("#xml-status", "已发起 MusicXML 下载");
});

pdfButton.addEventListener("click", () => {
  useTool("#pdf-status", "正在用 MuseScore 导出 PDF…", async () => {
    const response = await post("pdf", xmlBytes(result.musicxml), "application/vnd.recordare.musicxml+xml");
    download(await response.blob(), downloadName("pdf"), "application/pdf");
    status("#pdf-status", "已发起 PDF 下载");
  });
});

function downloadName(extension) {
  const hand = handSelect.value === "right" ? "" : "-" + handSelect.value;
  const version = mode === "beginner" ? "-beginner" : "";
  return "piano-fingering" + hand + version + "." + extension;
}

function selectMode(version) {
  for (const button of resultButtons) {
    button.setAttribute("aria-pressed", String(button.dataset.version === version));
  }
}

function showResult(version) {
  const beginner = version === "beginner";
  selectMode(version);
  resultScore.hidden = false;
  $("#result-caption").textContent = "示例 · " + (beginner ? "初学者指法" : "原版指法") + " · 第 2–5 小节";
  resultScore.setAttribute("aria-label", beginner ? "示例指法，红圈标记拇指穿指" : "原版指法示例");
  $("#result-note").textContent = beginner ? "红圈标记关键穿指，拇指从 3 指下方通过。" : "音符上方的 1–5 分别表示拇指到小指。";
  legendMark.hidden = !beginner;
  paintScore(resultScore, { first: 2, last: 5, version });
}

handSelect.addEventListener("change", () => {
  loadRoutes();
  resetResult();
  updateRange();
});
for (const input of Object.values(handRoutes)) {
  input.addEventListener("change", () => {
    loadMeasures();
    resetResult();
    updateRange();
  });
}
for (const select of [startMeasure, endMeasure]) {
  select.addEventListener("change", () => {
    resetResult();
    updateRange();
  });
}
for (const button of resultButtons) {
  button.addEventListener("click", () => {
    const version = button.dataset.version;
    if (!imageFile) {
      showResult(version);
    } else if (version !== mode) {
      mode = version;
      selectMode(mode);
      if (result) generateSelectedMode();
    }
  });
}
paintScore($("#source-score"), { labels: false });
updateSource();

if (location.protocol === "http:") {
  request("status").then((response) => response.json()).then((available) => {
    connected = true;
    tools = available;
    updateSource();
  }).catch((error) => status("#ocr-status", error.message, true));
}
