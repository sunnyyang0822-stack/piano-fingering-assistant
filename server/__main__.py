"""Loopback HTTP application for the piano fingering workflow."""

import argparse
import json
import threading
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from email.parser import BytesParser
from email.policy import default
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from .engraving import EngravingError, engrave
from .fingering import FingeringError, annotate
from .recognition import RecognitionError, recognize


ROOT = Path(__file__).resolve().parents[1]
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/prototype/app.js": ("prototype/app.js", "text/javascript; charset=utf-8"),
    "/prototype/styles.css": ("prototype/styles.css", "text/css; charset=utf-8"),
}
MAX_IMAGE_BYTES = 20 * 1024 * 1024


class RequestError(ValueError):
    def __init__(self, message, status=HTTPStatus.BAD_REQUEST):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Score:
    path: Path
    measures: list[dict[str, str]]
    staff_count: int


@dataclass(frozen=True)
class Asset:
    path: Path
    content_type: str
    attachment: bool = False


def inspect_score(musicxml):
    try:
        root = ET.parse(musicxml).getroot()
    except ET.ParseError as error:
        raise RecognitionError("识谱未能导出有效乐谱，请换一张更清晰的图片。") from error
    parts = root.findall("{*}part")
    if root.tag.rsplit("}", 1)[-1] != "score-partwise" or len(parts) != 1:
        raise RecognitionError("请上传只有一个钢琴声部的单页谱，双手应在同一组上下谱表内。")
    bars = parts[0].findall("{*}measure")
    if not bars or not any(note.find("{*}pitch") is not None for bar in bars for note in bar.findall("{*}note")):
        raise RecognitionError("未识别到可演奏的乐谱，请换一张更清晰的图片。")
    staves = root.findall("./{*}part/{*}measure/{*}attributes/{*}staves")
    staff_markers = root.findall("./{*}part/{*}measure/{*}note/{*}staff")
    try:
        staff_count = max([1, *(int(item.text) for item in staves + staff_markers)])
    except (TypeError, ValueError) as error:
        raise RecognitionError("未能识别谱表，请换一张更清晰的图片。") from error
    if staff_count not in (1, 2):
        raise RecognitionError("当前支持单谱表或上下两条谱表的钢琴谱。")
    measures = [
        {"id": f"m{index + 1}", "label": bar.get("number") or str(index + 1)}
        for index, bar in enumerate(bars)
    ]
    return Score(musicxml, measures, staff_count)


def image_suffix(image):
    if image.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if image.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if image.startswith((b"II*\x00", b"MM\x00*")):
        return ".tif"
    if image.startswith(b"BM"):
        return ".bmp"
    if image.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    raise RequestError("请选择 PNG、JPG、TIFF、BMP 或 GIF 格式的谱面图片。")


class WorkflowServer(ThreadingHTTPServer):
    daemon_threads = False

    def __init__(self, port, storage):
        super().__init__(("127.0.0.1", port), WorkflowHandler)
        self.storage = storage
        self.scores = {}
        self.results = {}
        self.lock = threading.Lock()

    def recognize_score(self, image):
        suffix = image_suffix(image)
        score_id = uuid.uuid4().hex
        work = self.storage / score_id
        work.mkdir()
        upload = work / f"input{suffix}"
        upload.write_bytes(image)
        score = inspect_score(recognize(upload, work))
        with self.lock:
            self.scores[score_id] = score
        return {"scoreId": score_id, "staffCount": score.staff_count, "measures": score.measures}

    def generate_score(self, options):
        if not isinstance(options, dict):
            raise RequestError("生成设置格式有误。")
        score_id = options.get("scoreId")
        with self.lock:
            score = self.scores.get(score_id) if isinstance(score_id, str) else None
        if score is None:
            raise RequestError("识谱已过期，请重新选择文件并识谱。", HTTPStatus.GONE)

        positions = {measure["id"]: index for index, measure in enumerate(score.measures)}
        start_id, end_id = options.get("startMeasureId"), options.get("endMeasureId")
        if not isinstance(start_id, str) or not isinstance(end_id, str):
            raise RequestError("请填写起始及结束小节。")
        start, end = positions.get(start_id), positions.get(end_id)
        if start is None or end is None or not 4 <= end - start + 1 <= 8:
            raise RequestError("请选择该谱面中连续的 4–8 小节。")
        hand, version = options.get("hand"), options.get("version")
        if hand not in ("right", "left", "both") or version not in ("original", "beginner"):
            raise RequestError("请选择有效的手别和指法版本。")
        if score.staff_count == 1 and hand != "right":
            raise RequestError("此谱只有一条谱表，请选择「仅右手」。")

        result_id = uuid.uuid4().hex
        work = self.storage / result_id
        work.mkdir()
        musicxml = work / "piano-fingering.musicxml"
        annotated = annotate(score.path, musicxml, start, end, hand, version)
        if not annotated or not annotated.issubset(range(start, end + 1)):
            raise FingeringError("指法写回核对失败，请重新生成。")
        annotated_ids = {score.measures[index]["id"] for index in annotated}
        engraving = engrave(musicxml, work, score.measures, annotated_ids, score.staff_count)
        assets = {
            "piano-fingering.musicxml": Asset(musicxml, "application/vnd.recordare.musicxml+xml", True),
            "piano-fingering.pdf": Asset(engraving["pdfPath"], "application/pdf", True),
        }
        base = f"/api/results/{result_id}"
        systems = []
        for index, system in enumerate(engraving["systems"], 1):
            name = f"system-{index}.svg"
            assets[name] = Asset(system["svgPath"], "image/svg+xml")
            systems.append({
                "measureIds": system["measureIds"],
                "annotatedMeasureIds": system["annotatedMeasureIds"],
                "staffCount": system["staffCount"],
                "svgUrl": f"{base}/{name}",
            })
        if not all(asset.path.is_file() and asset.path.stat().st_size for asset in assets.values()):
            raise RuntimeError("Missing generation artifact")
        with self.lock:
            self.results[result_id] = assets
        return {
            "resultId": result_id,
            "writebackVerified": True,
            "systems": systems,
            "downloads": {
                "pdfUrl": f"{base}/piano-fingering.pdf",
                "musicXmlUrl": f"{base}/piano-fingering.musicxml",
            },
        }


