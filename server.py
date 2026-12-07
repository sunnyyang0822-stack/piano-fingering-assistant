"""Local Audiveris, PianoPlayer and MuseScore Studio integration."""

import argparse
import base64
import binascii
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile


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
        "generate": tool("PIANOPLAYER_EXE", ("pianoplayer.exe", "pianoplayer"), [
            ROOT / ".venv/Scripts/pianoplayer.exe"
        ]),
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
        event_rows = []
        for measure in measures:
            events = []
            for note in measure.findall("note"):
                staff, voice = note.findtext("staff", "1"), note.findtext("voice", "1")
                staffs.setdefault(staff, set()).add(voice)
                pitch = note.find("pitch")
                accidental = {"-2": "𝄫", "-1": "♭", "1": "♯", "2": "𝄪"}
                label = "休止" if note.find("rest") is not None else "无定音"
                if pitch is not None:
                    alter = pitch.findtext("alter", "0")
                    label = pitch.findtext("step", "") + accidental.get(alter, f"({alter})" if alter != "0" else "") + pitch.findtext("octave", "")
                events.append({
                    "staff": staff, "voice": voice, "pitch": label, "type": note.findtext("type", ""),
                    "dots": len(note.findall("dot")), "duration": note.findtext("duration", ""),
                    "tie": [tie.get("type") for tie in note.findall("tie")],
                    "finger": [finger.text for finger in note.findall("notations/technical/fingering")],
                })
            event_rows.append({"number": measure.get("number", ""), "events": events})
        parts.append({
            "index": index, "name": names.get(part.get("id")) or f"声部 {index + 1}",
            "measures": event_rows, "staffs": {key: sorted(value) for key, value in staffs.items()},
        })
    return parts


def encode(data):
    return base64.b64encode(data).decode("ascii")


def decode_score(payload):
    try:
        return base64.b64decode(payload["musicxml"], validate=True)
    except (KeyError, TypeError, binascii.Error) as error:
        raise WorkflowError("缺少可读取的 MusicXML，请重新识谱。") from error


def recognize(executable, image, work):
    if image.startswith(b"\x89PNG\r\n\x1a\n"):
        suffix = ".png"
    elif image.startswith(b"\xff\xd8\xff"):
        suffix = ".jpg"
    else:
        raise WorkflowError("请选择 PNG 或 JPG 格式的单页乐谱截图。")
    source = work / ("score" + suffix)
    source.write_bytes(image)
    output = work / "omr"
    output.mkdir()
    message = "识谱失败。请换一张清晰、正向的单页乐谱截图。"
    run(executable, ["-batch", "-export", "-output", output, "--", source], message, timeout=150)
    files = [path for path in output.rglob("*") if path.suffix.lower() in {".mxl", ".xml", ".musicxml"}]
    if len(files) != 1:
        raise WorkflowError("未识别出唯一一份乐谱，请上传只含一首曲目的单页截图。")
    path = files[0]
    if path.suffix.lower() != ".mxl":
        return path.read_bytes()
    try:
        with ZipFile(path) as archive:
            container = ET.fromstring(archive.read("META-INF/container.xml"))
            entry = container.find(".//{*}rootfile").get("full-path")
            if archive.getinfo(entry).file_size > MAX_XML:
                raise WorkflowError("识谱结果超过 4 MB。")
            return archive.read(entry)
    except (BadZipFile, KeyError, AttributeError, ET.ParseError) as error:
        raise WorkflowError(message) from error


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
        raise WorkflowError("原版需要连续的数字小节编号，请核对识谱结果。")
    notes = target_notes(score, part, staff, start, end)
    if not staff.isascii() or not staff.isdigit() or int(staff) < 1 or not notes:
        raise WorkflowError("所选小节中没有该谱表的音符。")
    staff_notes = target_notes(score, part, staff, 1, len(measures))
    if len({note.findtext("voice", "1") for note in staff_notes}) != 1 or any(
        note.find("chord") is not None or note.find("unpitched") is not None for note in notes
    ):
        raise WorkflowError("原版工作流需要右手单声部旋律，请选择符合范围的谱表和选段。")
    source, output = work / "source.musicxml", work / "fingering.musicxml"
    source.write_bytes(data)
    message = "无法生成原版指法，请检查右手谱表和小节范围后重试。"
    run(executable, [source, "-r", "--manual-routing", "-rpart", part, "--rstaff", staff,
                     "--lstaff", "2" if staff == "1" else "1", "-s", numbers[start - 1],
                     "-n", end - start + 1, "-d", "0", "--hand-size", "M",
                     "--chord-note-stagger-s", "0.05", "-z", "-o", output], message)
    if not output.is_file():
        raise WorkflowError(message)
    result = output.read_bytes()
    marked = target_notes(score_tree(result), part, staff, start, end)
    attacks = [
        note for note in marked if note.find("pitch") is not None and not any(
            tie.get("type") in {"stop", "continue"} for tie in note.findall("tie")
        )
    ]
    if len(marked) != len(notes) or not attacks or any(
        [finger.text for finger in note.findall("notations/technical/fingering")] not in
        [[str(finger)] for finger in range(1, 6)] for note in attacks
    ):
        raise WorkflowError("原版未能给所选段的每个起音标注指法，请核对谱面并重新选段。")
    return result


def render(executable, data, work, preview=False):
    score_tree(data)
    source = work / "score.musicxml"
    source.write_bytes(data)
    output = work / ("score.png" if preview else "score.pdf")
    message = "MuseScore 无法排版这份 MusicXML，请核对谱面后重试。"
    options = ["-T", "10", "-r", "110"] if preview else []
    run(executable, [*options, "-o", output, source], message)
    if preview:
        images = sorted(work.glob("score-*.png"))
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
                    self.send_json({"musicxml": encode(data), "parts": score_parts(score_tree(data))})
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
