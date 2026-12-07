"""Local Audiveris, PianoPlayer and MuseScore Studio integration."""

import argparse
import base64
import binascii
from importlib.util import find_spec
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

from omr.recognize import recognize as recognize_score
from fingering.hand_routing import note_hands
from fingering.verification import is_attack, note_positions, verify_writeback, written_marks


ROOT = Path(__file__).resolve().parent
MAX_BODY = 12 * 1024 * 1024
MAX_XML = 4 * 1024 * 1024
TOOL_SLOTS = BoundedSemaphore(1)
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/prototype/app.js": ("prototype/app.js", "text/javascript; charset=utf-8"),
    "/prototype/styles.css": ("prototype/styles.css", "text/css; charset=utf-8"),
}


class WorkflowError(Exception):
    pass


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


def score_parts(score):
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
        clefs = opening_clefs(part)
        parts.append({
            "index": index, "name": names.get(part.get("id")) or f"声部 {index + 1}",
            "measures": event_rows,
            "staffs": {key: sorted(value) for key, value in staffs.items()},
            "clefs": clefs,
        })
    return parts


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
        path = Path(result["musicxml_path"])
        if path.stat().st_size > MAX_XML:
            raise WorkflowError("识谱结果超过 4 MB。")
        return path.read_bytes()
    code = result["code"]
    print(f"Audiveris {code}: {result['message']}", flush=True)
    messages = {
        "ENGINE_NOT_FOUND": "无法启动 Audiveris，请检查本机配置。",
        "ENGINE_VERSION_FAILED": "无法读取 Audiveris 版本，请检查本机配置。",
        "VERSION_MISMATCH": "请配置 Audiveris 5.11.0 控制台版。",
        "ENGINE_TIMEOUT": "识谱超时。请换一张清晰、正向的单页乐谱截图。",
        "MULTIPLE_EXPORTS": "请上传只含一首曲目的单页乐谱。",
    }
    raise WorkflowError(messages.get(code, "识谱失败。请使用清晰、正向、白底的单页截图。"))


def target_notes(score, part, staff, start, end):
    measures = score.findall("part")[part].findall("measure")
    return [
        note for measure in measures[start - 1:end] for note in measure.findall("note")
        if note.findtext("staff", "1") == staff
    ]


def generate(executable, data, payload, work):
    score = score_tree(data)
    try:
        part, start, end = (payload[key] for key in ("part", "start", "end"))
        staff = str(payload["staff"])
    except KeyError as error:
        raise WorkflowError("请选择右手谱表和小节范围。") from error
    parts = score.findall("part")
    mode = payload.get("mode", "original")
    if mode not in ("original", "beginner"):
        raise WorkflowError("请选择原版指法或初学者指法。")
    if not all(type(value) is int for value in (part, start, end)) or not 0 <= part < len(parts):
        raise WorkflowError("右手声部或小节范围无效。")
    measures = parts[part].findall("measure")
    if not 1 <= start <= end <= len(measures) or not 4 <= end - start + 1 <= 8:
        raise WorkflowError("请选择连续的 4–8 小节。")
    # PianoPlayer uses printed numeric measure numbers for -s rather than positions.
    labels = [measure.get("number", "") for measure in measures]
    try:
        numbers = [int(label) for label in labels]
    except ValueError:
        raise WorkflowError("原版需要连续的数字小节编号。") from None
    if numbers != list(range(numbers[0], numbers[0] + len(numbers))):
        raise WorkflowError("需要连续的数字小节编号，请换一张截图。")
    notes = target_notes(score, part, staff, start, end)
    if not staff.isascii() or not staff.isdigit() or int(staff) < 1 or not notes:
        raise WorkflowError("所选小节中没有该谱表的音符。")
    hands = note_hands(parts[part])
    if any(hands[note] != "右" for note in notes if is_attack(note)):
        raise WorkflowError("选段含左手或手别不明确的音符，请选择右手片段。")
    staff_notes = target_notes(score, part, staff, 1, len(measures))
    voices = {note.findtext("voice", "1") for note in staff_notes}
    if len(voices) != 1 or any(
        note.find("chord") is not None or note.find("unpitched") is not None for note in notes
    ):
        raise WorkflowError("原版工作流需要右手单声部旋律，请选择符合范围的谱表和选段。")
    source, output = work / "source.musicxml", work / "fingering.musicxml"
    report = work / "fingering-report.json"
    voice = next(iter(voices))
    source.write_bytes(data)
    message = "无法生成指法，请检查右手谱表和小节范围后重试。"
    run(executable, ["-m", "fingering", source, "--part", part, "--staff", staff,
                     "--voice", voice, "--start", numbers[start - 1],
                     "--end", numbers[end - 1], "--mode", mode, "--output", output,
                     "--annotation-plan", report, "--respect-hand-markings"], message)
    try:
        result = output.read_bytes()
        manifest = json.loads(report.read_text(encoding="utf-8"))
        route = {"part": part, "staff": int(staff), "voice": voice, "start": numbers[start - 1],
                 "end": numbers[end - 1], "mode": mode}
        if any(manifest.get(key) != value for key, value in route.items()):
            raise ValueError("algorithm report route or mode differs from the request")
        verify_writeback(score, score_tree(result), manifest["annotation_plan"],
                         part, staff, voice, start, end, mode)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError, WorkflowError) as error:
        print(f"指法逐音核对失败: {error}", flush=True)
        raise WorkflowError("指法核对未通过，请重试。") from None
    return result


