"""Command-line entry point for Agent C and manual reproduction."""

import argparse
import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.etree.ElementTree import ParseError


def _atomic_write(destination: Path, write: Callable[[Path], None]) -> None:
    with NamedTemporaryFile(dir=destination.parent, delete=False) as temporary:
        pending = Path(temporary.name)
    try:
        write(pending)
        os.replace(pending, destination)
    finally:
        pending.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="为指定小节的右手单声部生成 MusicXML 指法")
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", "-o", type=Path, required=True)
    parser.add_argument("--start", type=int, required=True, help="起始小节，含")
    parser.add_argument("--end", type=int, required=True, help="结束小节，含")
    parser.add_argument("--part", type=int, default=0)
    parser.add_argument("--staff", type=int, default=1)
    parser.add_argument("--voice")
    parser.add_argument("--mode", choices=("original", "beginner"), default="original")
    parser.add_argument("--report", type=Path, help="逐小节对照与穿指位置 JSON")
    parser.add_argument("--annotation-plan", type=Path, help="写回前的逐音指法与位置 JSON")
    parser.add_argument("--respect-hand-markings", action="store_true", help="算法上下文仅使用右手音符")
    args = parser.parse_args()
    try:
        from .beginner import beginner_fingers, comparison, rest_opportunities
        from .score import load_line, original_fingers, write_finger
        from .crossing import mark_crossing
        from .verification import annotation_plan

        paths = [args.input.resolve(), args.output.resolve()]
        paths.extend(path.resolve() for path in (args.report, args.annotation_plan) if path)
        if len(set(paths)) != len(paths):
            raise ValueError("输入、输出和报告必须使用不同的文件路径")
        if args.output.suffix.lower() not in {".xml", ".musicxml"}:
            raise ValueError("输出路径须以 .xml 或 .musicxml 结尾")
        line = load_line(args.input, args.part, args.staff, args.voice, args.start, args.end,
                         respect_hand_markings=args.respect_hand_markings)
        original = original_fingers(line, args.start, args.end)
        rests = rest_opportunities(line)
        fingers = beginner_fingers(line, original, rests) if args.mode == "beginner" else original
        measures = comparison(line, original, fingers, rests, args.mode)
        rows = [row for measure in measures for row in measure["notes"]]
        route = {"mode": args.mode, "part": args.part, "staff": args.staff, "voice": line.voice,
                 "start": args.start, "end": args.end}
        if args.annotation_plan:
            plan = annotation_plan(
                line.score.tree.getroot(), line.target, fingers,
                (row["beginner"]["crossing"] if args.mode == "beginner" else None for row in rows),
            )
            _atomic_write(args.annotation_plan, lambda path: path.write_text(
                json.dumps({**route, "annotation_plan": plan}, ensure_ascii=False), encoding="utf-8"
            ))
        for note, finger, row in zip(line.target, fingers, rows, strict=True):
            marker = write_finger(note, finger)
            if args.mode == "beginner":
                mark_crossing(note.note21.notes[0], marker, row["beginner"]["crossing"])

        response = {"ok": True, "output": str(paths[1]), "notes": len(fingers), **route}
        if args.report:
            report = json.dumps({**route, "measures": measures}, ensure_ascii=False, indent=2)
            _atomic_write(args.report, lambda path: path.write_text(report + "\n", encoding="utf-8"))
            response["report"] = str(paths[2])
        _atomic_write(args.output, lambda path: line.score.write(str(path)))
        print(json.dumps(response))
        return 0
    except (ImportError, OSError, ParseError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
