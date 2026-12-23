"""Local Audiveris, PianoPlayer and MuseScore Studio integration."""

import argparse
import base64
import binascii
from collections import OrderedDict
from importlib.util import find_spec
from hashlib import sha256
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Lock
from uuid import uuid4
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

import score_library
from omr.recognize import recognize as recognize_score
from fingering.hand_profiles import validate_hand_size
from fingering.hand_routing import note_hands
from fingering.verification import is_attack, note_positions, verify_manifest, verify_writeback, written_marks
from fingering_routes import MODES, SELECTIONS, candidate_routes, resolve_route, route_choices
from score_engraving import EngravingError, engrave


ROOT = Path(__file__).resolve().parent
MAX_BODY = 12 * 1024 * 1024
MAX_XML = 4 * 1024 * 1024
WORKFLOW_VERSION = 4
RESULT_CACHE_SIZE = 8
TOOL_SLOTS = BoundedSemaphore(1)
ENGINE_HANDS = {"right": MODES, "left": MODES}
RECOGNITION_BLOCKS = {
    "HAND_TEXT_UNCERTAIN": "无法确认手别标记，请换一张清晰的谱图。",
    "HAND_TEXT_CONFLICT": "手别标记冲突，请换一张清晰的谱图。",
    "STAFF_COVERAGE_MISMATCH": "乐谱识别不完整，请上传清晰的完整单页谱图。",
    "IMAGE_CHECK_UNAVAILABLE": "乐谱完整性检查未就绪，请检查本机识谱配置。",
    "HAND_TEXT_UNAVAILABLE": "手别识别未就绪，请检查本机识谱配置。",
}
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/prototype/app.js": ("prototype/app.js", "text/javascript; charset=utf-8"),
    "/prototype/styles.css": ("prototype/styles.css", "text/css; charset=utf-8"),
}


class WorkflowError(Exception):
    pass


