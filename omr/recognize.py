"""Convert one score screenshot to a full-page MusicXML export."""
import argparse
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from xml.etree import ElementTree

VERSION = "5.11.0"
EXPORT_OPTIONS = [
    "-batch", "-transcribe", "-export",
    "-constant", "org.audiveris.omr.sheet.BookManager.useCompression=false",
    "-constant", "org.audiveris.omr.sheet.BookManager.useOpus=false",
]


class RecognitionError(Exception):
    def __init__(self, code, message, engine_exit_code=None):
        super().__init__(message)
        self.code = code
        self.engine_exit_code = engine_exit_code


def run_engine(command, timeout, log):
    try:
        result = subprocess.run(
            command, stdout=log, stderr=subprocess.STDOUT, timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise RecognitionError("ENGINE_NOT_FOUND", "Audiveris executable was not found.") from exc
    except subprocess.TimeoutExpired as exc:
        raise RecognitionError("ENGINE_TIMEOUT", "Audiveris exceeded the command timeout.") from exc
    return result.returncode


def read_parts(path):
    try:
        score = ElementTree.parse(path).getroot()
    except ElementTree.ParseError as exc:
        raise RecognitionError("INVALID_EXPORT", "Audiveris exported malformed XML.") from exc
    if score.tag != "score-partwise":
        raise RecognitionError("INVALID_EXPORT", "Expected score-partwise MusicXML.")

    parts = []
    has_pitch = False
    for part_index, part in enumerate(score.findall("part")):
        measures = []
        for measure_index, measure in enumerate(part.findall("measure"), start=1):
            groups = {}
            for note in measure.findall("note"):
                staff = int(note.findtext("staff", "1"))
                voice = note.findtext("voice", "1")
                group = groups.setdefault(
                    (staff, voice), {"staff": staff, "voice": voice, "notes": 0, "rests": 0}
                )
                is_rest = note.find("rest") is not None
                group["rests" if is_rest else "notes"] += 1
                has_pitch |= note.find("pitch") is not None
            measures.append({
                "index": measure_index,
                "number": measure.get("number"),
                "staff_voices": list(groups.values()),
            })
        parts.append({"id": part.get("id"), "index": part_index, "measures": measures})
    if not has_pitch:
        raise RecognitionError("NO_NOTES", "Audiveris exported no pitched notes.")
    return parts


def recognize(image, output_dir, executable, timeout=120):
    image = Path(image).resolve()
    if image.suffix.lower() not in {".png", ".jpg", ".jpeg"} or not image.is_file():
        return {"ok": False, "code": "INVALID_INPUT", "message": "Expected an existing PNG or JPEG."}
    if timeout < 1:
        return {"ok": False, "code": "INVALID_INPUT", "message": "Timeout must be positive."}

    log_path = None
    try:
        output_dir = Path(output_dir).resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        job_dir = Path(tempfile.mkdtemp(prefix="omr-", dir=output_dir))
        log_path = job_dir / "audiveris.log"
        with tempfile.TemporaryDirectory(prefix="audiveris-") as export_dir:
            with log_path.open("wb") as log:
                exit_code = run_engine([executable, "-batch", "-version"], timeout, log)
            version_log = log_path.read_text(encoding="utf-8", errors="replace")
            if exit_code != 0:
                raise RecognitionError("ENGINE_VERSION_FAILED", "Audiveris version check failed.", exit_code)
            if not re.search(rf"(?m)^- Version:\s+{re.escape(VERSION)}[ \t\r]*$", version_log):
                raise RecognitionError("VERSION_MISMATCH", f"Expected Audiveris {VERSION}.")

            with log_path.open("ab") as log:
                exit_code = run_engine(
                    [executable, *EXPORT_OPTIONS, "-output", export_dir, "--", str(image)],
                    timeout, log,
                )
            if exit_code != 0:
                raise RecognitionError("RECOGNITION_FAILED", "Audiveris batch recognition failed.", exit_code)

            exports = sorted(Path(export_dir).rglob("*.xml"))
            if not exports:
                raise RecognitionError("NO_EXPORT", "Audiveris did not export any MusicXML.", exit_code)
            if len(exports) != 1:
                raise RecognitionError("MULTIPLE_EXPORTS", "Expected a single full-page MusicXML export.")
            parts = read_parts(exports[0])
            destination = job_dir / "recognized.musicxml"
            pending = job_dir / "recognized.tmp"
            shutil.copyfile(exports[0], pending)
            pending.replace(destination)

        return {
            "ok": True, "audiveris_version": VERSION, "scope": "full_page",
            "musicxml_path": str(destination), "log_path": str(log_path), "parts": parts,
        }
    except RecognitionError as exc:
        result = {"ok": False, "code": exc.code, "message": str(exc)}
        if exc.engine_exit_code is not None:
            result["engine_exit_code"] = exc.engine_exit_code
    except (OSError, ValueError) as exc:
        result = {"ok": False, "code": "IO_ERROR", "message": str(exc)}
    if log_path is not None and log_path.is_file():
        result["log_path"] = str(log_path)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--audiveris", default="Audiveris.exe", help="Audiveris console executable")
    parser.add_argument("--timeout", type=int, default=120, help="seconds per Audiveris command")
    args = parser.parse_args()
    result = recognize(args.image, args.output_dir, args.audiveris, args.timeout)
    print(json.dumps(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