def crossing_hints(score, part, staff, start, end):
    hints = []
    for position, note in note_positions(score).items():
        if position[:2] != (part, str(staff)) or not start <= position[3] <= end or not is_attack(note):
            continue
        _, crossings = written_marks(note)
        for label in crossings:
            hints.append(f"第 {position[4]} 小节 · {note.findtext('pitch/step')}{note.findtext('pitch/octave')} · {label}")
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


class Handler(BaseHTTPRequestHandler):
    def respond(self, content, mime, status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, item, status=200):
        self.respond(json.dumps(item, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", status)

    @property
    def host(self):
        return f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if self.headers.get("Host") != self.host:
            self.send_error(403)
            return
        path = urlsplit(self.path).path
        if path == "/api/status":
            self.send_json({"app": "piano-fingering-assistant", **{key: bool(value) for key, value in tools().items()}})
        elif path in STATIC:
            filename, mime = STATIC[path]
            self.respond((ROOT / filename).read_bytes(), mime)
        else:
            self.send_error(404)

    def do_POST(self):
        if self.headers.get("Host") != self.host or self.headers.get("Origin") != f"http://{self.host}":
            self.send_error(403)
            return
        if self.path not in {"/api/recognize", "/api/generate", "/api/preview", "/api/pdf"}:
            self.send_error(404)
            return
        if not TOOL_SLOTS.acquire(blocking=False):
            self.send_json({"error": "本机正在处理另一项谱面任务，请稍后重试。"}, 409)
            return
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
                    self.send_json({"musicxml": encode(data), "parts": score_parts(score_tree(data))})
                elif self.path == "/api/generate":
                    payload = json.loads(body)
                    if not isinstance(payload, dict):
                        raise WorkflowError("无效的指法请求。")
                    data = generate(available["generate"], decode_score(payload), payload, work)
                    hints = crossing_hints(score_tree(data), payload["part"], payload["staff"],
                                           payload["start"], payload["end"]) if payload.get("mode") == "beginner" else []
                    self.send_json({"musicxml": encode(data), "verified": True, "crossingHints": hints})
                elif self.path == "/api/preview":
                    self.send_json({"pages": render(available["export"], body, work, preview=True)})
                else:
                    self.respond(render(available["export"], body, work), "application/pdf")
        except WorkflowError as error:
            self.send_json({"error": str(error)}, 422)
        except (ValueError, UnicodeError):
            self.send_json({"error": "请求内容无法读取，请重新选择文件。"}, 400)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except OSError as error:
            print(error, flush=True)
            self.send_json({"error": "无法读写本机临时文件，请检查磁盘权限和可用空间。"}, 500)
        finally:
            TOOL_SLOTS.release()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()