class RecognitionBlocked(WorkflowError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def tool(variable, names, installs=()):
    configured = os.environ.get(variable)
    if configured:
        return shutil.which(configured) or (configured if Path(configured).is_file() else None)
    return next((path for name in names if (path := shutil.which(name))), None) or next(
        (str(path) for path in installs if path.is_file()), None
    )


def tools():
    program_files = Path(os.environ.get("ProgramFiles", "C:/Program Files"))
    return {
        "recognize": tool("AUDIVERIS_EXE", ("Audiveris.exe", "audiveris"), [
            program_files / "Audiveris/Audiveris.exe"
        ]),
        "generate": sys.executable if find_spec("pianoplayer") else None,
        "export": tool("MUSESCORE_EXE", ("MuseScore4.exe", "mscore4", "musescore4"), [
            program_files / "MuseScore 4/bin/MuseScore4.exe",
            program_files / "MuseScore Studio 4/bin/MuseScore4.exe",
            program_files / "MuseScore Studio/bin/MuseScore4.exe",
        ]),
    }


def run(executable, arguments, message, timeout=90):
    if not executable:
        raise WorkflowError("此功能所需的本机程序尚未配置。")
    try:
        result = subprocess.run(
            [executable, *map(str, arguments)], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            cwd=ROOT,
        )
    except subprocess.TimeoutExpired as error:
        raise WorkflowError("处理超时。请检查谱面或缩短选段后重试。") from error
    except OSError as error:
        raise WorkflowError("无法启动本机程序，请检查安装和配置。") from error
    if result.returncode:
        print(result.stdout[-4000:].decode("utf-8", errors="replace"), flush=True)
        raise WorkflowError(message)


def score_tree(data):
    if len(data) > MAX_XML:
        raise WorkflowError("MusicXML 文件超过 4 MB。")
    try:
        score = ET.fromstring(data)
    except ET.ParseError as error:
        raise WorkflowError("程序没有返回可读取的 MusicXML。") from error
    if score.tag != "score-partwise" or not score.findall("part/measure/note"):
        raise WorkflowError("未找到可用的分谱式 MusicXML 音符。")
    return score


def score_parts(score, *, explicit_routes=False):
    names = {part.get("id"): part.findtext("part-name") for part in score.findall("part-list/score-part")}
    parts = []
    for index, part in enumerate(score.findall("part")):
        staffs = {}
        measures = part.findall("measure")
        hands = note_hands(part)
        event_rows = []
        for measure in measures:
            attacks = set()
            other_hands = set()
            for note in measure.findall("note"):
                staff, voice = note.findtext("staff", "1"), note.findtext("voice", "1")
                if is_attack(note):
                    if hands[note] == "右":
                        staffs.setdefault(staff, set()).add(voice)
                        attacks.add(staff)
                    else:
                        other_hands.add(staff)
            event_rows.append({"number": measure.get("number", ""), "attack_staffs": sorted(attacks),
                               "other_staffs": sorted(other_hands)})
        parts.append({
            "index": index, "name": names.get(part.get("id")) or f"声部 {index + 1}",
            "measures": event_rows,
            "staffs": {key: sorted(value) for key, value in staffs.items()},
            "clefs": opening_clefs(part),
            "staffCount": staff_count(part),
            "routes": candidate_routes(part, measures, explicit_routes=True) if explicit_routes
                      else candidate_routes(part, measures),
        })
    return parts


def staff_count(part):
    markers = part.findall("measure/attributes/staves") + part.findall("measure/note/staff")
    return max([1, *(int(node.text) for node in markers)])


def opening_clefs(part):
    clefs = {}
    for clef in part.findall("measure/attributes/clef"):
        clefs.setdefault(clef.get("number", "1"), clef.findtext("sign"))
    return clefs


def encode(data):
    return base64.b64encode(data).decode("ascii")


def decode_score(payload):
    try:
        return base64.b64decode(payload["musicxml"], validate=True)
    except (KeyError, TypeError, binascii.Error) as error:
        raise WorkflowError("缺少可读取的 MusicXML，请重新识谱。") from error


def recognize(executable, image, work):
    if not executable:
        raise WorkflowError("Audiveris 5.11.0 尚未配置。")
    if image.startswith(b"\x89PNG\r\n\x1a\n"):
        suffix = ".png"
    elif image.startswith(b"\xff\xd8\xff"):
        suffix = ".jpg"
    else:
        raise WorkflowError("请选择 PNG 或 JPG 格式的单页乐谱截图。")
    source = work / ("score" + suffix)
    source.write_bytes(image)
    result = recognize_score(source, work / "omr", executable, timeout=120)
    if result["ok"]:
        hand_text = result.get("hand_text", {})
        reason = hand_text.get("reason")
        if reason in {"ocr_model_missing", "ocr_dependency_missing", "ocr_engine_unavailable"}:
            print(f"Audiveris hand text unavailable: {reason}", flush=True)
            raise RecognitionBlocked("HAND_TEXT_UNAVAILABLE", RECOGNITION_BLOCKS["HAND_TEXT_UNAVAILABLE"])
        if hand_text.get("status") == "review_required" or reason == "native_abbreviation_requires_review":
            print(f"Audiveris hand text unresolved: {reason}", flush=True)
            raise RecognitionBlocked("HAND_TEXT_UNCERTAIN", RECOGNITION_BLOCKS["HAND_TEXT_UNCERTAIN"])
        path = Path(result["musicxml_path"])
        if path.stat().st_size > MAX_XML:
            raise WorkflowError("识谱结果超过 4 MB。")
        data = path.read_bytes()
        for part in score_tree(data).findall("part"):
            if "不明确" in note_hands(part).values():
                print("Audiveris: conflicting hand directions in MusicXML", flush=True)
                raise RecognitionBlocked("HAND_TEXT_CONFLICT", RECOGNITION_BLOCKS["HAND_TEXT_CONFLICT"])
        return data
    code = result["code"]
    print(f"Audiveris {code}: {result['message']}", flush=True)
    log_path = result.get("log_path")
    if log_path and code in {"RECOGNITION_FAILED", "STAFF_COVERAGE_MISMATCH", "OMR_GEOMETRY_UNAVAILABLE"}:
        try:
            with Path(log_path).open("rb") as log:
                log.seek(max(0, Path(log_path).stat().st_size - 3500))
                print(log.read().decode("utf-8", errors="replace"), flush=True)
        except OSError:
            pass
    messages = {
        "ENGINE_NOT_FOUND": "无法启动 Audiveris，请检查本机配置。",
        "ENGINE_VERSION_FAILED": "无法读取 Audiveris 版本，请检查本机配置。",
        "VERSION_MISMATCH": "请配置 Audiveris 5.11.0 控制台版。",
        "ENGINE_TIMEOUT": "识谱超时。请换一张清晰、正向的单页乐谱截图。",
        "MULTIPLE_EXPORTS": "请上传只含一首曲目的单页乐谱。",
    }
    if code == "HAND_TEXT_UNCERTAIN" and result.get("hand_text", {}).get("reason") == "hand_marker_conflict":
        code = "HAND_TEXT_CONFLICT"
    if code in RECOGNITION_BLOCKS:
        raise RecognitionBlocked(code, RECOGNITION_BLOCKS[code])
    raise WorkflowError(messages.get(code, "识谱失败。请使用清晰、正向、白底的单页截图。"))


def generation_options(mode, payload):
    """校验手型与策略，旧请求沿用命令行的默认参数。"""
    try:
        size = validate_hand_size(payload.get("handSize", "M"))
    except ValueError:
        raise WorkflowError("请选择有效的手型大小。") from None
    strategy = payload.get("strategy", "recommended")
    if strategy not in ("recommended", "fewer_shifts", "fewer_crossings"):
        raise WorkflowError("请选择有效的指法方案。")
    if mode == "original" and strategy != "recommended":
        raise WorkflowError("少换位和少穿指仅适用于初学者版。")
    if "handSize" not in payload and "strategy" not in payload:
        return []
    options = ["--hand-size", size]
    if mode == "beginner":
        options.extend(("--strategy", strategy))
    return options


def generation_request(score, payload):
    start, end = payload.get("start"), payload.get("end")
    mode = payload.get("mode", "original")
    selection = payload.get("hand", "right")
    if not isinstance(mode, str) or mode not in MODES or not isinstance(selection, str) or selection not in SELECTIONS:
        raise WorkflowError("请选择有效的手别和指法版本。")
    generation_options(mode, payload)
    if not all(type(value) is int for value in (start, end)) or start < 1 or not 4 <= end - start + 1 <= 8:
        raise WorkflowError("请选择连续的 4–8 小节。")
    hands = SELECTIONS[selection]
    if any(mode not in ENGINE_HANDS.get(hand, ()) for hand in hands):
        raise WorkflowError("所选手别的此版本暂未接入。")
    submitted = payload.get("routes")
    if submitted is None and selection == "right":
        submitted = {"right": payload}
    if not isinstance(submitted, dict) or set(submitted) != set(hands):
        raise WorkflowError("请选择对应的谱表和声部。")
    parts = score.findall("part")
    explicit = payload.get("workflowVersion") == WORKFLOW_VERSION
    try:
        routes = [resolve_route(parts, submitted[hand], hand, start, end, explicit_routes=explicit)
                  for hand in hands]
    except (ValueError, ArithmeticError) as error:
        raise WorkflowError(str(error)) from error
    if explicit:
        choices = route_choices(score_parts(score, explicit_routes=True), start, end)
        for route in routes:
            if route.lane not in choices[route.hand]:
                raise WorkflowError(f"请为{route.label}选择与谱面手别一致的旋律。")
    if len(routes) == 2:
        right, left = routes
        if right.lane == left.lane:
            raise WorkflowError("请为两手选择不同的声部。")
        if right.numbers != left.numbers:
            raise WorkflowError("请选择小节编号一致的左右手声部。")
    return start, end, mode, routes


def generate(executable, before, payload, work, prepared=None):
    start, end, mode, routes = prepared or generation_request(score_tree(before), payload)
    primary = routes[0]
    both = len(routes) == 2
    hand = "both" if both else primary.hand
    label = "双手" if both else primary.label
    source, output = work / "source.musicxml", work / "fingering.musicxml"
    report = work / "fingering-report.json"
    source.write_bytes(before)
    message = f"{label}指法生成失败，请重新选择片段。"
    args = ["-m", "fingering", source, "--start", primary.numbers[0], "--end", primary.numbers[-1],
            "--mode", mode, "--output", output, "--annotation-plan", report,
            "--respect-hand-markings", *generation_options(mode, payload)]
    if payload.get("workflowVersion") == WORKFLOW_VERSION:
        args.append("--explicit-route")
    if hand != "right":
        args.extend(("--hand", hand))
    for route in routes:
        prefix = route.hand + "-" if both else ""
        args.extend((f"--{prefix}part", route.part, f"--{prefix}staff", route.staff,
                     f"--{prefix}voice", route.voice))
    run(executable, args, message)
    try:
        result = output.read_bytes()
        manifest = json.loads(report.read_text(encoding="utf-8"))
        identity = {"start": primary.numbers[0], "end": primary.numbers[-1], "mode": mode}
        if (manifest.get("hand", "right") != hand
                or any(manifest.get(key) != value for key, value in identity.items())):
            raise ValueError("algorithm report route, hand or mode differs from the request")
        entries = manifest["hands"] if both else {hand: manifest}
        if set(entries) != {route.hand for route in routes}:
            raise ValueError("algorithm report hands differ from the request")
        for route in routes:
            entry = entries[route.hand]
            if (entry.get("part"), entry.get("staff"), entry.get("voice")) != (
                route.part, int(route.staff), route.voice,
            ):
                raise ValueError(f"{route.label} algorithm report lane differs from the request")
        original, written = score_tree(before), score_tree(result)
        if both:
            verify_manifest(original, written, manifest)
        else:
            verify_writeback(original, written, manifest["annotation_plan"], *primary.lane, start, end, mode)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError, WorkflowError) as error:
        print(f"{label}指法逐音核对失败: {error}", flush=True)
        if hand == "right":
            raise WorkflowError("指法核对未通过，请重试。") from None
        raise WorkflowError(f"{label}指法核对未通过，请重试。") from None
    return result