class WorkflowHandler(BaseHTTPRequestHandler):
    def send_bytes(self, status, body, content_type, attachment=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        if attachment:
            self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_bytes(status, body, "application/json; charset=utf-8")

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in STATIC_FILES:
            name, content_type = STATIC_FILES[path]
            self.send_bytes(HTTPStatus.OK, (ROOT / name).read_bytes(), content_type)
            return
        pieces = path.split("/")
        if len(pieces) == 5 and pieces[1:3] == ["api", "results"]:
            result_id, name = pieces[3:]
            with self.server.lock:
                asset = self.server.results.get(result_id, {}).get(name)
            if asset:
                self.send_bytes(
                    HTTPStatus.OK, asset.path.read_bytes(), asset.content_type,
                    name if asset.attachment else None,
                )
                return
        if path == "/favicon.ico":
            self.send_bytes(HTTPStatus.NO_CONTENT, b"", "image/x-icon")
            return
        self.send_json(HTTPStatus.NOT_FOUND, {"error": "未找到文件。"})

    def read_body(self, maximum):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise RequestError("请求大小无效。") from error
        if length <= 0:
            raise RequestError("请求为空。")
        if length > maximum:
            raise RequestError("请求文件过大。", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        return self.rfile.read(length)

    def read_upload(self):
        content_type = self.headers.get("Content-Type", "")
        if self.headers.get_content_type() != "multipart/form-data":
            raise RequestError("请通过网页上传图片。")
        body = self.read_body(MAX_IMAGE_BYTES + 16 * 1024)
        message = BytesParser(policy=default).parsebytes(
            f"Content-Type: {content_type}\r\n\r\n".encode("ascii") + body
        )
        files = [
            part.get_payload(decode=True)
            for part in message.iter_parts()
            if part.get_param("name", header="content-disposition") == "file"
        ]
        if len(files) != 1 or not files[0]:
            raise RequestError("请选择一张谱面图片。")
        if len(files[0]) > MAX_IMAGE_BYTES:
            raise RequestError("图片不能超过 20 MB。", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        return files[0]

    def do_POST(self):
        origin = self.headers.get("Origin")
        local_origins = {
            f"http://127.0.0.1:{self.server.server_port}",
            f"http://localhost:{self.server.server_port}",
        }
        try:
            if origin and origin not in local_origins:
                raise RequestError("请从本机打开钢琴指法助手。", HTTPStatus.FORBIDDEN)
            path = urlsplit(self.path).path
            if path == "/api/recognize":
                data = self.server.recognize_score(self.read_upload())
            elif path == "/api/generate":
                if self.headers.get_content_type() != "application/json":
                    raise RequestError("生成设置格式有误。")
                try:
                    options = json.loads(self.read_body(16 * 1024))
                except (UnicodeError, json.JSONDecodeError) as error:
                    raise RequestError("生成设置格式有误。") from error
                data = self.server.generate_score(options)
            else:
                raise RequestError("接口不存在。", HTTPStatus.NOT_FOUND)
        except RequestError as error:
            self.send_error_json(error.status, str(error))
        except (RecognitionError, FingeringError, EngravingError) as error:
            self.send_error_json(HTTPStatus.UNPROCESSABLE_ENTITY, str(error))
        except Exception as error:
            self.log_error("%s: %s", type(error).__name__, error)
            self.send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, "处理失败，请查看本地服务日志后重试。")
        else:
            try:
                self.send_json(HTTPStatus.OK, data)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def send_error_json(self, status, message):
        try:
            self.send_json(status, {"error": message})
        except (BrokenPipeError, ConnectionResetError):
            pass


def main():
    parser = argparse.ArgumentParser(description="Start the local piano fingering web server.")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="piano-assistant-") as storage:
        with WorkflowServer(args.port, Path(storage)) as server:
            print(f"http://127.0.0.1:{server.server_port}/", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
