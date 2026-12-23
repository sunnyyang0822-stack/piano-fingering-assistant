"""Select a single-hand line and associate PianoPlayer notes with source XML elements."""

from dataclasses import dataclass, replace
from math import isclose
from pathlib import Path
from xml.etree import ElementTree as ET

from pianoplayer.core import generate_hands
from pianoplayer.models import AnnotateOptions, INote
from pianoplayer.musicxml_io import (
    ScoreInfo, _child, _children, _local_name, _qname,
    noteseq_from_part, parse_musicxml,
)

from .hand_profiles import validate_hand_size


@dataclass
class Line:
    score: ScoreInfo
    sequence: list[INote]
    target: list[INote]
    rests: list[tuple[float, float]]
    measures: list[int]
    voice: str
    release_times: dict[int, float]
    original_depth: int = 0


def _text(note: ET.Element, name: str, default: str) -> str:
    element = _child(note, name)
    return (element.text or "").strip() if element is not None else default


def load_line(source: Path, part: int, staff: int, voice: str | None,
              start: int, end: int, respect_hand_markings: bool = False) -> Line:
    return select_line(load_score(source), part, staff, voice, start, end, respect_hand_markings)


def load_score(source: Path) -> ScoreInfo:
    if source.suffix.lower() not in {".xml", ".musicxml"}:
        raise ValueError("输入应为未压缩的 .xml 或 .musicxml")
    score = parse_musicxml(str(source))
    root = score.tree.getroot()
    if _local_name(root.tag) != "score-partwise":
        raise ValueError("需使用 score-partwise MusicXML")
    return score


def select_line(score: ScoreInfo, part: int, staff: int, voice: str | None,
                start: int, end: int, respect_hand_markings: bool = False,
                hand: str = "right", require_contiguous: bool = False, *,
                explicit_route: bool = False) -> Line:
    if part < 0 or staff < 1 or not 0 <= start <= end:
        raise ValueError("part 从 0 编号，staff 从 1 编号，且小节须满足 0 ≤ start ≤ end")
    if explicit_route and (not respect_hand_markings or voice is None):
        raise ValueError("显式手别路线必须指定声部并尊重谱中手别标记")
    parts = _children(score.tree.getroot(), "part")
    if part >= len(parts):
        raise ValueError(f"part {part} 不存在，输入包含 {len(parts)} 个 part")
    all_measures = _children(parts[part], "measure")
    labels = [m.get("number", "") for m in all_measures]
    if any(not label.isascii() or not label.isdecimal() for label in labels):
        raise ValueError("目标 part 的小节编号须为非负整数")
    numbers = list(map(int, labels))
    if numbers != sorted(set(numbers)):
        raise ValueError("目标 part 的小节编号须唯一并按升序排列")
    if start not in numbers or end not in numbers:
        raise ValueError(f"起止小节 {start}–{end} 必须存在于所选 part")

    measures = [number for number in numbers if start <= number <= end]
    if require_contiguous and measures != list(range(start, end + 1)):
        raise ValueError("双手模式需要实际存在的连续小节编号")

    on_staff = {
        note for measure in all_measures for note in _children(measure, "note")
        if int(_text(note, "staff", "1")) == staff
    }
    voices = {_text(note, "voice", "1") for note in on_staff}
    if voice is None:
        if len(voices) != 1:
            raise ValueError(f"staff {staff} 上的声部为 {sorted(voices)}，请指定 --voice")
        voice = next(iter(voices))
    selected = {note for note in on_staff if _text(note, "voice", "1") == voice}
    if respect_hand_markings:
        from .hand_routing import note_hands
        from .verification import is_attack

        expected = "左" if hand == "left" else "右"
        hands = note_hands(parts[part], single_staff_hand=expected, explicit_only=explicit_route)
        compatible = {expected, None} if explicit_route else {expected}
        if explicit_route and any(
            note in selected and is_attack(note) and hands[note] not in compatible
            for number, measure in zip(numbers, all_measures, strict=True) if start <= number <= end
            for note in _children(measure, "note")
        ):
            raise ValueError("选段含与所选手别冲突或不明确的音符标记")
        selected = {note for note in selected if hands[note] in compatible}
    if not selected:
        raise ValueError(f"staff {staff} 上找不到 voice {voice}")

    parsed_part = score.parts[part]
    events = []
    mapped = set()
    previous_end = 0.0
    for event in sorted(parsed_part.events, key=lambda event: event.offset):
        matches = selected.intersection(event.notes)
        if not matches:
            continue
        note = event.notes[0]
        if event.kind == "chord" or len(event.notes) != 1 or _child(note, "chord") is not None:
            raise ValueError(f"第 {event.measure} 小节存在和弦，目标声部须为单声部")
        if event.duration <= 0 or (event.kind == "note" and not event.pitches):
            raise ValueError(f"第 {event.measure} 小节存在无法处理的音符或时值")
        if event.offset < previous_end and not isclose(event.offset, previous_end, rel_tol=0.0, abs_tol=1e-7):
            raise ValueError(f"第 {event.measure} 小节所选声部有时间重叠")
        previous_end = event.offset + event.duration
        mapped.add(note)
        # A visual tie may be present even when the corresponding sound tie is absent.
        ties = event.tie_types | {
            tied.get("type") for notations in _children(note, "notations")
            for tied in _children(notations, "tied")
        }
        events.append(replace(event, tie_types=ties, note_tie_types=[ties]))
    if mapped != selected:
        raise ValueError("所选声部含装饰音、重叠同音或无法一一映射的音符")

    sequence = noteseq_from_part(replace(parsed_part, events=events))
    target = [note for note in sequence if start <= note.measure <= end]
    if not target:
        raise ValueError(f"第 {start}–{end} 小节内的所选声部没有新起音")
    release_times = {}
    held = None
    for event in events:
        ties = event.tie_types
        if event.kind == "rest":
            held = None
            continue
        pitch = event.pitches[0].midi
        if ties & {"stop", "continue"}:
            if held and held[1] == pitch and isclose(event.offset, held[2], rel_tol=0.0, abs_tol=1e-7):
                attack, _, _ = held
                release_times[id(attack)] = event.offset + event.duration
                held = (attack, pitch, release_times[id(attack)]) if ties & {"start", "continue"} else None
            else:
                held = None
        else:
            held = (event, pitch, event.offset + event.duration) if "start" in ties else None
    return Line(score, sequence, target,
                [(event.offset, event.offset + event.duration) for event in events
                 if event.kind == "rest"],
                measures, voice, release_times)