def crossing_hints(score, routes, start, end):
    labels = {route.lane: route.label for route in routes}
    hints = []
    for position, note in note_positions(score).items():
        if position[:3] not in labels or not start <= position[3] <= end or not is_attack(note):
            continue
        _, crossings = written_marks(note)
        for label in crossings:
            pitch = note.findtext("pitch/step") + note.findtext("pitch/octave")
            hints.append(f"{labels[position[:3]]} · 第 {position[4]} 小节 · {pitch} · {label}")
    return hints


def render(executable, data, work, preview=False):
    score_tree(data)
    source = work / "score.musicxml"
    engraving = work / "score.mscz"
    source.write_bytes(data)
    output = work / ("score.png" if preview else "score.pdf")
    message = "MuseScore 无法排版这份乐谱，请重试。"
    options = ["-T", "10", "-r", "110"] if preview else []
    # MusicXML import can carry page dimensions from the screenshot. Apply the
    # print style after import so those dimensions do not override A4.
    run(executable, ["-o", engraving, source], message)
    if not engraving.is_file():
        raise WorkflowError(message)
    run(executable, ["-S", ROOT / "print-a4.mss", *options, "-o", output, engraving], message)
    if preview:
        images = sorted(work.glob("score-*.png"), key=lambda path: int(path.stem.rsplit("-", 1)[1]))
        if output.is_file():
            images = [output]
        if not images:
            raise WorkflowError(message)
        return [encode(path.read_bytes()) for path in images]
    if not output.is_file():
        raise WorkflowError(message)
    pdf = output.read_bytes()
    if not pdf.startswith(b"%PDF-"):
        raise WorkflowError("MuseScore 没有返回有效的 PDF，请重试。")
    return pdf


