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

const sheetFile = document.querySelector("#sheet-file");
const showSample = document.querySelector("#show-sample");
const sourceSample = document.querySelector("#source-sample");
const sourceCaption = document.querySelector("#source-caption");
const userPreview = document.createElement("img");
userPreview.id = "user-preview";
userPreview.alt = "你选择的乐谱截图";
userPreview.hidden = true;
sourceSample.after(userPreview);
const fileStatus = document.querySelector("#file-status");
let activeUrl;
let selection = 0;

sheetFile.addEventListener("change", async () => {
  const file = sheetFile.files[0];
  if (!file) return;
  const request = ++selection;
  const candidateUrl = URL.createObjectURL(file);
  const image = new Image();
  image.src = candidateUrl;
  fileStatus.dataset.error = "false";
  fileStatus.textContent = "正在打开图片…";
  try {
    await image.decode();
    if (request !== selection) {
      URL.revokeObjectURL(candidateUrl);
      return;
    }
    if (activeUrl) URL.revokeObjectURL(activeUrl);
    activeUrl = candidateUrl;
    userPreview.src = activeUrl;
    sourceCaption.textContent = "你的图片 · 本地预览";
    fileStatus.textContent = file.name;
    sourceSample.hidden = true;
    userPreview.hidden = false;
    showSample.hidden = false;
  } catch {
    URL.revokeObjectURL(candidateUrl);
    if (request !== selection) return;
    sheetFile.value = "";
    fileStatus.dataset.error = "true";
    fileStatus.textContent = "无法打开这张图片，请换一张 PNG 或 JPG。";
  }
});

showSample.addEventListener("click", () => {
  selection++;
  if (activeUrl) URL.revokeObjectURL(activeUrl);
  activeUrl = undefined;
  userPreview.removeAttribute("src");
  userPreview.hidden = true;
  sourceSample.hidden = false;
  showSample.hidden = true;
  sheetFile.value = "";
  sheetFile.focus();
  sourceCaption.textContent = "示例 · 原图";
  fileStatus.dataset.error = "false";
  fileStatus.textContent = "图片仅在本机预览";
});

const startMeasure = document.querySelector("#start-measure");
const endMeasure = document.querySelector("#end-measure");
const rangeStatus = document.querySelector("#range-status");
const recognitionScore = document.querySelector("#recognition-score");

function updateRange() {
  const start = Number(startMeasure.value);
  const end = Number(endMeasure.value);
  const count = end - start + 1;
  const valid = count >= workRange.min && count <= workRange.max;
  for (const select of [startMeasure, endMeasure]) {
    select.setAttribute("aria-invalid", String(!valid));
  }
  rangeStatus.textContent = valid ? `已选 ${count} 小节` : `请选择 ${workRange.min}–${workRange.max} 小节`;
  recognitionScore.setAttribute("aria-label", valid ? `六小节识谱示例，已选第 ${start} 至 ${end} 小节` : "六小节识谱示例，当前选段长度不符合要求");
  paintScore(recognitionScore, { selected: valid ? { start, end } : undefined });
}

const resultButtons = [...document.querySelectorAll("[data-version]")];
const resultScore = document.querySelector("#result-score");
const resultCaption = document.querySelector("#result-caption");
const resultNote = document.querySelector("#result-note");
const legendMark = document.querySelector(".legend-mark");

function showResult(version) {
  const beginner = version === "beginner";
  for (const button of resultButtons) {
    button.setAttribute("aria-pressed", String(button.dataset.version === version));
  }
  resultCaption.textContent = `示例 · ${beginner ? "初学者指法" : "原版指法"} · 第 2–5 小节`;
  resultScore.setAttribute("aria-label", beginner ? "指法数字写在音符上方，第 5 小节末音上方的红圈标出拇指穿指" : "原版指法数字写在音符上方");
  resultNote.textContent = beginner ? "红圈标记关键穿指，拇指从 3 指下方通过。" : "音符上方的 1–5 分别表示拇指到小指。";
  legendMark.hidden = !beginner;
  paintScore(resultScore, { first: 2, last: 5, version });
}

for (const select of [startMeasure, endMeasure]) select.addEventListener("change", updateRange);
for (const button of resultButtons) button.addEventListener("click", () => showResult(button.dataset.version));
paintScore(document.querySelector("#source-score"), { labels: false });
updateRange();
showResult("beginner");
