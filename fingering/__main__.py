"""Command-line interface for single-hand or dual-hand MusicXML fingering."""

import argparse
import json
import os
import sys
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree as ET

from .hand_profiles import HAND_SIZES


def _atomic_write(destination: Path, write: Callable[[Path], None]) -> None:
    with NamedTemporaryFile(dir=destination.parent, delete=False) as temporary:
        pending = Path(temporary.name)
    try:
        write(pending)
        os.replace(pending, destination)
    finally:
        pending.unlink(missing_ok=True)


def _routes(args):
    single = (args.part, args.staff, args.voice)
    dual = {hand: tuple(getattr(args, f"{hand}_{key}") for key in ("part", "staff", "voice"))
            for hand in ("right", "left")}
    if args.hand == "both":
        if any(value is not None for value in single):
            raise ValueError("双手模式请使用各手的 part、staff 和 voice 参数")
        if any(value is None or value == "" for route in dual.values() for value in route):
            raise ValueError("双手模式必须明确提供每手的 part、staff、voice")
        if dual["right"] == dual["left"]:
            raise ValueError("双手必须选择不同的 part、staff、voice 组合")
        if not 4 <= args.end - args.start + 1 <= 8:
            raise ValueError("双手模式请选择连续的 4–8 小节")
        return dual
    if any(value is not None for route in dual.values() for value in route):
        raise ValueError("单手模式请使用 --part、--staff、--voice")
    if args.explicit_route and any(value is None or value == "" for value in single):
        raise ValueError("显式手别路线必须提供 part、staff、voice")
    return {args.hand: (0 if args.part is None else args.part,
                        1 if args.staff is None else args.staff, args.voice)}


def _generate(args, source, routes):
    from .beginner import choose_fingers, comparison, rest_opportunities
    from .crossing import mark_crossing
    from .score import original_fingers, select_line, write_finger
    from .verification import annotation_plan

    reports, manifests, pending, metrics = {}, {}, {}, {}
    for hand, (part, staff, voice) in routes.items():
        try:
            line = select_line(source, part, staff, voice, args.start, args.end,
                               respect_hand_markings=args.respect_hand_markings, hand=hand,
                               require_contiguous=args.hand == "both", explicit_route=args.explicit_route)
            original = original_fingers(line, args.start, args.end, hand=hand, hand_size=args.hand_size)
            rests = rest_opportunities(line)
            fingers, effective = original, None
            if args.mode == "beginner":
                fingers, effective = choose_fingers(line, original, rests, hand, args.hand_size, args.strategy)
            measures = comparison(line, original, fingers, rests, args.mode, hand, args.hand_size)
            rows = [row for measure in measures for row in measure["notes"]]
            crossings = [row[args.mode]["crossing"] if args.mode == "beginner" else None for row in rows]
            plan = annotation_plan(source.tree.getroot(), line.target, fingers, crossings)
        except ValueError as exc:
            raise ValueError(f"{'右手' if hand == 'right' else '左手'}：{exc}") from exc
        route = {"part": part, "staff": staff, "voice": line.voice}
        reports[hand] = {**route, "measures": measures}
        if line.original_depth:
            reports[hand]["original_depth"] = line.original_depth
        manifests[hand] = {**route, "annotation_plan": plan}
        metrics[hand] = {
            "fingers": fingers, "effective_strategy": effective,
            **{key: sum(m["counts"][args.mode][key] for m in measures)
               for key in ("shift", "rapid_shift", "shift_during_rest", "crossing")},
        }
        pending[hand] = (line.target, fingers, crossings)

    for target, fingers, crossings in pending.values():
        for note, finger, crossing in zip(target, fingers, crossings, strict=True):
            marker = write_finger(note, finger)
            if args.mode == "beginner":
                mark_crossing(note.note21.notes[0], marker, crossing)
    return reports, manifests, metrics