def measure_labels(score):
    return [{"id": f"m{index}", "label": bar.get("number", str(index))}
            for index, bar in enumerate(score.find("part").findall("measure"), 1)]


def four_step_recognition(data):
    score = score_tree(data)
    parts = score_parts(score, explicit_routes=True)
    measures = measure_labels(score)
    # The page can change the range locally, including across a hand-mark change.
    choices = {
        f"{start}-{end}": route_choices(parts, start, end)
        for start in range(1, len(measures) + 1)
        for end in range(start + 3, min(start + 7, len(measures)) + 1)
    }
    return {"musicxml": encode(data), "parts": parts, "measures": measures,
            "staffCount": sum(part["staffCount"] for part in parts), "routeChoices": choices}


def four_step_result(server, source, output, prepared, work, payload=None):
    start, end, _, routes = prepared
    score = score_tree(source)
    before = note_positions(score)
    after = note_positions(score_tree(output))
    lanes = {route.lane for route in routes}
    ids = {f"m{position[3]}" for position, note in before.items()
           if position[:3] in lanes and start <= position[3] <= end
           and is_attack(note) and written_marks(note) != written_marks(after[position])}
    if not ids:
        raise WorkflowError("此选段没有新增指法，请调整选段或手别。")
    # 按选段中的实际起音和指法比较候选，排除排版、穿指标记及文件元数据。
    by_measure = {f"m{i}": [] for i in range(start, end + 1)}
    for position, note in before.items():
        measure = f"m{position[3]}"
        if position[:3] in lanes and measure in by_measure and is_attack(note):
            by_measure[measure].append(written_marks(after[position])[0])
    signatures = {key: sha256(json.dumps(values).encode()).hexdigest()
                  for key, values in by_measure.items()}
    result_id = uuid4().hex
    payload = payload or {}
    musicxml = work / "fingering.musicxml"
    if musicxml.read_bytes() != output:
        raise WorkflowError("排版源文件与已核验结果不一致。")
    try:
        count = sum(staff_count(part) for part in score.findall("part"))
        layout = engrave(musicxml, work, measure_labels(score), ids, count)
    except EngravingError as error:
        raise WorkflowError(str(error)) from error
    pdf = layout["pdfPath"].read_bytes()
    if not pdf.startswith(b"%PDF-"):
        raise WorkflowError("没有生成可下载的 PDF，请重试。")
    assets = {
        "piano-fingering.pdf": (pdf, "application/pdf", True),
        "piano-fingering.musicxml": (output, "application/vnd.recordare.musicxml+xml", True),
    }
    systems = []
    for index, system in enumerate(layout["systems"], 1):
        name = f"system-{index}.svg"
        assets[name] = (system["svgPath"].read_bytes(), "image/svg+xml", False)
        systems.append({key: system[key] for key in ("measureIds", "annotatedMeasureIds", "staffCount")})
    if not any(system["annotatedMeasureIds"] for system in systems) or any(not a[0] for a in assets.values()):
        raise WorkflowError("没有生成可预览的指法谱行。")
    metadata = {"start": start, "end": end, "measures": measure_labels(score)[start - 1:end],
                "hand": "both" if len(routes) == 2 else routes[0].hand,
                "mode": prepared[2], "handSize": payload.get("handSize", "M"),
                "strategy": payload.get("strategy", "recommended")}
    server.publish(result_id, assets, metadata, layout_links("library", result_id, systems))
    return {"measureSignatures": signatures, "resultId": result_id, "writebackVerified": True,
            **layout_links("results", result_id, systems)}