def original_fingers(line: Line, start: int, end: int, hand: str = "right",
                     hand_size: str = "M") -> list[int]:
    hand_size = validate_hand_size(hand_size)
    target_ids = {id(note) for note in line.target}
    for depth in (0, 9):
        # An incomplete first pass must not turn its partial assignments into anchors.
        sequence = [replace(note) for note in line.sequence]
        targets = [copy for original, copy in zip(line.sequence, sequence, strict=True)
                   if id(original) in target_ids]
        options = AnnotateOptions(filename="", start_measure=start, n_measures=end - start + 1,
                                  right_only=hand == "right", left_only=hand == "left",
                                  quiet=True, hand_size=hand_size, depth=depth)
        sequences = (sequence, None) if hand == "right" else (None, sequence)
        generate_hands(options, *sequences)
        missing = next((note for note in targets if note.fingering not in (1, 2, 3, 4, 5)), None)
        if missing is None:
            line.original_depth = depth
            return [int(note.fingering) for note in targets]
    raise ValueError(f"PianoPlayer 自动深度和固定深度 9 重算后仍缺指法："
                     f"第 {missing.measure} 小节，MIDI 音高 {missing.pitch}")


def write_finger(note: INote, finger: int) -> ET.Element:
    element = note.note21.notes[0]
    notations = _children(element, "notations")
    existing = [(technical, mark) for notation in notations
                for technical in _children(notation, "technical")
                for mark in _children(technical, "fingering")]
    if existing:
        _, marker = existing[0]
        for container, duplicate in existing[1:]:
            container.remove(duplicate)
    else:
        # Preserve existing notation containers, including those hidden in print.
        notation = next((item for item in notations if item.get("print-object") != "no"), None)
        if notation is None:
            notation = ET.Element(_qname(element, "notations"))
            index = next((i for i, child in enumerate(element)
                          if _local_name(child.tag) in {"lyric", "play", "listen"}), len(element))
            element.insert(index, notation)
        container = _child(notation, "technical")
        if container is None:
            container = ET.SubElement(notation, _qname(notation, "technical"))
        marker = ET.SubElement(container, _qname(container, "fingering"))
    marker.text = str(finger)
    return marker
