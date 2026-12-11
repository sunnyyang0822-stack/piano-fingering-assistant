"""Recognize a single printed score image using the local Audiveris CLI."""

from contextlib import ExitStack
import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile


class RecognitionError(RuntimeError):
    """The image could not be turned into a supported MusicXML score."""


LOGGER = logging.getLogger(__name__)
MAX_XML_BYTES = 16 * 1024 * 1024
RUNTIME_DIR = Path(__file__).resolve().parents[1] / ".piano-runtime" / "audiveris"


def _audiveris() -> Path:
    configured = os.environ.get("PIANO_AUDIVERIS")
    if configured:
        executable = Path(configured).expanduser()
        if executable.is_file():
            return executable.resolve()
        raise RecognitionError("PIANO_AUDIVERIS 指向的识谱程序不存在。")

    if os.name == "nt":
        for root in (RUNTIME_DIR, Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Audiveris"):
            for filename in ("Audiveris.exe", "AudiverisConsole.exe"):
                candidate = root / filename
                if candidate.is_file():
                    return candidate
    else:
        candidate = RUNTIME_DIR / "bin" / "Audiveris"
        if candidate.is_file():
            return candidate

    executable = shutil.which("audiveris")
    if executable:
        return Path(executable).resolve()
    raise RecognitionError("未找到 Audiveris，请安装后设置 PIANO_AUDIVERIS。")


def _musicxml_from_mxl(path: Path) -> bytes:
    with ZipFile(path) as archive:
        with archive.open("META-INF/container.xml") as entry:
            index = entry.read(64 * 1024 + 1)
        if len(index) > 64 * 1024:
            raise ValueError("MXL index is too large")
        container = ET.fromstring(index)
        rootfile = container.find(".//{*}rootfile")
        if rootfile is None or not rootfile.get("full-path"):
            raise ValueError("MXL root file is missing")
        with archive.open(rootfile.get("full-path")) as entry:
            return entry.read(MAX_XML_BYTES + 1)


def _read_score(path: Path) -> bytes:
    if path.suffix.casefold() == ".mxl":
        content = _musicxml_from_mxl(path)
    else:
        with path.open("rb") as source:
            content = source.read(MAX_XML_BYTES + 1)
    if len(content) > MAX_XML_BYTES:
        raise ValueError("MusicXML output is too large")
    root = ET.fromstring(content)
    if root.tag != "score-partwise" or root.find("./part/measure/note/pitch") is None:
        raise ValueError("MusicXML does not contain a recognized pitched score")
    return content


def _engine_environment(executable: Path, output: Path) -> dict[str, str]:
    environment = os.environ.copy()
    if os.name == "nt":
        config = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        environment["APPDATA"] = str(output / "config")
        environment["LOCALAPPDATA"] = str(output / "cache")
    elif sys.platform == "darwin":
        # Audiveris uses application support on macOS rather than XDG locations.
        config = Path.home() / "Library" / "Application Support"
    else:
        config = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        environment["XDG_CONFIG_HOME"] = str(output / "config")
        environment["XDG_CACHE_HOME"] = str(output / "cache")
        environment["XDG_DATA_HOME"] = str(output / "data")

    if not environment.get("TESSDATA_PREFIX"):
        system_tessdata = config / "AudiverisLtd" / "audiveris"
        if os.name == "nt":
            system_tessdata /= "config"
        candidates = (executable.parent / "tessdata", RUNTIME_DIR / "tessdata", system_tessdata / "tessdata")
        for directory in candidates:
            if directory.is_dir() and any(directory.glob("*.traineddata")):
                environment["TESSDATA_PREFIX"] = str(directory)
                break
    return environment


def recognize(image_path: Path, work_dir: Path) -> Path:
    """Run optical music recognition and return the full recognized MusicXML page."""
    executable = _audiveris()
    image_path = image_path.resolve()
    work_dir = work_dir.resolve()
    output = work_dir / "audiveris"
    output.mkdir()
    command = [
        str(executable), "-batch", "-transcribe", "-export",
        "-output", str(output), "--", str(image_path),
    ]
    try:
        with ExitStack() as temporary:
            environment = _engine_environment(executable, output)
            tessdata = environment.get("TESSDATA_PREFIX", "")
            # Native Tesseract cannot open these models from a Unicode Windows path.
            if os.name == "nt" and not tessdata.isascii() and Path(tessdata).is_dir():
                staged_models = Path(temporary.enter_context(TemporaryDirectory(prefix="piano-tessdata-")))
                for model in Path(tessdata).glob("*.traineddata"):
                    shutil.copyfile(model, staged_models / model.name)
                environment["TESSDATA_PREFIX"] = str(staged_models)
            completed = subprocess.run(
                command,
                cwd=output,
                env=environment,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=180,
                check=False,
            )
    except subprocess.TimeoutExpired as error:
        raise RecognitionError("识谱超时，请换用更清晰的单页乐谱图片后重试。") from error
    except OSError as error:
        raise RecognitionError("无法启动 Audiveris，请检查本机识谱程序。") from error

    exports = [path for path in output.iterdir() if path.suffix.casefold() in {".mxl", ".musicxml", ".xml"}]
    if completed.returncode or len(exports) != 1:
        LOGGER.warning("Audiveris failed to export one score (exit %s): %s",
                       completed.returncode, completed.stdout[-4000:].decode(errors="replace"))
        raise RecognitionError("未能识别完整单页，请使用清晰、正向的印刷五线谱。")

    try:
        content = _read_score(exports[0])
    except (BadZipFile, ET.ParseError, KeyError, OSError, ValueError) as error:
        raise RecognitionError("识谱结果没有可用的音符，请更换图片后重试。") from error
    destination = work_dir / "recognized.musicxml"
    destination.write_bytes(content)
    return destination