def layout_links(collection, key, systems):
    base = f"/api/{collection}/{key}/"
    return {"systems": [system | {"svgUrl": base + f"system-{i}.svg"}
                        for i, system in enumerate(systems, 1)],
            "downloads": {"pdfUrl": base + "piano-fingering.pdf",
                          "musicXmlUrl": base + "piano-fingering.musicxml"}}


def display_name(value):
    if not isinstance(value, str):
        raise ValueError
    name = value.strip()
    if not 1 <= len(name) <= 80 or not name.isprintable():
        raise ValueError
    return name


class PianoServer(ThreadingHTTPServer):
    def __init__(self, address, library_path=None):
        self.library = score_library.ScoreLibrary(library_path)
        super().__init__(address, Handler)
        self.results = OrderedDict()
        self.result_lock = Lock()

    def publish(self, result_id, assets, metadata, layout):
        with self.result_lock:
            self.results[result_id] = (metadata, layout, assets)
            if len(self.results) > RESULT_CACHE_SIZE:
                self.results.popitem(last=False)

    def asset(self, result_id, name):
        candidate = self.candidate(result_id)
        return candidate[2].get(name) if candidate else None

    def candidate(self, key):
        with self.result_lock:
            return self.results.get(key)


class Handler(BaseHTTPRequestHandler):
    def respond(self, content, mime, status=200, attachment=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if attachment:
            self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, item, status=200):
        self.respond(json.dumps(item, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", status)

    @property
    def host(self):
        return f"127.0.0.1:{self.server.server_port}"

    def library_request(self, path, *, write=False):
        library = self.server.library
        try:
            if write:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 8192:
                    raise ValueError
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    raise ValueError
                response = self.library_write(library, path, body)
            elif path == "/api/library":
                response = {"items": library.items()}
            else:
                match = re.fullmatch(r"/api/library/([0-9a-f]{32})(?:/([a-z0-9.-]+))?", path)
                if not match:
                    raise score_library.Missing
                key, filename = match.groups()
                if filename:
                    data, mime, attachment = library.asset(key, filename)
                    self.respond(data, mime, attachment=filename if attachment else None)
                    return
                response = library.get(key)
        except (ValueError, RecursionError):
            self.send_json({"code": "invalid_request", "error": "请检查曲谱名称或确认方案与下载文件是否一致。"}, 400)
        except score_library.Missing:
            self.send_json({"code": "not_found", "error": "曲谱或资源不存在，请刷新列表。"}, 404)
        except score_library.Expired:
            self.send_json({"code": "result_expired", "error": "方案已失效，请重新生成并确认。"}, 410)
        except (sqlite3.Error, OSError):
            self.send_json({"code": "library_unavailable", "error": "无法读写本机曲谱库，请检查磁盘空间和权限后重试。"}, 503)
        else:
            self.send_json(response)

    def library_write(self, library, path, body):
        if path == "/api/library/confirm":
            key = body.get("resultId")
            if (not isinstance(key, str) or not re.fullmatch("[0-9a-f]{32}", key)
                    or body.keys() - {"resultId", "downloads", "name"}
                    or body.get("downloads") != layout_links("results", key, [])["downloads"]):
                raise ValueError
            name = display_name(body.get("name", "未命名练习谱"))
            return library.confirm(key, name, self.server.candidate(key))
        match = re.fullmatch(r"/api/library/([0-9a-f]{32})/(rename|delete)", path)
        if not match:
            raise score_library.Missing
        key, action = match.groups()
        if action == "rename" and set(body) == {"name"}:
            return library.rename(key, display_name(body["name"]))
        if action == "delete" and not body:
            library.delete(key)
            return {"deleted": True}
        raise ValueError

    def do_GET(self):
        if self.headers.get("Host") != self.host:
            self.send_error(403)
            return
        path = urlsplit(self.path).path
        if path == "/api/status":
            available = tools()
            self.send_json({"app": "piano-fingering-assistant", "workflowVersion": WORKFLOW_VERSION,
                            "libraryVersion": 1, "autoHandRouting": True, "strategySupport": True,
                            **{key: bool(value) for key, value in available.items()},
                            "fingeringModes": ENGINE_HANDS if available["generate"] else {}})
        elif path == "/api/library" or path.startswith("/api/library/"):
            self.library_request(path)
        elif path.startswith("/api/results/"):
            parts = path.split("/")
            asset = self.server.asset(parts[3], parts[4]) if len(parts) == 5 else None
            if asset is None:
                self.send_error(404)
                return
            content, mime, attachment = asset
            self.respond(content, mime, attachment=parts[4] if attachment else None)
        elif path in STATIC:
            filename, mime = STATIC[path]
            self.respond((ROOT / filename).read_bytes(), mime)
        else:
            self.send_error(404)

    def do_POST(self):
        if self.headers.get("Host") != self.host or self.headers.get("Origin") != f"http://{self.host}":
            self.send_error(403)
            return
        if self.path.startswith("/api/library/"):
            self.library_request(self.path, write=True)
            return
        if self.path not in {"/api/recognize", "/api/generate", "/api/preview", "/api/pdf"}:
            self.send_error(404)
            return
        if not TOOL_SLOTS.acquire(blocking=False):
            self.send_json({"error": "本机正在处理另一项谱面任务，请稍后重试。"}, 409)
            return
        code = 200
        document = None
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY:
                raise WorkflowError("文件为空或超过 12 MB。")
            body = self.rfile.read(size)
            available = tools()
            with TemporaryDirectory(prefix="piano-score-") as scratch:
                work = Path(scratch)
                if self.path == "/api/recognize":
                    data = recognize(available["recognize"], body, work)
                    if self.headers.get("X-Piano-Workflow") == str(WORKFLOW_VERSION):
                        response = four_step_recognition(data)
                    else:
                        response = {"musicxml": encode(data), "parts": score_parts(score_tree(data))}
                elif self.path == "/api/generate":
                    payload = json.loads(body)
                    if not isinstance(payload, dict):
                        raise WorkflowError("无效的指法请求。")
                    source = decode_score(payload)
                    prepared = generation_request(score_tree(source), payload)
                    start, end, mode, routes = prepared
                    data = generate(available["generate"], source, payload, work, prepared)
                    if payload.get("workflowVersion") == WORKFLOW_VERSION:
                        response = four_step_result(self.server, source, data, prepared, work, payload)
                    else:
                        hints = crossing_hints(score_tree(data), routes, start, end) if mode == "beginner" else []
                        response = {"musicxml": encode(data), "verified": True, "crossingHints": hints}
                elif self.path == "/api/preview":
                    response = {"pages": render(available["export"], body, work, preview=True)}
                else:
                    document = render(available["export"], body, work)
        except RecognitionBlocked as error:
            code, response = 422, {"error": str(error), "code": error.code}
        except WorkflowError as error:
            code, response = 422, {"error": str(error)}
        except (ValueError, UnicodeError):
            code, response = 400, {"error": "请求内容无法读取，请重新选择文件。"}
        except (BrokenPipeError, ConnectionResetError):
            return
        except OSError as error:
            print(error, flush=True)
            code, response = 500, {"error": "无法读写本机临时文件，请检查磁盘权限和可用空间。"}
        finally:
            TOOL_SLOTS.release()
        try:
            if code == 200 and document is not None:
                self.respond(document, "application/pdf")
            else:
                self.send_json(response, code)
        except (BrokenPipeError, ConnectionResetError):
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with PianoServer(("127.0.0.1", args.port)) as server:
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()
