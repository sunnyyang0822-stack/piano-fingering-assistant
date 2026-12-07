"""Command-line entry point for Agent C and manual reproduction."""

import argparse
import json
import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.etree.ElementTree import ParseError


def main() -> int:
    parser = argparse.ArgumentParser(description="为指定小节的右手单声部生成 MusicXML 指法")
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", "-o", type=Path, required=True)
    parser.add_argument("--start", type=int, required=True, help="起始小节，含")
    parser.add_argument("--end", type=int, required=True, help="结束小节，含")
    parser.add_argument("--part", type=int, default=0)
    parser.add_argument("--staff", type=int, default=1)
    parser.add_argument("--voice")
    args = parser.parse_args()
    try:
        from .score import load_line, original_fingers, write_finger

        if args.input.resolve() == args.output.resolve():
            raise ValueError("输入和输出必须是不同的文件")
        if args.output.suffix.lower() not in {".xml", ".musicxml"}:
            raise ValueError("输出路径须以 .xml 或 .musicxml 结尾")
        line = load_line(args.input, args.part, args.staff, args.voice, args.start, args.end)
        fingers = original_fingers(line, args.start, args.end)
        for note, finger in zip(line.target, fingers, strict=True):
            write_finger(note, finger)

        with NamedTemporaryFile(dir=args.output.parent, delete=False) as temporary:
            pending = Path(temporary.name)
        try:
            line.score.write(str(pending))
            os.replace(pending, args.output)
        finally:
            pending.unlink(missing_ok=True)
        print(json.dumps({"ok": True, "mode": "original", "output": str(args.output.resolve()),
                          "part": args.part, "staff": args.staff, "voice": line.voice,
                          "start": args.start, "end": args.end, "notes": len(fingers)}))
        return 0
    except (ImportError, OSError, ParseError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
