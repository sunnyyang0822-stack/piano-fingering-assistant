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
const recognitionScore = $("#recognition-score");
const resultScore = $("#result-score");
const recognitionPages = $("#recognition-pages");
const resultPages = $("#result-pages");
const measureReview = $("#measure-review");
const resultReview = $("#result-review");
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

function scores() {
  const [part, staff] = routeSelect.value.split(":");
  return { part: Number(part), staff };
}

function range() {
  const start = Number(startMeasure.value);
  const end = Number(endMeasure.value);
  const count = end - start + 1;
  const part = recognition?.parts[scores().part];
  const staff = scores().staff;
  const notes = part?.measures.slice(start - 1, end).flatMap((measure) =>
    measure.events.filter((note) => note.staff === staff)
  );
  return {
    start, end, count, notes,
    valid: start > 0 && count >= workRange.min && count <= workRange.max &&
      (!recognition || Boolean(notes?.some((note) => !["休止", "无定音"].includes(note.pitch)))),
  };
}

function syncControls() {
  const example = !imageFile;
  const waiting = busy || openingImage;
  sheetFile.disabled = busy;
  showSample.disabled = busy;
  recognizeButton.disabled = waiting || !imageFile || !tools.recognize;
  generateButton.disabled = waiting || !recognition || !tools.generate || !range().valid;
  pdfButton.disabled = waiting || !result || !tools.export;
  xmlButton.disabled = waiting || !result;
  routeSelect.disabled = waiting;
  startMeasure.disabled = endMeasure.disabled = waiting || (!recognition && !example);
  for (const button of resultButtons) {
    button.disabled = waiting || (!example && (!recognition || !tools.generate));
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

const noteTypes = {
  whole: "全音符", half: "二分", quarter: "四分", eighth: "八分",
  "16th": "十六分", "32nd": "三十二分",
};

function noteLabel(note) {
  const duration = noteTypes[note.type] || note.type || (note.duration ? "时值 " + note.duration : "");
  const tie = [
    note.tie.includes("stop") ? "延音续接" : "",
    note.tie.includes("start") ? "延音起点" : "",
  ].filter(Boolean);
  return [
    note.pitch, duration && duration + "附点".repeat(note.dots),
    ...tie, note.finger.length ? "指法 " + note.finger.join("、") : "", ...note.crossing,
  ].filter(Boolean).join(" · ");
}

function renderReview(target, part, staff, start, end, onlySelected = false) {
  const list = document.createElement("ol");
  list.className = "measure-review-list";
  part.measures.forEach((measure, index) => {
    const selected = index + 1 >= start && index + 1 <= end;
    if (onlySelected && !selected) return;
    const entry = document.createElement("li");
    entry.dataset.selected = String(selected);
    const label = document.createElement("strong");
    label.textContent = "第 " + (measure.number || index + 1) + " 小节";
    const notes = document.createElement("span");
    notes.textContent = measure.events.filter((note) => note.staff === staff).map(noteLabel).join(" ｜ ") || "此谱表无音符";
    entry.append(label, notes);
    list.append(entry);
  });
  target.replaceChildren(list);
  target.hidden = false;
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
  const { start, end, count, valid } = range();
  for (const select of [startMeasure, endMeasure]) {
    select.setAttribute("aria-invalid", String((recognition || !imageFile) && !valid));
  }
  if (!imageFile) {
    status("#range-status", valid ? "已选 " + count + " 小节" : "请选择连续的 4–8 小节");
    paintScore(recognitionScore, { selected: valid ? { start, end } : undefined });
  } else if (recognition) {
    status("#range-status", valid ? "已选 " + count + " 小节" : "请选择含音符的连续 4–8 小节", !valid);
    const { part, staff } = scores();
    renderReview(measureReview, recognition.parts[part], staff, start, end);
  } else {
    status("#range-status", "识谱完成后可选段");
  }
  syncControls();
}

function resetResult() {
  result = undefined;
  $("#result-preview").hidden = Boolean(imageFile);
  resultReview.hidden = resultPages.hidden = true;
  resultReview.replaceChildren();
  resultPages.replaceChildren();
  status("#pdf-status", !tools.export && connected ? "MuseScore 未就绪" : "请先生成指法");
  status("#xml-status", "请先生成指法");
  status("#generate-status", !tools.generate && connected ? "PianoPlayer 未就绪" : recognition ? "选段后可生成" : "请先识谱并选段");
}

function loadRoutes() {
  const options = recognition.parts.flatMap((part) =>
    Object.entries(part.staffs).map(([staff, voices]) =>
      [part.index + ":" + staff, part.name + " · 谱表 " + staff + " · 声部 " + voices.join("、")]
    )
  );
  selectOptions(routeSelect, options, options[0]?.[0]);
  loadMeasures();
}

function loadMeasures() {
  const part = recognition.parts[scores().part];
  const options = part.measures.map((measure, index) => [index + 1, measure.number || index + 1]);
  selectOptions(startMeasure, options, 1);
  selectOptions(endMeasure, options, Math.min(options.length, 4));
}

function updateSource() {
  recognition = undefined;
  recognitionScore.hidden = Boolean(imageFile);
  recognitionPages.hidden = measureReview.hidden = true;
  recognitionPages.replaceChildren();
  measureReview.replaceChildren();
  $("#route-label").hidden = true;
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
    $("#recognition-caption").textContent = "识谱预览 · 来自上传截图";
    $("#route-label").hidden = false;
    loadRoutes();
    resetResult();
    updateRange();
    const rendered = await preview(recognition.musicxml, recognitionPages);
    status("#ocr-status", rendered ? "已识谱，请核对音高、节奏和小节" : "已识谱，可在下方逐小节核对");
  });
});

function generateSelectedMode() {
  resetResult();
  const label = mode === "beginner" ? "初学者指法" : "原版指法";
  useTool("#generate-status", "正在生成" + label + "…", async () => {
    const { part, staff } = scores();
    const { start, end } = range();
    result = await (await post("generate", JSON.stringify({
      musicxml: recognition.musicxml, part, staff, start, end, mode,
    }), "application/json")).json();
    const output = result.parts[part];
    const first = output.measures[start - 1].number || start;
    const last = output.measures[end - 1].number || end;
    $("#result-preview").hidden = false;
    $("#result-caption").textContent = label + " · 第 " + first + "–" + last + " 小节";
    resultScore.hidden = true;
    legendMark.hidden = true;
    $("#result-note").textContent = "音符上方的 1–5 分别表示拇指到小指。下载保留完整乐谱。";
    renderReview(resultReview, output, staff, start, end, true);
    await preview(result.musicxml, resultPages);
    status("#generate-status", "已生成" + label);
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
  return (mode === "beginner" ? "piano-fingering-beginner." : "piano-fingering.") + extension;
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

routeSelect.addEventListener("change", () => {
  loadMeasures();
  resetResult();
  updateRange();
});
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