def main() -> int:
    parser = argparse.ArgumentParser(description="为指定小节的单手或双手单声部生成 MusicXML 指法")
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", "-o", type=Path, required=True)
    parser.add_argument("--start", type=int, required=True, help="起始小节，含")
    parser.add_argument("--end", type=int, required=True, help="结束小节，含")
    parser.add_argument("--hand", choices=("right", "left", "both"), default="right")
    for prefix in ("", "right-", "left-"):
        parser.add_argument(f"--{prefix}part", type=int)
        parser.add_argument(f"--{prefix}staff", type=int)
        parser.add_argument(f"--{prefix}voice")
    parser.add_argument("--mode", choices=("original", "beginner"), default="original")
    parser.add_argument("--hand-size", choices=HAND_SIZES, default="M")
    parser.add_argument("--strategy", choices=("recommended", "fewer_shifts", "fewer_crossings"),
                        default="recommended", help="仅初学者模式使用")
    parser.add_argument("--report", type=Path, help="逐小节对照与穿指位置 JSON，仅供本机核对")
    parser.add_argument("--annotation-plan", type=Path, help="逐音指法与位置 JSON，仅供本机核对")
    parser.add_argument("--respect-hand-markings", action="store_true", help="算法上下文按谱中手别标记筛选")
    parser.add_argument("--explicit-route", action="store_true", help="以指定谱表声部分配无手别标记的音符")
    args = parser.parse_args()
    try:
        from .score import load_score
        from .verification import verify_manifest

        if args.explicit_route and not args.respect_hand_markings:
            raise ValueError("--explicit-route 需要同时使用 --respect-hand-markings")
        paths = [args.input.resolve(), args.output.resolve()]
        paths.extend(path.resolve() for path in (args.report, args.annotation_plan) if path)
        if len(set(paths)) != len(paths):
            raise ValueError("输入、输出和报告必须使用不同的文件路径")
        if args.output.suffix.lower() not in {".xml", ".musicxml"}:
            raise ValueError("输出路径须以 .xml 或 .musicxml 结尾")
        routes = _routes(args)
        score = load_score(args.input)
        source = deepcopy(score.tree.getroot())
        reports, manifests, metrics = _generate(args, score, routes)
        shared = {"mode": args.mode, "start": args.start, "end": args.end}
        if args.hand == "both":
            shared["hand"] = args.hand
            report = {**shared, "hands": reports}
            manifest = {**shared, "hands": manifests}
            routing = {"hands": {hand: {key: route[key] for key in ("part", "staff", "voice")}
                                 for hand, route in manifests.items()}}
        else:
            # Keep the previous right-hand JSON schema for existing callers and fixtures.
            if args.hand == "left":
                shared["hand"] = "left"
            routing = {key: reports[args.hand][key] for key in ("part", "staff", "voice")}
            header = {"mode": args.mode, **routing, "start": args.start, "end": args.end}
            if args.hand == "left":
                header["hand"] = "left"
            report = {**header, **reports[args.hand]}
            manifest = {**header, "annotation_plan": manifests[args.hand]["annotation_plan"]}

        def write_verified(path: Path) -> None:
            score.write(str(path))
            verify_manifest(source, ET.parse(path).getroot(), manifest)
            for destination, payload in ((args.report, report), (args.annotation_plan, manifest)):
                if destination:
                    _atomic_write(destination, lambda tmp: tmp.write_text(
                        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                    ))

        _atomic_write(args.output, write_verified)
        response = {"ok": True, "output": str(paths[1]), **shared, **routing,
                    "hand_size": args.hand_size, "metrics": metrics,
                    "strategy": args.strategy if args.mode == "beginner" else None,
                    "notes": sum(len(route["annotation_plan"]) for route in manifests.values())}
        recovered = {hand: data["original_depth"] for hand, data in reports.items()
                     if "original_depth" in data}
        if recovered:
            response["recovered_original_depth"] = recovered
        if args.report:
            response["report"] = str(args.report.resolve())
        print(json.dumps(response))
        return 0
    except (ImportError, OSError, ET.ParseError, ValueError, ArithmeticError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
