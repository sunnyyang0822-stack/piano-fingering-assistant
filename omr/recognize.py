"""Convert one score screenshot to a full-page MusicXML export."""
import argparse
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from xml.etree import ElementTree
from zipfile import BadZipFile

if __package__:
    from . import scan_recovery
    from .hand_text import recover_hand_text
    from .page_checks import SHORT_STAFF_OPTION, page_coverage, read_sheet
else:
    import scan_recovery
    from hand_text import recover_hand_text
    from page_checks import SHORT_STAFF_OPTION, page_coverage, read_sheet

VERSION = "5.11.0"
EXPORT_OPTIONS = [
    "-batch", "-transcribe", "-export",
    "-constant", "org.audiveris.omr.sheet.BookManager.useCompression=false",
    "-constant", "org.audiveris.omr.sheet.BookManager.useOpus=false",
]


class RecognitionError(Exception):
    def __init__(self, code, message, engine_exit_code=None, **evidence):
        super().__init__(message)
        self.code = code
        self.engine_exit_code = engine_exit_code
        self.evidence = evidence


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


def read_score(path):
    try:
        score = ElementTree.parse(path).getroot()
    except ElementTree.ParseError as exc:
        raise RecognitionError("INVALID_EXPORT", "Audiveris exported malformed XML.") from exc
    if score.tag != "score-partwise":
        raise RecognitionError("INVALID_EXPORT", "Expected score-partwise MusicXML.")
    return score


def read_parts(path):
    return score_parts(read_score(path))


def score_parts(score):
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


def transcribe(executable, image, export_dir, timeout, log_path, extra_options=()):
    export_dir.mkdir()
    with log_path.open("ab") as log:
        exit_code = run_engine(
            [executable, *EXPORT_OPTIONS, *extra_options, "-output", str(export_dir), "--", str(image)],
            timeout, log,
        )
    if exit_code:
        raise RecognitionError("RECOGNITION_FAILED", "Audiveris batch recognition failed.", exit_code)
    exports = sorted(export_dir.rglob("*.xml"))
    if not exports:
        raise RecognitionError("NO_EXPORT", "Audiveris did not export any MusicXML.", exit_code)
    if len(exports) != 1:
        raise RecognitionError("MULTIPLE_EXPORTS", "Expected a single full-page MusicXML export.")
    books = list(export_dir.rglob("*.omr"))
    if len(books) != 1:
        raise RecognitionError("OMR_GEOMETRY_UNAVAILABLE", "Audiveris did not save one OMR project.")
    try:
        sheet = read_sheet(books[0])
    except (BadZipFile, KeyError, ElementTree.ParseError) as exc:
        raise RecognitionError("OMR_GEOMETRY_UNAVAILABLE", "Cannot read the Audiveris sheet.") from exc
    if sheet.find("scale/interline[@main]") is None or sheet.find("skew") is None:
        raise RecognitionError("OMR_GEOMETRY_UNAVAILABLE", "Audiveris sheet geometry is incomplete.")
    return exports[0], read_score(exports[0]), sheet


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

            try:
                from PIL import Image
            except ImportError as exc:
                raise RecognitionError(
                    "IMAGE_CHECK_UNAVAILABLE", "Install omr/requirements.txt to check raster coverage."
                ) from exc
            with Image.open(image) as source:
                if source.width * source.height > 30_000_000:
                    raise RecognitionError("INVALID_INPUT", "The image exceeds 30 megapixels.")
                if "A" in source.getbands() or "transparency" in source.info:
                    background = Image.new("RGBA", source.size, "white")
                    background.alpha_composite(source.convert("RGBA"))
                    raster = background.convert("L")
                else:
                    raster = source.convert("L")
            path, score, sheet = transcribe(
                executable, image, Path(export_dir) / "initial", timeout, log_path,
            )
            coverage = page_coverage(raster, sheet, score.findall("part"))
            retried = bool(coverage["missing_staves"])
            if retried:
                initial = coverage
                try:
                    path, score, sheet = transcribe(
                        executable, image, Path(export_dir) / "short-staff", timeout, log_path,
                        ("-constant", SHORT_STAFF_OPTION),
                    )
                except RecognitionError as exc:
                    raise RecognitionError(
                        "STAFF_COVERAGE_MISMATCH", "Visible staves were missing and retry failed.",
                        page_coverage=initial, retry_code=exc.code,
                    ) from exc
                coverage = page_coverage(raster, sheet, score.findall("part"))
                coverage["before_retry"] = initial
            coverage["short_staff_retry"] = retried
            if coverage["status"] == "mismatch" or (retried and coverage["status"] != "matched"):
                raise RecognitionError(
                    "STAFF_COVERAGE_MISMATCH", "Cannot account for all visible staves in MusicXML.",
                    page_coverage=coverage,
                )

            retry = scan_recovery.retry_image(raster, score, sheet)
            if retry is not None:
                adjusted, gaps = retry
                retry_path = Path(export_dir) / "restored.png"
                adjusted.save(retry_path)
                options = ("-constant", SHORT_STAFF_OPTION) if retried else ()
                if score.find(".//chord") is not None:
                    options += scan_recovery.BEAM_OPTIONS
                _, candidate, new_sheet = transcribe(
                    executable, retry_path, Path(export_dir) / "stroke-retry",
                    timeout, log_path, options,
                )
                check = page_coverage(raster, new_sheet, candidate.findall("part"))
                if check["status"] == "mismatch" or (
                    coverage["status"] == "matched" and check["status"] != "matched"
                ):
                    raise RecognitionError(
                        "STAFF_COVERAGE_MISMATCH", "Retry lost staff coverage.", page_coverage=check,
                    )
                try:
                    scan_recovery.validate_retry(raster, score, candidate, new_sheet, gaps)
                except scan_recovery.UncertainScan as exc:
                    raise RecognitionError("SCAN_UNCERTAIN", str(exc)) from exc
                score, sheet = candidate, new_sheet
                coverage["stroke_retry"] = check

            hand_text = recover_hand_text(raster, sheet, score)
            if hand_text["status"] == "review_required":
                raise RecognitionError(
                    "HAND_TEXT_UNCERTAIN", "A hand marking could not be assigned safely.",
                    page_coverage=coverage, hand_text=hand_text,
                )
            parts = score_parts(score)
            destination = job_dir / "recognized.musicxml"
            pending = job_dir / "recognized.tmp"
            if hand_text["markers"] or retry is not None:
                ElementTree.indent(score, space="  ")
                ElementTree.ElementTree(score).write(pending, encoding="utf-8", xml_declaration=True)
            else:
                shutil.copyfile(path, pending)
            pending.replace(destination)

        return {
            "ok": True, "audiveris_version": VERSION, "scope": "full_page",
            "musicxml_path": str(destination), "log_path": str(log_path), "parts": parts,
            "page_coverage": coverage, "hand_text": hand_text,
        }
    except RecognitionError as exc:
        result = {"ok": False, "code": exc.code, "message": str(exc)}
        result.update(exc.evidence)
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
